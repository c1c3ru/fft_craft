"""Lições do tutorial em PT-BR: conteúdo, tamanho e largura das linhas."""
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "translation/tools"))
import build_help_blocks as blocks
import patch_tutorial
from fft_text import decode_bytes, encode_string
from patch_story import END, messages

# Linhas em inglês chegam a 197; 178 é o que a terceira linha já permite com folga.
MAX_WIDTH, BUTTON = 178, 12
LESSONS = patch_tutorial.load()


class Tutorial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.elf = blocks.ELF.read_bytes()

    def test_lines_fit_and_leave_room_for_the_page_button(self):
        for lesson in LESSONS:
            for english, portuguese in lesson["lines"]:
                with self.subTest(text=portuguese[:60]):
                    # O código inicial só escolhe o retrato; não ocupa a linha.
                    text = portuguese.removeprefix("{0xEC71}")
                    widths = blocks.line_widths(self.elf, encode_string(text, END))
                    self.assertLessEqual(max(widths), MAX_WIDTH)
                    for third in range(2, len(widths) - 1, 3):
                        self.assertLessEqual(widths[third], max(widths) - BUTTON)
                    codes = [re.findall(r"\{(?:0x|font)[^}]*\}", text) for text in (english, portuguese)]
                    self.assertEqual(*codes)

    def test_patch_keeps_size_and_message_count(self):
        for lesson in LESSONS:
            english = b"".join(encode_string(line[0], END) for line in lesson["lines"])
            data = bytes(15) + english + bytes(64)
            new = patch_tutorial.patch(data, lesson["lines"])
            self.assertEqual(len(new), 15 + len(english))
            self.assertEqual([decode_bytes(raw) for raw in messages(new[15:].rstrip(b"\0"))],
                             [line[1] for line in lesson["lines"]])

    def test_unexpected_or_long_text_is_refused(self):
        lines = [["one", "um"]]
        data = bytes(15) + encode_string("two", END) + bytes(64)
        with self.assertRaises(ValueError):
            patch_tutorial.patch(data, lines)
        data = bytes(15) + encode_string("one", END) + bytes(64)
        with self.assertRaises(ValueError):
            patch_tutorial.patch(data, [["one", "comprido"]])


if __name__ == "__main__":
    unittest.main()
