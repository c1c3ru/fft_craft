"""Mensagens de sistema PT-BR: tabela, geração e as funções que as entregam.

O último teste executa num emulador o código ARM original e o substituto. Isso
não prova o funcionamento no aparelho."""
import collections
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest

try:
    import unicorn
    from unicorn import arm_const as arm
except ImportError:
    unicorn = None

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "translation/tools"))
import build_help_blocks as blocks
import build_system_messages as messages
from fft_text import decode_bytes, encode_string

NDK = Path(os.environ.get("ANDROID_NDK_HOME", Path.home() / "Android/Sdk/ndk/28.2.13676358"))
CLANG = NDK / "toolchains/llvm/prebuilt/linux-x86_64/bin/armv7a-linux-androideabi21-clang"
ELF = blocks.ELF.read_bytes()
TABLE = messages.load()
JOBS = messages.load(["job_help.json"])
SIGNS = ("Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn",
         "Aquarius", "Pisces")


class Table(unittest.TestCase):
    def test_every_sentence_exists_in_the_game(self):
        found = {decode_bytes(raw[:-1]) for _, raw in messages.find(ELF, TABLE)}
        for name in blocks.BLOCKS:
            found |= {decode_bytes(raw[:-1]) for raw in blocks.original(ELF, name)[1]}
        self.assertEqual(set(TABLE) - found, set())

    def test_translations_keep_codes_and_fit(self):
        interface = messages.load(["battle_ui.json", "town_ui.json"])
        names = messages.load(["names.json"])
        for english, portuguese in TABLE.items():
            if english in JOBS:
                continue  # caixa de ajuda: ver a classe Jobs
            with self.subTest(text=portuguese[-60:]):
                codes = [collections.Counter(x for x in re.findall(r"\{[^}]*\}", text) if x != "{br}")
                         for text in (english, portuguese)]
                self.assertEqual(*codes)
                old, new = (encode_string(text, 0xFE) for text in (english, portuguese))
                self.assertEqual(sum(byte >= 0xFE for byte in new), 1)
                before, after = blocks.line_widths(ELF, old), blocks.line_widths(ELF, new)
                self.assertLessEqual(len(after), len(before))
                if english in SIGNS:  # coluna da lista de saves: o maior signo em inglês é o limite
                    limit = blocks.line_widths(ELF, encode_string("Sagittarius", 0xFE))
                    self.assertLessEqual(max(after), max(limit) + 1)
                    continue
                if english in interface:  # janelas largas ou que se ajustam ao texto
                    self.assertLessEqual(max(after), max(80, max(before) + 38))
                    self.assertLessEqual(max(after), 210)
                    continue
                if english in names:  # colunas medidas pelos maiores nomes em inglês
                    self.assertLessEqual(max(after), 82)
                    continue
                # Folga pequena: um ou dois caracteres nas frases mais curtas.
                self.assertLessEqual(max(after), max(before) + 8)
                self.assertLessEqual(len(new), len(old) + 8)

    def test_small_menus_fit_their_box(self):
        # O quadro tem tamanho fixo: com 6 pontos a mais que o inglês, o texto
        # encosta na borda (visto no Xiaomi em 28/12/2026).
        for english, portuguese in messages.load(["battle_ui.json", "town_ui.json"]).items():
            before = blocks.line_widths(ELF, encode_string(english, 0xFE))
            if len(before) > 1 and max(before) <= 40 and "{0xEC" not in english:
                after = blocks.line_widths(ELF, encode_string(portuguese, 0xFE))
                # "Comprar, Vender, Sair" tem linhas curtas demais em inglês (16).
                self.assertLessEqual(max(after), max(28, max(before) + 4), portuguese)

    def test_names_copied_to_a_unit_fit_in_16_bytes(self):
        # ChrNameSet copia no máximo 16 bytes, com o terminador, para a unidade.
        table = messages.load(["names.json"])
        for address, raw in messages.find(ELF, table):
            if any(first <= address < last for name, (first, last) in messages.BLOCKS.items()
                   if name.startswith("names")):
                portuguese = table[decode_bytes(raw[:-1])]
                self.assertLessEqual(len(encode_string(portuguese, 0xFE)), 16, portuguese)

    def test_different_names_stay_different(self):
        names = messages.load(["names.json"])
        repeated = [text for text, n in collections.Counter(names.values()).items() if n > 1]
        self.assertEqual(repeated, [])

    def test_save_list_line_does_not_grow(self):
        # A rotina em 0x18385c junta signo, "Level" e "Empty" (mensagens 0 a 14 de mescard) numa linha de 80 bytes.
        size = lambda text: len(encode_string(text, 0xFE))
        line = lambda words: size(words("Level ")) + max(size(words(sign)) for sign in SIGNS)
        self.assertLessEqual(line(lambda text: TABLE.get(text, text)), line(str))
        self.assertLessEqual(size(TABLE["Empty"]), size("Empty"))
        first = messages.BLOCKS["card2"][0]
        at = first - messages.DATA_DELTA
        for _ in range(15):
            at = ELF.index(b"\xfe", at) + 1
        changed = [address for address, _ in messages.find(ELF, TABLE)]
        self.assertEqual(len([a for a in changed if first <= a < at + messages.DATA_DELTA]), 12)  # menos Aries e Libra

    def test_generated_table_is_sorted_and_points_to_the_translation(self):
        text, entries = messages.build(ELF, TABLE)
        addresses = [address for address, _ in entries]
        self.assertEqual(addresses, sorted(set(addresses)))
        for address, at in entries:
            start = address - messages.DATA_DELTA
            if address not in {first for first, _ in messages.BLOCKS.values()}:
                self.assertGreaterEqual(ELF[start - 1], 0xFE)
            stop = next(i for i in range(start, len(ELF)) if ELF[i] >= 0xFE)
            english = decode_bytes(ELF[start:stop])
            end = next(i for i in range(at, len(text)) if text[i] >= 0xFE)
            self.assertEqual(decode_bytes(text[at:end]), TABLE[english])


class Jobs(unittest.TestCase):
    """Descrições da tela de trocar de classe: terceira cópia, com os requisitos."""
    FIRST = 0x3EDAC0  # pspMsgGet(5)

    def test_every_job_has_a_description_in_portuguese(self):
        at = self.FIRST - messages.DATA_DELTA
        described = {}
        for number in range(99):  # depois da 98 só há espaços sem uso
            end = next(i for i in range(at, len(ELF)) if ELF[i] >= 0xFE)
            if end > at:
                described[at + messages.DATA_DELTA] = decode_bytes(ELF[at:end])
            at = end + 1
        self.assertEqual(set(described.values()), set(JOBS))
        translated = {address for address, _ in messages.find(ELF, TABLE)}
        self.assertEqual(set(described) - translated, set())

    def test_layout_is_kept(self):
        for english, portuguese in JOBS.items():
            with self.subTest(text=portuguese[:60]):
                self.assertEqual(re.findall(r"\{(?!br)[^}]*\}", portuguese),
                                 re.findall(r"\{(?!br)[^}]*\}", english))
                self.assertEqual(portuguese.count("{br}"), english.count("{br}"))
                widths = blocks.line_widths(ELF, encode_string(portuguese, 0xFE))
                self.assertLessEqual(max(widths), blocks.MAX_WIDTH)
                # A segunda coluna dos requisitos começa no ponto 0x6E.
                for line in portuguese.split("{br}"):
                    if "{Tab 6E}" in line:
                        column = encode_string(line.split("{Tab 6E}")[0], 0xFE)
                        self.assertLess(max(blocks.line_widths(ELF, column)), 0x6E)

    def test_requirements_use_the_class_names_on_screen(self):
        names = {**messages.load(["battle_ui.json", "names.json"]), "Samurai": "Samurai", "Ninja": "Ninja"}
        pattern = r"([A-Z][A-Za-z ]+?) (?:level (\d)|mastered)"
        for english, portuguese in JOBS.items():
            for name, level in re.findall(pattern, english.split("Prerequisite")[1]):
                self.assertIn(names[name] + (f" nível {level}" if level else " dominado"), portuguese)

    def test_same_description_as_the_help_window(self):
        def prose(text):
            return text.split("{font:08}")[0].replace("{br}", " ").strip()

        window = {prose(a): prose(b) for a, b in blocks.translations().items()}
        for english, portuguese in JOBS.items():
            if prose(english) in window:
                self.assertEqual(prose(portuguese), window[prose(english)])


@unittest.skipUnless(unicorn and CLANG.exists(), "sem unicorn ou NDK")
class Arm(unittest.TestCase):
    GAME, EXTRA, STACK, STOP = 0x10000000, 0x20000000, 0x30000000, 0x40000000
    SEARCH, GET = (0x159A78, 0x16204C), (0x173720, 0x179E78, 0x18ED9C, 0x196108, 0x1B672C)

    def machine(self):
        uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
        uc.mem_map(self.GAME, 0x1A00000)
        uc.mem_write(self.GAME, ELF[:0x3420A8])
        uc.mem_write(self.GAME + 0x3430A8, ELF[0x3420A8:0x4414E4])
        uc.mem_map(self.STACK, 0x10000)
        uc.mem_map(self.STOP, 0x1000)
        uc.hook_add(unicorn.UC_HOOK_INTR, self.system_call)
        return uc

    def system_call(self, uc, number, _):
        """Só a limpeza do cache de instruções (cacheflush) é esperada."""
        self.assertEqual((number, uc.reg_read(arm.UC_ARM_REG_R7)), (2, 0xF0002))
        uc.reg_write(arm.UC_ARM_REG_R0, 0)

    def call(self, uc, address, *args):
        for register, value in zip((arm.UC_ARM_REG_R0, arm.UC_ARM_REG_R1, arm.UC_ARM_REG_R2), args):
            uc.reg_write(register, value & 0xFFFFFFFF)
        uc.reg_write(arm.UC_ARM_REG_SP, self.STACK + 0xF000)
        uc.reg_write(arm.UC_ARM_REG_LR, self.STOP)
        uc.emu_start(address, self.STOP)
        return uc.reg_read(arm.UC_ARM_REG_R0)

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            subprocess.run([sys.executable, "-B", messages.__file__, directory], check=True,
                           stdout=subprocess.DEVNULL)
            # O emulador não tem a biblioteca do sistema.
            (folder / "memory.c").write_text("""
int memcmp(const void *a, const void *b, unsigned n) {
    const volatile unsigned char *x = a, *y = b;
    for (; n; n--, x++, y++) if (*x != *y) return *x - *y;
    return 0;
}
void *memcpy(void *a, const void *b, unsigned n) {
    volatile unsigned char *x = a; const volatile unsigned char *y = b;
    while (n--) *x++ = *y++;
    return a;
}""")
            library = folder / "messages.so"
            subprocess.run([CLANG, "-std=gnu11", "-marm", "-fPIC", "-shared", "-O2", "-Wall", "-Wextra",
                            "-Werror", "-I", ROOT / "native/jni", ROOT / "native/jni/dat_messages.c",
                            folder / "messages_ptbr.c", folder / "memory.c",
                            "-Wl,--hash-style=sysv", "-o", library], check=True)
            cls.library = library.read_bytes()

    def load(self, uc):
        """Carrega a biblioteca extra e resolve seus símbolos internos."""
        data = self.library
        uc.mem_map(self.EXTRA, 0x100000)
        header, count = struct.unpack_from("<I", data, 28)[0], struct.unpack_from("<H", data, 44)[0]
        dynamic = {}
        for i in range(count):
            kind, offset, virtual, _, size = struct.unpack_from("<5I", data, header + 32 * i)
            if kind == 1:
                uc.mem_write(self.EXTRA + virtual, data[offset:offset + size])
            if kind == 2:
                dynamic = dict(struct.iter_unpack("<II", data[offset:offset + size]))
        def word(at):
            return struct.unpack("<I", uc.mem_read(self.EXTRA + at, 4))[0]
        def symbol(index):
            at = dynamic[6] + 16 * index
            name = bytes(uc.mem_read(self.EXTRA + dynamic[5] + word(at), 40)).split(b"\0")[0].decode()
            return name, word(at + 4)
        names = {}
        for index in range(word(dynamic[4] + 4)):  # DT_HASH: nchain é o total de símbolos
            name, value = symbol(index)
            names[name] = self.EXTRA + value
        # As funções do sistema viram "mov r0, #valor; bx lr" (página de 4096; sucesso).
        stubs = {"sysconf": (self.STOP + 0x100, 0xE3A00A01), "mprotect": (self.STOP + 0x110, 0xE3A00000)}
        for address, move in stubs.values():
            uc.mem_write(address, struct.pack("<II", move, 0xE12FFF1E))
        for table, size in ((17, 18), (23, 2)):
            for at in range(dynamic.get(table, 0), dynamic.get(table, 0) + dynamic.get(size, 0), 8):
                where, info = word(at), word(at + 4)
                name, value = symbol(info >> 8)
                if info & 255 == 23:
                    target = self.EXTRA + word(where)
                else:
                    target = self.EXTRA + value if value else stubs.get(name, (0,))[0]
                uc.mem_write(self.EXTRA + where, struct.pack("<I", target))
        return names

    def test_same_message_as_the_original_code(self):
        text, entries = messages.build(ELF, TABLE)
        old, new = self.machine(), self.machine()
        names = self.load(new)
        self.assertEqual(self.call(new, names["fft_messages_install"], self.GAME), 0)
        # Fora das sete funções, a biblioteca do jogo fica idêntica.
        before, after = (bytes(uc.mem_read(self.GAME, 0x4424E4)) for uc in (old, new))
        changed = {i & ~3 for i in range(0, len(before), 4) if before[i:i + 4] != after[i:i + 4]}
        self.assertEqual(changed, {a + i for a in self.SEARCH + self.GET for i in (0, 4)})

        target = {self.GAME + a: names["fft_message_text"] + at for a, at in entries}
        reached = set()
        for first, last in messages.BLOCKS.values():
            count = sum(b >= 0xFE for b in ELF[first - 0x1000:last - 0x1000])
            for functions in (self.SEARCH, self.GET):
                for i in range(count):
                    # Todas as mensagens por uma das funções; as demais funções, por amostra.
                    for function in functions if i % 97 == 0 else functions[i % len(functions):][:1]:
                        args = self.GAME + first, i, 1
                        expected = self.call(old, self.GAME + function, *args)
                        result = self.call(new, self.GAME + function, *args)
                        self.assertEqual(result, target.get(expected, expected))
                        reached.add(expected)
        self.assertEqual(set(target) - reached, set())

        # Partindo de uma mensagem já traduzida, a contagem segue pelo bloco original.
        address, at = entries[0]
        copies = [a for a, other in entries if other == at]
        for function in (self.SEARCH[0], self.GET[0]):
            result = self.call(new, self.GAME + function, names["fft_message_text"] + at, 2, 1)
            expected = self.call(old, self.GAME + function, self.GAME + copies[0], 2, 1)
            self.assertEqual(result, target.get(expected, expected))

    def test_unexpected_library_is_left_alone(self):
        uc = self.machine()
        names = self.load(uc)
        uc.mem_write(self.GAME + self.GET[-1], b"\0\0\0\0")
        before = bytes(uc.mem_read(self.GAME, 0x4424E4))
        self.assertEqual(self.call(uc, names["fft_messages_install"], self.GAME), 0xFFFFFFFF)
        self.assertEqual(bytes(uc.mem_read(self.GAME, 0x4424E4)), before)


if __name__ == "__main__":
    unittest.main()
