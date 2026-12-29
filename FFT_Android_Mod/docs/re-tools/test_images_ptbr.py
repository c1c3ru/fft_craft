"""Imagens em PT-BR do g2d.dat: objetivos, rótulos, estados, botões, avisos, título e prólogo."""
import io
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "translation/tools"))
try:
    import battle_titles as titles
except ImportError as error:
    raise unittest.SkipTest(f"sem pillow: {error}")
from PIL import Image, ImageChops
import menu_labels
import opening_sheets
import options_screen
import patch_images as images
import status_labels
import ui_sheets


class Words(unittest.TestCase):
    def test_every_english_text_has_a_translation(self):
        for head, line in titles.ENGLISH.values():
            for text in filter(None, (head, line)):
                self.assertNotRegex(titles.portuguese(text), r"Defeat|Protect|Battle|Trial|Objective|\bthe\b")
        self.assertEqual(titles.portuguese("Defeat Zalbaag!"), "Derrote Zalbaag!")


@unittest.skipUnless(images.fat.OBB.stat().st_size == images.fat.SIZE, "sem o OBB (Git LFS)")
class Images(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dat = images.g2d.read_g2d(images.fat.OBB)
        cls.table = images.rows(cls.dat)[1]
        cls.new = images.translations(cls.dat)
        cls.out = images.patch(cls.dat, cls.new)

    def original(self, index):
        return images.unpacked(self.dat, self.table[index])

    def test_titles_change_only_inside_the_two_drawn_areas(self):
        for index, (head, _) in titles.ENGLISH.items():
            old, new = titles.image(self.original(index)), titles.image(self.new[index])
            x0, y0, x1, y1 = titles.DESERTED
            for picture in (old, new):  # DESERTED -> DESERTOU, no espaço dele
                picture.paste(0, (x0, y0, x1, y1))
            for band in ((0, titles.TITLE[0]), (titles.TITLE[1], titles.LINE[0]), (titles.LINE[1], titles.H)):
                box = (0, band[0], titles.W, band[1])
                self.assertEqual(old.crop(box).tobytes(), new.crop(box).tobytes(), index)
            left, _, right, _ = new.crop((0, titles.TITLE[0], titles.W, titles.LINE[1])).getbbox()
            self.assertGreaterEqual(left, titles.LEFT, index)
            self.assertLessEqual(right, titles.RIGHT + 1, index)

    def test_deserted_is_translated_in_every_sheet_that_has_it(self):
        x0, y0, x1, y1 = titles.DESERTED
        for index in range(303, 374):
            old = titles.image(self.original(index))
            word = old.crop((x0, y0, 300, y1))
            if index not in titles.RECORDS:
                self.assertNotEqual(word.tobytes(), titles.image(self.original(303)).crop((x0, y0, 300, y1)).tobytes())
                continue
            new = titles.image(self.new[index])
            self.assertEqual(new.crop((x0, y0, 300, y1)).tobytes(), word.tobytes(), index)  # "DESERT"
            self.assertNotEqual(new.crop((300, y0, x1, y1)).tobytes(), old.crop((300, y0, x1, y1)).tobytes())
            self.assertLessEqual(new.crop((0, y0, 512, y1)).getbbox()[2], old.crop((0, y0, 512, y1)).getbbox()[2] + 1)

    def test_names_are_copied_from_the_original(self):
        for index in (304, 308, 313, 324, 329, 337):  # nome inteiro, com "!", no mesmo lugar relativo
            band = (0, titles.LINE[0], titles.W, titles.LINE[1])
            old, new = (titles.image(d).crop(band) for d in (self.original(index), self.new[index]))
            box = lambda i: (i.getbbox()[2] - 100, 0, i.getbbox()[2], i.height)
            self.assertEqual(old.crop(box(old)).tobytes(), new.crop(box(new)).tobytes(), index)

    def test_labels_stay_in_their_own_space(self):
        areas = [(293, 64, 322, 84), (85, 17, 95, 32), (59, 32, 91, 48), (301, 239, 312, 256), (323, 366, 335, 386)]
        areas += [(x0, top, x1, bottom) for x0, x1, _, top, bottom in menu_labels.LABELS.values()]
        areas += [(x0, top, x1, bottom) for (x0, x1, top, bottom, _), _ in status_labels.STATES.values()]
        areas += [(312, 240, 398, 255), (356, 497, 374, 509)]  # War Funds -> Saldo, File -> Slot
        areas += [area[:1] + area[2:3] + area[1:2] + area[3:4] for area, _ in status_labels.SMALL.values()]
        areas.append((77, 0, 79, 14))  # fim de Job
        areas.append((255, 64, 256, 80))  # borda do B de Bravura
        areas.append((312, 388, 360, 408))  # segundo Speed
        areas.append((444, 128, 453, 133))  # acento de Máx
        old, new = (menu_labels.pixels(d) for d in (self.original(138), self.new[138]))
        self.assertFalse(any(new[y * 512 + 255] for y in range(64, 80)))  # senão vira traço ao lado de "Livro"
        self.assertFalse(any(new[367 * 512 + 313:367 * 512 + 355]))  # senão vira linha embaixo de "Vez"
        changed = [(i % 512, i // 512) for i, (a, b) in enumerate(zip(old, new)) if a != b]
        self.assertTrue(changed)
        for x, y in changed:
            self.assertTrue(any(a <= x < c and b <= y < d for a, b, c, d in areas), (x, y))

    def test_letter_shared_with_the_save_list(self):
        # O jogo desenha "File" com a primeira letra de "Funds": o S de "Saldo" tem de servir para "Slot".
        source, new = menu_labels.pixels(self.original(138)), menu_labels.pixels(self.new[138])
        for (x, up), value in menu_labels.glyph(source, "S").items():
            if value and value < 4:
                self.assertEqual(new[(254 - up) * 512 + 350 + x], value)

    def test_prologue_lines_are_centred_like_the_original(self):
        for index in opening_sheets.PROLOGUE:
            old, new = (ImageChops.invert(opening_sheets.image(d)) for d in (self.original(index), self.new[index]))
            for line in range(16):
                box = (0, line * 32, 512, line * 32 + 32)
                a, b = old.crop(box).getbbox(), new.crop(box).getbbox()
                if a:
                    self.assertLessEqual(abs(a[0] + a[2] - b[0] - b[2]), 4, (index, line))

    def test_state_words_stay_inside_the_rectangles_the_game_cuts(self):
        # Tabela de 0x374694 na libgl2jni.so: x, y, largura e altura pela metade.
        elf = ui_sheets.blocks.ELF.read_bytes()
        cuts = [tuple(2 * v for v in elf[at:at + 4]) for at in range(0x373694, 0x37370C, 4)]
        for text, (area, _) in status_labels.SMALL.items():
            x0, x1, y0, y1, _ = area
            self.assertIn((x0, y0, x1 - x0, y1 - y0), cuts, text)
        for text, ((x0, x1, y0, _, _), _) in status_labels.STATES.items():
            if text in ("Dual Wield", "Quick", "Toad", "Caught", "Death", "Missed", "Blocked", "Target", "Depth"):
                continue  # fora dessa tabela
            self.assertTrue([c for c in cuts if abs(c[0] - x0) <= 2 and abs(c[1] - y0) <= 2
                             and x1 <= c[0] + c[2] + 2], text)

    def test_options_screens_change_only_the_words(self):
        for index in options_screen.RECORDS:
            old, new = (options_screen.picture(d) for d in (self.original(index), self.new[index]))
            self.assertEqual((old.size, old.mode), (new.size, new.mode))
            self.assertNotEqual(old.tobytes(), new.tobytes(), index)
        kept = {32: [(0, 0, 486, 640), (486, 292, 960, 640), (690, 80, 880, 290)],
                91: [(0, 0, 580, 46), (270, 46, 460, 160), (0, 150, 580, 364)],
                109: [(0, 0, 620, 46), (270, 46, 460, 160), (0, 150, 620, 394)]}
        for index, boxes in kept.items():
            old, new = (options_screen.picture(d) for d in (self.original(index), self.new[index]))
            for box in boxes:
                self.assertEqual(old.crop(box).tobytes(), new.crop(box).tobytes(), (index, box))
        for index in options_screen.BUTTONS:  # a moldura do botão fica
            old, new = (options_screen.picture(d) for d in (self.original(index), self.new[index]))
            self.assertEqual(old.getchannel("A").tobytes(), new.getchannel("A").tobytes())
            self.assertEqual(old.crop((0, 0, old.width, 6)).tobytes(), new.crop((0, 0, old.width, 6)).tobytes())

    def test_state_names_do_not_share_space(self):
        areas = [(x0, top, x1, bottom) for (x0, x1, top, bottom, _), _ in status_labels.STATES.values()]
        for i, (a, b, c, d) in enumerate(areas):
            for e, f, g, h in areas[:i]:
                self.assertTrue(c <= e or g <= a or d <= f or h <= b, ((a, b, c, d), (e, f, g, h)))

    def test_buttons_notices_and_title_change_only_the_words(self):
        # O que não é palavra (molduras, setas, números, logotipo, direitos autorais) fica igual.
        kept = {130: [(0, 0, 1024, 96), (0, 96, 224, 324), (225, 128, 320, 220), (420, 125, 768, 324), (0, 812, 1024, 976),
                      (280, 976, 506, 1024), (896, 97, 1024, 222), (928, 224, 1024, 316), (700, 600, 1024, 812)],
                132: [(0, 620, 1024, 1024), (704, 0, 1024, 1024), (0, 22, 9, 145), (573, 0, 704, 145)],
                133: [(0, 256, 1024, 1024), (0, 188, 850, 256), (780, 0, 1024, 190), (0, 140, 400, 188)]}
        for index, boxes in kept.items():
            old, new = ui_sheets.picture(self.original(index)), ui_sheets.picture(self.new[index])
            self.assertNotEqual(old.tobytes(), new.tobytes())
            for box in boxes:
                self.assertEqual(old.crop(box).tobytes(), new.crop(box).tobytes(), (index, box))

    def test_prologue_lines_stay_inside_the_original_ones(self):
        for index, text in opening_sheets.PROLOGUE.items():
            old, new = (ImageChops.invert(opening_sheets.image(d)) for d in (self.original(index), self.new[index]))
            for line in range(16):
                self.assertLessEqual(opening_sheets.width(new, line), opening_sheets.width(old, line), (index, line))
                self.assertEqual(bool(opening_sheets.width(new, line)), line < len(text.split("\n")))

    def test_chapters_keep_the_number_and_the_rule(self):
        old, new = (opening_sheets.image(d) for d in (self.original(137), self.new[137]))
        for top in range(0, 512, 128):
            for box in ((248, top, 512, top + 40), (0, top + 38, 512, top + 44)):
                self.assertEqual(old.crop(box).tobytes(), new.crop(box).tobytes(), box)

    def test_other_records_and_the_file_size_are_kept(self):
        self.assertEqual(len(self.out), len(self.dat))
        for index, (old, new) in enumerate(zip(self.table, images.rows(self.out)[1])):
            self.assertEqual(old[0], new[0])
            if index in self.new:
                self.assertEqual(images.unpacked(self.out, new), self.new[index])
            else:
                self.assertEqual(old, new)
                self.assertEqual(self.dat[old[0]:sum(old[:2])], self.out[new[0]:sum(new[:2])], index)

    def test_skip_question_keeps_file_and_picture_sizes(self):
        with images.fat.OBB.open("rb") as source:
            for name, (_, old) in images.skip_images(source).items():
                new = images.skip_image(name, old)
                self.assertEqual(len(new), len(old))
                self.assertEqual(Image.open(io.BytesIO(new)).size, Image.open(io.BytesIO(old)).size)
                self.assertNotEqual(new, old)

    def test_image_of_another_size_is_refused(self):
        with self.assertRaises(ValueError):
            images.patch(self.dat, {303: b"\0" * 10})


if __name__ == "__main__":
    unittest.main()
