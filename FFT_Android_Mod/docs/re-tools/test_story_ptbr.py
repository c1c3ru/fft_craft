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
SPECIAL = re.compile(r"\{(delay|SP2|close|BeginList)")  # narração com ritmo e escolhas
HEAD = re.compile(r"\{font:08\}[^{]*(\{Ramza\})?[^{]*(\{br\}\{font:00\}|\{font:00\}\{br\})")
MAX_WIDTH = 183  # quase todas as falas em inglês cabem nisto (sete chegam a 186)

BUTTON = 12  # o botão de virar a página cobre o fim da linha mais larga da fala


def block(text, at=100):
    return (struct.pack("<I", at) + b"\x11" * (at - 4) + text).ljust(patch_story.SIZE, b"\0")


class StoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.elf = help_blocks.ELF.read_bytes()
        cls.table = patch_story.load()

    def each(self, special=None):
        return [(english, portuguese) for english, portuguese in self.table.items()
                if special is None or bool(SPECIAL.search(english)) == special]

    def width(self, text):
        return max(help_blocks.line_widths(self.elf, encode_string(text, patch_story.END)))

    def test_special_lines_keep_every_tag_in_order(self):
        for english, portuguese in self.each(special=True):
            self.assertEqual(TAG.findall(portuguese), TAG.findall(english), english)

    def test_speaker_head_keeps_its_form(self):
        for english, portuguese in self.each(special=False):
            old, new = HEAD.match(english), HEAD.match(portuguese)
            self.assertEqual(old and old[2], new and new[2], english)

    def test_only_known_tags_in_ordinary_lines(self):
        for english, portuguese in self.each(special=False):
            self.assertLessEqual(set(TAG.findall(portuguese)),
                                 set(TAG.findall(english)) | {"{br}", "{Ramza}"}, english)

    def test_blank_lines_only_fill_a_page_of_three(self):
        for english, portuguese in self.each(special=False):
            lines = [TAG.sub("", line.replace("{Ramza}", "R")).strip()
                     for line in portuguese.split("{br}")]
            for start in range(0, len(lines), 3):
                page = [bool(line) for line in lines[start:start + 3]]
                self.assertEqual(page, sorted(page, reverse=True), english)
                self.assertTrue(page[0], english)

    def test_no_line_needs_more_pages_than_the_original(self):
        for english, portuguese in self.each(special=False):
            self.assertLessEqual(portuguese.count("{br}") // 3, english.count("{br}") // 3,
                                 english)

    def test_lines_fit_the_dialogue_box(self):
        for english, portuguese in self.each():
            limit = max(MAX_WIDTH, self.width(english)) if SPECIAL.search(english) else MAX_WIDTH
            self.assertLessEqual(self.width(portuguese), limit, portuguese)

    def test_page_turn_button_does_not_cover_text(self):
        for _, portuguese in self.each(special=False):
            widths = [self.width(line) if TAG.sub("", line.replace("{Ramza}", "R")).strip() else 0
                      for line in portuguese.split("{br}")]
            for third in range(2, len(widths) - 1, 3):
                if any(widths[third + 1:]):
                    self.assertLessEqual(widths[third], max(widths) - BUTTON, portuguese)

    def test_text_survives_encoding(self):
        for _, portuguese in self.each():
            encoded = encode_string(portuguese, patch_story.END)
            self.assertEqual(patch_story.messages(encoded), [encoded[:-1]])
            self.assertEqual(decode_bytes(encoded[:-1]), portuguese)

    def test_patch_only_touches_translated_text(self):
        # D00A é outro código para o mesmo "A" que 0A: tem de sair como entrou.
        other = b"\xd0\x0a" + encode_string("b", 0xFE)
        self.assertEqual(decode_bytes(other[:-1]), "Ab")
        old = block(encode_string("Yes.", 0xFE) + other + encode_string("No.", 0xFE))
        new, used = patch_story.patch(old, {"Yes.": "Sim, claro.", "No.": "Não."})
        self.assertEqual((len(new), new[:100]), (patch_story.SIZE, old[:100]))
        self.assertEqual(new[100:].rstrip(b"\0"),
                         encode_string("Sim, claro.", 0xFE) + other + encode_string("Não.", 0xFE))
        self.assertEqual(used, {"Yes.", "No."})

    def test_patch_keeps_scenes_without_text(self):
        empty = struct.pack("<I", patch_story.NO_TEXT).ljust(patch_story.SIZE, b"\x22")
        self.assertEqual(patch_story.patch(empty, self.table), (empty, set()))

    def test_patch_refuses_oversized_text(self):
        with self.assertRaises(ValueError):
            patch_story.patch(block(encode_string("a", 0xFE)), {"a": "a" * patch_story.SIZE})


if __name__ == "__main__":
    unittest.main()
