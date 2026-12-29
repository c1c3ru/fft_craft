"""Palavras em PT-BR da folha de personagens (fftpack.bin, entrada 21)."""
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
import unittest.mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "translation/tools"))
import unit_sheet as sheet

OBB = sheet.opening.fat.OBB


@unittest.skipUnless(OBB.stat().st_size == sheet.opening.fat.SIZE, "sem o OBB (Git LFS)")
class UnitSheet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with OBB.open("rb") as stream:
            cls.old = sheet.place(stream)[2]
        cls.new = sheet.translate(cls.old)

    def test_only_the_words_change(self):
        areas = [(x0, base - 6, x1, base + 4) for (x0, x1, base), _ in sheet.WORDS.values()]
        old, new = sheet.pixels(self.old), sheet.pixels(self.new)
        changed = [(i % sheet.W, i // sheet.W) for i, (a, b) in enumerate(zip(old, new)) if a != b]
        for a, b, c, d in areas:
            self.assertTrue(any(a <= x < c and b <= y < d for x, y in changed), (a, b))
        for x, y in changed:
            self.assertTrue(any(a <= x < c and b <= y < d for a, b, c, d in areas), (x, y))

    def test_word_areas_hold_only_the_word(self):
        # Nada desenhado encosta por fora na área apagada (senão um pedaço de outra figura sumiria).
        old = sheet.pixels(self.old)
        for name, ((x0, x1, base), _) in sheet.WORDS.items():
            for y in range(base - 6, base + 4):
                for inside, outside in ((x0, x0 - 1), (x1 - 1, x1)):
                    if outside < sheet.W:
                        self.assertFalse(old[y * sheet.W + inside] and old[y * sheet.W + outside], (name, y))

    def test_text_that_does_not_fit_is_refused(self):
        with unittest.mock.patch.dict(sheet.WORDS, {"1st": ((193, 207, 286), "Equipado")}):
            with self.assertRaises(ValueError):
                sheet.translate(self.old)

    def test_written_into_a_copy(self):
        with tempfile.TemporaryDirectory(dir=Path.home() / ".cache") as folder:
            copy = Path(folder) / "copy.obb"
            shutil.copyfile(OBB, copy)
            sheet.main(copy)
            with copy.open("rb") as stream:
                clusters, at, data = sheet.place(stream)
            self.assertEqual(data, self.new)
            spans = sorted(sheet.opening.spans(clusters, at, len(data)))
            with OBB.open("rb") as a, copy.open("rb") as b:
                position = 0
                for start, size in [*spans, (OBB.stat().st_size, 0)]:
                    while position < start:
                        step = min(1 << 24, start - position)
                        self.assertEqual(a.read(step), b.read(step))
                        position += step
                    position = start + size
                    a.seek(position), b.seek(position)
            with self.assertRaises(ValueError):  # já traduzida
                sheet.main(copy)


if __name__ == "__main__":
    unittest.main()
