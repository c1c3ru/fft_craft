"""Lições de batalha PT-BR: textos e a troca dos ponteiros.

A última classe executa num emulador os trechos do jogo que copiam a lição. Isso
não prova o funcionamento no aparelho."""
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import test_system_messages_ptbr as emulator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "translation/tools"))
import build_battle_lessons as lessons
import build_help_blocks as blocks
from fft_text import decode_bytes, encode_string
from patch_story import messages

ELF = blocks.ELF.read_bytes()
TABLE = lessons.load()
MAX_WIDTH, BUTTON = 183, 12  # os mesmos limites de test_story_ptbr.py


class Text(unittest.TestCase):
    def test_every_line_is_translated_in_place(self):
        for _, english in lessons.originals(ELF)[0]:
            new = lessons.translate(english, TABLE)
            self.assertEqual(len(new), len(english))
            old = [decode_bytes(raw) for raw in messages(english.rstrip(b"\0"))]
            self.assertEqual([decode_bytes(raw) for raw in messages(new.rstrip(b"\0"))],
                             [TABLE.get(text, text) for text in old])
            self.assertEqual({text for text in old if text not in TABLE} - {"{SP2}"}, set())

    def test_new_lines_fit_and_are_used(self):
        used = {decode_bytes(raw) for _, english in lessons.originals(ELF)[0]
                for raw in messages(english.rstrip(b"\0"))}
        extra = TABLE.keys() - lessons.patch_story.load().keys()
        self.assertEqual(len(extra), 3)
        self.assertLessEqual(extra, used)
        for english in extra:
            widths = blocks.line_widths(ELF, encode_string(TABLE[english], 0xFE))
            self.assertLessEqual(max(widths), MAX_WIDTH)
            for third in range(2, len(widths) - 1, 3):
                self.assertLessEqual(widths[third], max(widths) - BUTTON)

    def test_long_translation_is_refused(self):
        text = encode_string("one", 0xFE)
        with self.assertRaises(ValueError):
            lessons.translate(text, {"one": "comprido"})


@unittest.skipUnless(emulator.unicorn and emulator.CLANG.exists(), "sem unicorn ou NDK")
class Copy(unittest.TestCase):
    GAME, BUFFER = emulator.Arm.GAME, emulator.Arm.STACK
    # Trecho que copia: início, fim e registradores (cena, posição do texto, número da lição).
    LOOPS = ((0xDCF40, 0xDCF84, "R5 R0 LR"), (0xFD084, 0xFD0C8, "R4 LR R12"))

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            subprocess.run([sys.executable, "-B", lessons.__file__, directory], check=True,
                           stdout=subprocess.DEVNULL)
            library = folder / "lessons.so"
            subprocess.run([emulator.CLANG, "-std=gnu11", "-marm", "-fPIC", "-shared", "-O2", "-Wall",
                            "-Wextra", "-Werror", "-I", ROOT / "native/jni",
                            ROOT / "native/jni/dat_lessons.c", folder / "lessons_ptbr.c",
                            "-Wl,--hash-style=sysv", "-o", library], check=True)
            cls.library = library.read_bytes()

    def machine(self):
        helper = emulator.Arm("test_same_message_as_the_original_code")
        helper.library = self.library
        uc = helper.machine()
        for table in lessons.POINTERS:  # o que o Android faz ao carregar a biblioteca
            values = struct.unpack("<8I", uc.mem_read(self.GAME + table, 32))
            uc.mem_write(self.GAME + table, struct.pack("<8I", *(self.GAME + v for v in values)))
        return helper, uc, helper.load(uc)

    def copy(self, uc, loop, number):
        first, last, registers = loop
        uc.mem_write(self.BUFFER, b"\x55" * 0x2800)
        for name, value in zip(registers.split(), (self.BUFFER, 0x400, number)):
            uc.reg_write(getattr(emulator.arm, f"UC_ARM_REG_{name}"), value)
        uc.emu_start(self.GAME + first, self.GAME + last)
        return bytes(uc.mem_read(self.BUFFER, 0x2800))

    def test_the_game_copies_the_translation(self):
        helper, uc, names = self.machine()
        size = 0x4424E4
        before = bytes(uc.mem_read(self.GAME, size))
        for install in (False, True):
            if install:
                self.assertEqual(helper.call(uc, names["fft_lessons_install"], self.GAME), 0)
            for loop, copies in zip(self.LOOPS, lessons.originals(ELF)):
                for number, (_, english) in enumerate(copies):
                    text = lessons.translate(english, TABLE) if install else english
                    self.assertEqual(self.copy(uc, loop, number),
                                     (b"\x55" * 0x400 + text).ljust(0x2800, b"\x55"))
        after = bytes(uc.mem_read(self.GAME, size))
        changed = {i & ~3 for i in range(size) if before[i] != after[i]}
        self.assertEqual(changed, {t + 4 * i for t in lessons.POINTERS for i in range(8)})

    def test_unexpected_library_is_left_alone(self):
        helper, uc, names = self.machine()
        uc.mem_write(self.GAME + lessons.POINTERS[1] + 28, b"\0\0\0\0")
        before = bytes(uc.mem_read(self.GAME, 0x4424E4))
        self.assertEqual(helper.call(uc, names["fft_lessons_install"], self.GAME), 0xFFFFFFFF)
        self.assertEqual(bytes(uc.mem_read(self.GAME, 0x4424E4)), before)


if __name__ == "__main__":
    unittest.main()
