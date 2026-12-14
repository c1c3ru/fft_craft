"""Local regression for the Android 13 logo trace. No payload is exported."""
import hashlib
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OBB = ROOT / "obb-data/main.202000.com.square_enix.android_googleplay.FFT_en2.obb"
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"


class LogoDecode(unittest.TestCase):
    @unittest.skipUnless(OBB.exists() and OBB.stat().st_size > 1024 and ELF.exists(), "local OBB and ARM ELF required")
    def test_index_three_input_limit(self):
        with ELF.open("rb") as elf:
            self.assertEqual(hashlib.file_digest(elf, "sha256").hexdigest(),
                             "bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc")
            for pc, word in ((0xb6244, 0xe2437010), (0xb6264, 0xe3a05010)):
                elf.seek(pc)
                self.assertEqual(int.from_bytes(elf.read(4), "little"), word)
        with OBB.open("rb") as image:
            self.assertEqual(hashlib.file_digest(image, "sha256").hexdigest(),
                             "ca56bc16ab20f0f395bf1bdb7651b0073698090d395ac76687dc1aabcca370e3")
        with OBB.open("rb") as image:
            # Physical match to the 24 bytes observed in PID 6933.
            image.seek(215187456)
            chunk = image.read(518)
        self.assertEqual(chunk[:24].hex(), "594f5800020000002c08070000000000789cedc1c10d4040")
        for end, size, complete in ((502, 460827, False), (518, 460844, True)):
            with self.subTest(end=end):
                stream = zlib.decompressobj()
                output = stream.decompress(chunk[16:end], 460845)
                self.assertEqual(len(output), size)
                self.assertEqual(stream.eof, complete)
                self.assertFalse(stream.unused_data or stream.unconsumed_tail)
