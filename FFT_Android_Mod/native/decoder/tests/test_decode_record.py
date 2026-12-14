"""Host tests of the actual C decoder; optional byte-for-byte OBB audit."""
import ctypes as c
import os
from pathlib import Path
import random
import struct
import subprocess
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[3]
HEADER, SHORT_INPUT, SHORT_OUTPUT, FORMAT, TRAILING, SIZE = range(1, 7)


def pack(data, compressed=True):
    return struct.pack("<4I", 0, 2 if compressed else 0, len(data), 0) + (
        zlib.compress(data) if compressed else data
    )


class Decoder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.dir.cleanup)
        lib = Path(cls.dir.name) / "decoder.so"
        subprocess.run([
            os.environ.get("CC", "cc"), "-std=c11", "-O2", "-Wall", "-Wextra",
            "-Werror", "-shared", "-fPIC", str(ROOT / "native/decoder/decode_record.c"),
            "-lz", "-o", str(lib)
        ], check=True)
        cls.decode = c.CDLL(str(lib)).fft_decode_record
        cls.decode.argtypes = [c.c_void_p, c.c_size_t, c.c_size_t, c.c_void_p,
                               c.c_size_t, c.c_size_t, c.POINTER(c.c_size_t)]
        cls.decode.restype = c.c_int

    def call(self, record, capacity, *, size=None, padding=0):
        guard = b"guard123"
        dest = c.create_string_buffer(guard + bytes(capacity) + guard,
                                      capacity + 2 * len(guard))
        n = c.c_size_t(12345)
        status = self.decode(record, len(record), len(record) if size is None else size,
                             c.byref(dest, len(guard)), capacity, padding, c.byref(n))
        self.assertEqual(dest.raw[:len(guard)], guard)
        self.assertEqual(dest.raw[-len(guard):], guard)
        if status:
            self.assertEqual(n.value, 0)
        return status, dest.raw[len(guard):len(guard) + n.value]

    def test_double_discount_regression(self):
        plain = b"FFT" * 65000
        record = pack(plain)
        self.assertEqual(self.call(record, len(plain), size=len(record)-16)[0], SHORT_INPUT)
        self.assertEqual(self.call(record, len(plain)), (0, plain))

    def test_size_and_truncated_header(self):
        self.assertEqual(self.call(bytes(15), 50)[0], HEADER)
        self.assertEqual(self.call(pack(b"hello"), 5, size=999)[0], SHORT_INPUT)

    def test_truncated_trailer_is_not_success(self):
        plain = bytes(32768)
        self.assertEqual(self.call(pack(plain)[:-1], len(plain))[0], SHORT_INPUT)

    def test_padding_is_explicit_and_exact(self):
        record = pack(b"abc") + bytes(3)
        self.assertEqual(self.call(record, 3)[0], TRAILING)
        self.assertEqual(self.call(record, 3, padding=2)[0], TRAILING)
        self.assertEqual(self.call(record, 3, padding=3), (0, b"abc"))
        self.assertEqual(self.call(record[:-1] + b"x", 3, padding=3)[0], TRAILING)

    def test_uncompressed(self):
        record = pack(b"abc", compressed=False)
        self.assertEqual(self.call(record, 3), (0, b"abc"))
        self.assertEqual(self.call(record, 2)[0], SHORT_OUTPUT)
        self.assertEqual(self.call(record[:-1], 3)[0], SHORT_INPUT)
        self.assertEqual(self.call(record + b"\0", 3, padding=1), (0, b"abc"))
        self.assertEqual(self.call(pack(b"", compressed=False), 0), (0, b""))

    def test_exact_and_one_less(self):
        rng = random.Random(67)
        for length in [0, 1, 32767, 32768, 32769, 262144]:
            with self.subTest(length=length):
                plain = rng.randbytes(length)
                record = pack(plain)
                self.assertEqual(self.call(record, length), (0, plain))
                if length:
                    self.assertEqual(self.call(record, length-1)[0], SHORT_OUTPUT)

    def test_declared_size_must_match_stream(self):
        record = bytearray(pack(b"abc"))
        struct.pack_into("<I", record, 8, 2)
        self.assertEqual(self.call(bytes(record), 2)[0], SHORT_OUTPUT)
        self.assertEqual(self.call(bytes(record), 3)[0], SIZE)
        struct.pack_into("<I", record, 8, 4)
        self.assertEqual(self.call(bytes(record), 4)[0], SIZE)

    def test_corrupt_checksum_and_concatenation(self):
        record = pack(b"abc")
        self.assertEqual(self.call(record[:-1]+bytes([record[-1] ^ 1]), 3)[0], FORMAT)
        self.assertEqual(self.call(record+zlib.compress(b"x"), 3)[0], TRAILING)

    def test_compressed_overlap_is_rejected(self):
        data = c.create_string_buffer(pack(b"abc"))
        n = c.c_size_t(12345)
        self.assertEqual(self.decode(data, len(data)-1, len(data)-1, c.byref(data, 8),
                                     3, 0, c.byref(n)), FORMAT)
        self.assertEqual(n.value, 0)
