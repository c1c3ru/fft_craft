"""Nomes de lugares em PT-BR: a folha e as listas do mapa e os cartões das cenas.

A classe Install roda no PC o código C que vai para o jogo, com uma tabela simulada.
Isso não prova o funcionamento no aparelho."""
import ctypes
import mmap
import re
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "translation/tools"))
try:
    import place_names as places
except ImportError as error:
    raise unittest.SkipTest(f"sem pillow: {error}")
import patch_images as images

ELF = places.ELF.read_bytes()
PACKED = (places.OUTPUT / "places_sheet.z").read_bytes()
SHEET = places.sheet_image(zlib.decompress(PACKED))
SOURCE = (places.OUTPUT / "places_ptbr.c").read_text()
OFFSETS = [int(n) for n in re.findall(r"\{\d+, 0x\w+, (\d+)\}", SOURCE)]
FRAMES = [int(n) for n in re.findall(r"\{(\d+), 0x\w+, \d+\}", SOURCE)]
SIGN_OFFSETS, OFFSETS = OFFSETS[:len(places.SIGNS)], OFFSETS[len(places.SIGNS):]
WORDS = [int(n, 16) for n in re.findall(r"0x(\w{8}),", SOURCE)]
HAS_OBB = images.fat.OBB.stat().st_size == images.fat.SIZE


def pieces(words):
    """Recortes sem sombra de uma lista, como o jogo os lê, da esquerda para a direita."""
    count = words[0]
    found = [struct.unpack("<4B4B", struct.pack("<2I", *words[3 + 2 * i:5 + 2 * i])) for i in range(count)]
    half = count // 2
    for shadow, main in zip(found[:half], found[half:]):  # mesma palavra, 2 à direita e abaixo
        assert (shadow[0], shadow[1], shadow[2:4], shadow[4:]) == (main[0] + 2, main[1] + 2, (0, 0x60), main[4:])
        assert main[2:4] == (0, 0)
    return [(x - 128, y - 128, w, h, u, v) for x, y, _, _, h, w, v, u in found[half:]]


def cut(sheet, piece):
    _, _, w, h, u, v = piece
    return places.without_glow(sheet.crop((2 * u, 2 * v, 2 * (u + w), 2 * (v + h))))


class Map(unittest.TestCase):
    def test_names_stay_centred_and_words_do_not_touch(self):
        self.assertEqual(len(OFFSETS), len(places.MAP))
        for text, offset in zip(places.MAP, OFFSETS):
            row = pieces(WORDS[offset:])
            self.assertEqual(len(row), len(text.split(" ")), text)
            ink = [(2 * p[0] + box[0], 2 * p[0] + box[2]) for p in row for box in [cut(SHEET, p).getbbox()]]
            for (_, end), (start, _) in zip(ink, ink[1:]):
                self.assertIn(start - end, range(6, 10), text)
            self.assertLessEqual(abs(ink[0][0] + ink[-1][1]), 8, text)
            self.assertLessEqual(ink[-1][1] - ink[0][0], 360, text)

    def test_signs_start_where_the_original_does(self):
        self.assertEqual(FRAMES, [*places.SIGNS, *range(67, 111)])
        for text, offset in zip(places.SIGNS.values(), SIGN_OFFSETS):
            (x, y, w, _, _, _), = pieces(WORDS[offset:])
            self.assertEqual((x, y), (0, places.SIGN_DROP), text)
            self.assertLessEqual(w, 72, text)

    @unittest.skipUnless(HAS_OBB, "sem o OBB (Git LFS)")
    def test_generated_files_are_current_and_words_are_right(self):
        dat = images.g2d.read_g2d(images.fat.OBB)
        data = images.unpacked(dat, images.rows(dat)[1][places.SHEET])
        for name, content in places.map_files(data, ELF).items():
            # O fluxo zlib pode variar entre versões; o conteúdo não.
            read = zlib.decompress if name.endswith(".z") else bytes
            self.assertEqual(read((places.OUTPUT / name).read_bytes()), read(content), name)
        old, letters = places.sheet_image(data), places.alphabet(places.sheet_image(data))
        for number in places.OTHERS:  # Aries, Libra, números e "/" ficam idênticos
            for _, _, w, h, u, v, _ in places.frame(ELF, number)[1]:
                box = (2 * u, 2 * v, 2 * (u + w), 2 * (v + h))
                self.assertEqual(old.crop(box).tobytes(), SHEET.crop(box).tobytes(), number)
        for text, offset in zip([*places.SIGNS.values(), *places.MAP], SIGN_OFFSETS + OFFSETS):
            for name, piece in zip(text.split(" "), pieces(WORDS[offset:])):
                if name in places.KEPT:
                    number, index = places.KEPT[name]
                    _, _, w, h, u, v, _ = [p for p in places.frame(ELF, number)[1] if not p[6]][index]
                    expected = cut(old, (0, 0, w, 14, u, v))
                else:
                    expected = places.word(name, letters).point(lambda v: v // 17 * 17)  # 4 bits
                got, expected = cut(SHEET, piece), places.without_glow(expected)
                self.assertEqual(got.crop(got.getbbox()).tobytes(),
                                 expected.crop(expected.getbbox()).tobytes(), name)


class Install(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)

    def load(self, name):  # cada teste com a sua cópia: a biblioteca guarda estado
        library = Path(self.folder.name) / f"{name}.so"
        jni = ROOT / "native/jni"
        subprocess.run(["cc", "-std=gnu11", "-shared", "-fPIC", "-O2", "-Wall", "-Wextra", "-Werror", "-I", jni,
                        jni / "dat_places.c", places.OUTPUT / "places_ptbr.c", places.OUTPUT / "places_sheet.S",
                        "-lz", "-o", library], check=True)
        lib = ctypes.CDLL(str(library))
        lib.fft_places_install.argtypes = [ctypes.c_size_t]
        lib.fft_places_sheet.argtypes = [ctypes.c_void_p, ctypes.c_int]
        game = mmap.mmap(-1, 0x3DE000, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS | 0x40)  # MAP_32BIT
        base = ctypes.addressof(ctypes.c_char.from_buffer(game))
        self.assertLess(base, 1 << 32)
        start = places.FRAMES
        original = struct.unpack_from("<120I", ELF, start - places.DATA_DELTA)
        struct.pack_into("<120I", game, start, *(base + v for v in original))
        return lib, game, base

    def test_only_the_names_change_and_the_sheet_comes_along(self):
        lib, game, base = self.load("good")
        buffer = ctypes.create_string_buffer(b"\x11" * 0x20000, 0x20000)
        lib.fft_places_sheet(buffer, 0x20000)
        self.assertEqual(buffer.raw, b"\x11" * 0x20000)  # antes de instalar, nada muda
        before = bytes(game)
        self.assertEqual(lib.fft_places_install(base), 0)
        lists = ctypes.addressof(ctypes.c_uint32.in_dll(lib, "fft_place_frames"))
        expected = bytearray(before)
        for number, offset in zip(FRAMES, SIGN_OFFSETS + OFFSETS, strict=True):
            struct.pack_into("<I", expected, places.FRAMES + 4 * number, (lists + 4 * offset) & 0xFFFFFFFF)
        self.assertEqual(bytes(game), bytes(expected))
        lib.fft_places_sheet(buffer, -1)
        self.assertEqual(buffer.raw, b"\x11" * 0x20000)  # leitura falhou: não mexe
        lib.fft_places_sheet(buffer, 0x20000)
        self.assertEqual(buffer.raw, zlib.decompress(PACKED))

    def test_unexpected_table_keeps_everything_original(self):
        lib, game, base = self.load("bad")
        struct.pack_into("<I", game, places.FRAMES + 4 * 110, 0)
        before = bytes(game)
        self.assertEqual(lib.fft_places_install(base), -1)
        self.assertEqual(bytes(game), before)
        buffer = ctypes.create_string_buffer(0x20000)
        lib.fft_places_sheet(buffer, 0x20000)
        self.assertEqual(buffer.raw, bytes(0x20000))


@unittest.skipUnless(HAS_OBB, "sem o OBB (Git LFS)")
class Cards(unittest.TestCase):
    PROPER = {197, 201, 202, 206, 210, 213, 217, 219, 222}  # só o nome próprio
    EMPTY = set(range(291, 301))

    def test_every_card_is_translated_and_fits(self):
        self.assertEqual(set(places.CARDS) | self.PROPER | self.EMPTY, set(range(176, 303)))
        dat = images.g2d.read_g2d(images.fat.OBB)
        table = images.rows(dat)[1]
        old = {i: images.unpacked(dat, table[i]) for i in range(176, 303)}
        new = places.cards(old, images.unpacked(dat, table[places.SHEET]))
        for index, data in new.items():
            self.assertEqual((data[:18], data[-26:], len(data)), (old[index][:18], old[index][-26:], len(old[index])))
            self.assertEqual(set(data[21:-26:4]), {255})  # opaco, como o original
            left, top, right, bottom = places.card_image(data).getbbox()
            self.assertLessEqual(abs(left + right - 512), 4, index)
            self.assertGreaterEqual(min(left, 512 - right, top, 80 - bottom), 3, index)
        for index in self.EMPTY:
            self.assertIsNone(places.card_image(old[index]).getbbox())

    def test_text_that_does_not_fit_is_refused(self):
        dat = images.g2d.read_g2d(images.fat.OBB)
        table = images.rows(dat)[1]
        letters = places.alphabet(places.sheet_image(images.unpacked(dat, table[places.SHEET])))
        with self.assertRaises(ValueError):
            places.card(images.unpacked(dat, table[176]), " ".join(["Castelo de Eagrose"] * 4), letters)


if __name__ == "__main__":
    unittest.main()
