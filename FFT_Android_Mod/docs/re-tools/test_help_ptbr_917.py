"""#917: blocos de ajuda PT-BR e os pontos da libgl2jni.so que os recebem.

Os testes de instalação rodam no host com memória simulada; não provam o
funcionamento no aparelho."""
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "translation/tools"))
import build_help_blocks as blocks
from fft_text import decode_bytes, encode_string

GET_BLOCK = 0x285F38
GOT_BASE = 0x347D58
TEXT_END = 0x2DBCD0


SAME = {"world": {"Grrrrr..."}, "battle": set()}


class HelpBlocks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.elf = blocks.ELF.read_bytes()
        cls.table = blocks.translations()

    def lookup(self, block, group, number):
        # Mesma conta de [w]asmSerchMessagePointer.
        start = blocks.HEADER + struct.unpack_from("<32I", block)[group]
        return decode_bytes(blocks.split(block[start:])[number][:-1])

    def test_only_known_messages_change_and_groups_keep_their_target(self):
        for name in blocks.BLOCKS:
            with self.subTest(block=name):
                offsets, old = blocks.original(self.elf, name)
                block, replaced = blocks.build(self.elf, name, self.table)
                new = blocks.split(block[blocks.HEADER:])
                self.assertEqual(replaced, 846)
                self.assertEqual(len(new), len(old))
                changed = 0
                for a, b in zip(old, new):
                    self.assertEqual(a[-1], b[-1])
                    if a != b:
                        changed += 1
                        self.assertEqual(self.table[decode_bytes(a[:-1])],
                                         decode_bytes(b[:-1]))
                self.assertEqual(changed, 846)
                before, after = blocks.starts(old), blocks.starts(new)
                self.assertEqual([before.index(x) for x in offsets],
                                 [after.index(x) for x in struct.unpack_from("<32I", block)])
                # O jogo já exibe mensagens maiores que qualquer tradução.
                self.assertLessEqual(max(map(len, new)), max(map(len, old)))

    def test_translated_lines_fit_the_help_box(self):
        def widths(text):
            return blocks.line_widths(self.elf, encode_string(text, 0xFE))

        # Escala conferida no aparelho: 198 unidades ocupam 942 pixels.
        self.assertEqual(
            widths("Este arco imbui as flechas com o poder e a velocidade"), [198])
        # Frase que saía da caixa no Xiaomi.
        self.assertGreater(widths("Um cetro com uma escama gigante de serpente "
                                  "incrustada na ponta.")[0], blocks.MAX_WIDTH)
        for name in blocks.BLOCKS:
            old = blocks.original(self.elf, name)[1]
            new = blocks.split(blocks.build(self.elf, name, self.table)[0][blocks.HEADER:])
            pairs = [(a, b) for a, b in zip(old, new) if a != b]
            self.assertEqual(max(max(blocks.line_widths(self.elf, a)) for a, _ in pairs),
                             blocks.MAX_WIDTH)
            for _, message in pairs:
                with self.subTest(block=name, text=decode_bytes(message[:-1])[:60]):
                    self.assertLessEqual(max(blocks.line_widths(self.elf, message)),
                                         blocks.MAX_WIDTH)

    def test_rest_of_the_help_is_translated_and_fits(self):
        """Tudo o que sobra igual ao inglês é número, nome próprio ou vazio."""
        rest, codes = blocks.rest(), re.compile(r"\{(?!br\}|SP2\})[^}]*\}")
        table = blocks.full_table()
        for english, portuguese in rest.items():
            with self.subTest(text=english[:60]):
                self.assertEqual(sorted(codes.findall(english)),
                                 sorted(codes.findall(portuguese)))
                self.assertLessEqual(max(blocks.line_widths(
                    self.elf, encode_string(portuguese, 0xFE))), blocks.MAX_WIDTH)
        for name in blocks.BLOCKS:
            old = blocks.original(self.elf, name)[1]
            block, _ = blocks.build(self.elf, name, table)
            new = blocks.split(block[blocks.HEADER:])
            self.assertEqual(len(new), len(old))
            self.assertLessEqual(max(map(len, new)), max(map(len, old)))
            self.assertEqual({decode_bytes(a[:-1]) for a, b in zip(old, new) if a == b
                              and re.search(r"[a-z]{3}", codes.sub("", decode_bytes(a[:-1])))},
                             SAME[name])

    def test_no_back_references(self):
        # F0-F3 copiaria bytes de uma distância fixa e quebraria ao mover textos.
        for name in blocks.BLOCKS:
            for message in blocks.split(blocks.build(self.elf, name, self.table)[0][128:]):
                self.assertNotRegex(decode_bytes(message[:-1]), r"\{0xF[0-3][0-9A-F]{4}\}")

    def test_known_items(self):
        for name in blocks.BLOCKS:
            with self.subTest(block=name):
                block, _ = blocks.build(self.elf, name, self.table)
                self.assertIn("Usada para autodefesa", self.lookup(block, 13, 1))
                self.assertIn("escama gigante de serpente",
                              "".join(self.lookup(block, 13, i) for i in range(160)))


class Letters(unittest.TestCase):
    def test_accented_letters_match_the_normal_ones(self):
        elf = blocks.ELF.read_bytes()
        data = blocks.letters(elf)
        self.assertEqual(len(data), 35 * 7)
        for i, (letter, (base, _)) in enumerate(blocks.LETTERS.items()):
            with self.subTest(letter=letter):
                self.assertEqual(blocks.PSP_CHARS.index(letter), blocks.FIRST_LETTER + i)
                bits = "".join(f"{byte:08b}" for byte in data[35 * i:35 * i + 35])
                rows = [bits[at:at + 20] for at in range(0, 280, 20)]
                # Nada passa da quarta coluna, e o corpo da letra é o original.
                self.assertTrue(all(int(row[8:], 2) == 0 for row in rows))
                normal = blocks.glyph(elf, blocks.PSP_CHARS.index(base))
                self.assertEqual(["".join(".123"[int(row[x:x + 2], 2)] for x in range(0, 20, 2))
                                  for row in rows[4:11]], normal[4:11])
                for start in (0x373CDC, blocks.WIDTHS[0]):
                    table = elf[start - blocks.DATA_DELTA:]
                    self.assertEqual(table[blocks.FIRST_LETTER + i], 10)
                    self.assertEqual(table[blocks.PSP_CHARS.index(base)], blocks.LETTER_WIDTH)


class InstallSites(unittest.TestCase):
    source = (ROOT / "native/jni/dat_help.c").read_text()

    def test_every_caller_of_the_block_getter_is_redirected(self):
        elf = blocks.ELF.read_bytes()
        callers = set()
        for at in range(0, TEXT_END, 4):
            word, = struct.unpack_from("<I", elf, at)
            if (word >> 25) & 7 == 5 and word >> 28 != 15:
                delta = ((word & 0xFFFFFF) ^ 0x800000) - 0x800000
                if at + 8 + 4 * delta == GET_BLOCK:
                    self.assertEqual(word >> 24, 0xEB)
                    callers.add(at)
        listed = re.search(r"help_sites\[\] = \{(.*?)\}", self.source, re.S).group(1)
        self.assertEqual({int(x, 16) for x in re.findall(r"0x[0-9a-f]+", listed)}, callers)

    def test_world_block_has_one_pointer_slot(self):
        elf = blocks.ELF.read_bytes()
        slot = int(re.search(r"WORLD_SLOT (0x\w+)", self.source).group(1), 16)
        address = int(re.search(r"WORLD_BLOCK (0x\w+)", self.source).group(1), 16)
        self.assertEqual(address, blocks.BLOCKS["world"][0])
        # Só uma palavra do segmento de dados guarda esse endereço...
        found = [at + blocks.DATA_DELTA for at in range(0x3420A8, len(elf) - 3, 4)
                 if struct.unpack_from("<I", elf, at)[0] == address]
        self.assertEqual(found, [slot])
        # ...e o código a alcança por quatro literais relativos à GOT.
        literal = struct.pack("<i", slot - GOT_BASE)
        self.assertEqual([at for at in range(0, TEXT_END, 4) if elf[at:at + 4] == literal],
                         [0x114714, 0x248B04, 0x255580, 0x255754])

    def test_install_checks_everything_before_writing(self):
        program = r"""
#include "dat_help.h"
#include <assert.h>
#include <string.h>
#include <sys/mman.h>
char fft_help_world[4], fft_help_battle[4];
const unsigned char fft_font_letters[245] = {1, 2, 3, [244] = 9};
static int bad = -1, seen, patched;
int fft_splice_bytes_match_expected_bl(uintptr_t a, uintptr_t t) {
    (void)a; assert(t == 0x1234); return seen++ != bad;
}
int fft_splice_patch_bl(uintptr_t a, uintptr_t o, uintptr_t n) {
    (void)a; assert(o == 0x1234);
    assert(((char *(*)(int))n)(0) == fft_help_battle); patched++; return 0;
}
int main(void) {
    char *m = mmap(0, 0x400000, PROT_READ | PROT_WRITE,
                   MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(m != MAP_FAILED);
    uintptr_t base = (uintptr_t)m, *slot = (uintptr_t *)(m + SLOT);
    assert(fft_help_install(base, 0x1234) == -1 && !*slot && !patched);
    *slot = base + 0x38de10;
    mprotect(m, 0x400000, PROT_READ);
    bad = 5;
    assert(fft_help_install(base, 0x1234) == -1);
    assert(*slot == base + 0x38de10 && !patched);
    bad = -1; seen = 0;
    assert(!fft_help_install(base, 0x1234));
    assert(*slot == (uintptr_t)fft_help_world && patched == 6);

    mprotect(m, 0x400000, PROT_READ | PROT_WRITE);
    char *first = m + 0x373cdc + 0x898, *second = m + 0x37f3d0 + 0x898;
    char *font = m + 0x356e54 + 0x898 * 35;
    memset(first, 10, 7); memset(second, 10, 6);
    assert(fft_font_install(base) == -1 && first[0] == 10 && !font[0]);
    second[6] = 10; second[7] = first[7] = font[245] = 77;
    assert(!fft_font_install(base));
    for (int i = 0; i < 7; i++) assert(first[i] == 4 && second[i] == 4);
    assert(!memcmp(font, fft_font_letters, 245));
    assert(first[7] == 77 && second[7] == 77 && font[245] == 77);
}
"""
        # 0x346634 não é múltiplo de 8; no host o ponteiro tem 8 bytes, mas x86 aceita.
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory) / "install"
            subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-Wall", "-Wextra",
                            "-Werror", "-DSLOT=0x346634", "-I", str(ROOT / "native/jni"),
                            str(ROOT / "native/jni/dat_help.c"), "-x", "c", "-",
                            "-o", str(binary)], input=program, text=True, check=True)
            subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    unittest.main()
