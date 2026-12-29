"""Imagens em PT-BR do g2d.dat: objetivos de batalha e rótulos Bravura/Fé."""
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
import menu_labels
import patch_images as images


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
            for band in ((0, titles.TITLE[0]), (titles.TITLE[1], titles.LINE[0]), (titles.LINE[1], titles.H)):
                box = (0, band[0], titles.W, band[1])
                self.assertEqual(old.crop(box).tobytes(), new.crop(box).tobytes(), index)
            left, _, right, _ = new.crop((0, titles.TITLE[0], titles.W, titles.LINE[1])).getbbox()
            self.assertGreaterEqual(left, titles.LEFT, index)
            self.assertLessEqual(right, titles.RIGHT + 1, index)

    def test_names_are_copied_from_the_original(self):
        for index in (304, 308, 313, 324, 329, 337):  # nome inteiro, com "!", no mesmo lugar relativo
            band = (0, titles.LINE[0], titles.W, titles.LINE[1])
            old, new = (titles.image(d).crop(band) for d in (self.original(index), self.new[index]))
            box = lambda i: (i.getbbox()[2] - 100, 0, i.getbbox()[2], i.height)
            self.assertEqual(old.crop(box(old)).tobytes(), new.crop(box(new)).tobytes(), index)

    def test_labels_stay_in_their_own_space(self):
        areas = [(293, 64, 322, 84), (85, 17, 95, 32), (59, 32, 91, 48), (301, 239, 312, 256), (323, 366, 335, 386)]
        areas += [(x0, top, x1, bottom) for x0, x1, _, top, bottom in menu_labels.LABELS.values()]
        old, new = (menu_labels.pixels(d) for d in (self.original(138), self.new[138]))
        changed = [(i % 512, i // 512) for i, (a, b) in enumerate(zip(old, new)) if a != b]
        self.assertTrue(changed)
        for x, y in changed:
            self.assertTrue(any(a <= x < c and b <= y < d for a, b, c, d in areas), (x, y))

    def test_other_records_and_the_file_size_are_kept(self):
        self.assertEqual(len(self.out), len(self.dat))
        for index, (old, new) in enumerate(zip(self.table, images.rows(self.out)[1])):
            self.assertEqual(old[0], new[0])
            if index in self.new:
                self.assertEqual(images.unpacked(self.out, new), self.new[index])
            else:
                self.assertEqual(old, new)
                self.assertEqual(self.dat[old[0]:sum(old[:2])], self.out[new[0]:sum(new[:2])], index)

    def test_image_of_another_size_is_refused(self):
        with self.assertRaises(ValueError):
            images.patch(self.dat, {303: b"\0" * 10})


if __name__ == "__main__":
    unittest.main()
