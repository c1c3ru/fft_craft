"""Legendas em PT-BR dos vídeos: tabela, desenho da faixa e tamanho do arquivo."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "translation/tools"))
import patch_movies

try:
    FACE = patch_movies.font()
except (ImportError, OSError):
    FACE = None


class MoviesTest(unittest.TestCase):
    def test_lines_are_in_order_and_do_not_overlap(self):
        for name, movie in patch_movies.load().items():
            end = 0
            for start, stop, english, portuguese in movie["lines"]:
                with self.subTest(video=name, fala=english):
                    self.assertTrue(end <= start < stop)
                    self.assertTrue(english.strip() and portuguese.strip())
                end = stop

    @unittest.skipIf(FACE is None, "sem Pillow ou sem a fonte P052")
    def test_every_line_fits_the_bar(self):
        for name, movie in patch_movies.load().items():
            for *_, portuguese in movie["lines"]:
                with self.subTest(video=name, fala=portuguese):
                    strip = patch_movies.bar(portuguese, FACE)
                    width, last = patch_movies.WIDTH, patch_movies.HEIGHT - patch_movies.BAR - 1
                    self.assertGreater(max(strip), 150)
                    self.assertEqual(set(strip[:width]) | set(strip[last * width:]),
                                     {patch_movies.BLACK})

    @unittest.skipIf(FACE is None, "sem Pillow ou sem a fonte P052")
    def test_wide_line_is_refused(self):
        with self.assertRaises(ValueError):
            patch_movies.bar("palavra " * 20, FACE)

    def test_repaint_keeps_the_drawing(self):
        frame = bytes(range(256)) * (patch_movies.FRAME // 256) + b"\1" * (patch_movies.FRAME % 256)
        strip = b"\x11" * (patch_movies.WIDTH * (patch_movies.HEIGHT - patch_movies.BAR))
        new = patch_movies.repaint(frame, strip)
        kept, luma = patch_movies.BAR * patch_movies.WIDTH, patch_movies.LUMA
        chroma = kept // 4
        self.assertEqual(len(new), len(frame))
        self.assertEqual(new[:kept], frame[:kept])
        for plane in (luma, luma + luma // 4):
            self.assertEqual(new[plane:plane + chroma], frame[plane:plane + chroma])
            self.assertEqual(set(new[plane + chroma:plane + luma // 4]), {0x80})

    def test_pad_gives_the_exact_size(self):
        self.assertEqual(patch_movies.pad(b"abcd", 4), b"abcd")
        padded = patch_movies.pad(b"abcd", 24)
        self.assertEqual((len(padded), padded[4:12]), (24, struct.pack(">I4s", 20, b"free")))
        for size in (3, 8):
            with self.assertRaises(ValueError):
                patch_movies.pad(b"abcd", size)


if __name__ == "__main__":
    unittest.main()
