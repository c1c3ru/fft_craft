"""Legendas em PT-BR dos vídeos: tabela, desenho da faixa e tamanho do arquivo."""
import io
import struct
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "translation/tools"))
import patch_movies

try:
    import intro_movie
except ImportError:
    intro_movie = None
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

    def test_insert_checks_everything_before_writing(self):
        table = {"a": {"offset": 4, "size": 12}, "b": {"offset": 20, "size": 12}}
        old = b"----" + b"\0\0\0\x0cftypold1" + b"----" + b"\0\0\0\x0cftypold2" + b"--"
        with tempfile.TemporaryDirectory() as name, patch.object(patch_movies, "load", lambda: table):
            folder = Path(name)
            obb = folder / "obb"
            obb.write_bytes(old)
            (folder / "a.mp4").write_bytes(b"\0\0\0\x0cftypnew1")
            (folder / "b.mp4").write_bytes(b"curto")
            with self.assertRaises(SystemExit):
                patch_movies.insert(obb, folder)
            self.assertEqual(obb.read_bytes(), old)
            (folder / "b.mp4").write_bytes(b"\0\0\0\x0cftypnew2")
            with redirect_stdout(io.StringIO()):
                patch_movies.insert(obb, folder)
            self.assertEqual(obb.read_bytes(), old.replace(b"old", b"new"))


@unittest.skipIf(intro_movie is None, "sem numpy ou opencv")
class IntroTest(unittest.TestCase):
    def test_keys_match_the_table(self):
        lines = patch_movies.load()["09"]["lines"]
        self.assertEqual([line[:2] for line in lines[:-1]],
                         [[keys[0][0], keys[-1][0]] for keys in intro_movie.KEYS])
        self.assertEqual(lines[-1][:2], [intro_movie.TITLE_FIRST, intro_movie.TITLE_LAST])

    def test_window_follows_the_curtain(self):
        keys = intro_movie.KEYS[1]
        self.assertIsNone(intro_movie.window(keys, 235))
        self.assertEqual(intro_movie.window(keys, 262), [0, intro_movie.ALL, 1])
        self.assertEqual(intro_movie.window(keys, 249)[2], 0.5)
        self.assertEqual(intro_movie.window(keys, 381)[0], 138.5)


if __name__ == "__main__":
    unittest.main()
