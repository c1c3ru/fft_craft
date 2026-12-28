"""Falas da história em PT-BR: formato, largura e gravação no bloco da cena."""
import re
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "translation/tools"))
import build_help_blocks as help_blocks
import patch_story
from fft_text import decode_bytes, encode_string

TAG = re.compile(r"\{[^}]*\}")
MAX_WIDTH = 183  # quase todas as falas em inglês cabem nisto (sete chegam a 186)


def block(pairs, at=100):
    text = patch_story.encode(english for english, _ in pairs)
    return (struct.pack("<I", at) + b"\x11" * (at - 4) + text).ljust(patch_story.SIZE, b"\0")


class StoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.elf = help_blocks.ELF.read_bytes()
        cls.scenes = patch_story.load()

    def lines(self):
        for number, pairs in self.scenes.items():
            for english, portuguese in pairs:
                yield number, english, portuguese

    def test_same_tags_in_the_same_order(self):
        for number, english, portuguese in self.lines():
            with self.subTest(cena=number, fala=english[:50]):
                self.assertEqual(TAG.findall(portuguese), TAG.findall(english))

    def test_blank_lines_stay_where_they_were(self):
        for number, english, portuguese in self.lines():
            with self.subTest(cena=number, fala=english[:50]):
                self.assertEqual([not line for line in portuguese.split("{br}")],
                                 [not line for line in english.split("{br}")])

    def test_lines_fit_the_dialogue_box(self):
        for number, _, portuguese in self.lines():
            with self.subTest(cena=number, fala=portuguese[:50]):
                widths = help_blocks.line_widths(self.elf, encode_string(portuguese, 0xFE))
                self.assertLessEqual(max(widths), MAX_WIDTH, widths)

    def test_text_survives_encoding(self):
        for number, _, portuguese in self.lines():
            with self.subTest(cena=number, fala=portuguese[:50]):
                self.assertEqual(decode_bytes(encode_string(portuguese, 0xFE)[:-1]), portuguese)

    def test_patch_only_touches_the_text(self):
        for number, pairs in self.scenes.items():
            with self.subTest(cena=number):
                old = block(pairs)
                new = patch_story.patch(old, pairs)
                self.assertEqual(len(new), patch_story.SIZE)
                self.assertEqual(new[:100], old[:100])
                self.assertEqual(new[100:].rstrip(b"\0"),
                                 patch_story.encode(text for _, text in pairs))

    def test_patch_refuses_unexpected_or_oversized_text(self):
        pairs = self.scenes[2]
        with self.assertRaises(ValueError):
            patch_story.patch(block(pairs[1:]), pairs)
        with self.assertRaises(ValueError):
            patch_story.patch(block([["a", "a"]]), [["a", "a" * patch_story.SIZE]])


if __name__ == "__main__":
    unittest.main()
