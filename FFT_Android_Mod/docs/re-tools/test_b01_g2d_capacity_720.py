"""Tests for b01_g2d_capacity_720.py: synthetic logic plus real ELF/OBB when present."""
import hashlib
import struct
import unittest
import zlib
from pathlib import Path

import b01_g2d_capacity_720 as cap

ROOT = Path(__file__).resolve().parents[2]
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"
ELF_SHA = "bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc"


def fake_dat(plains):
    recs, table = [], []
    off = 32
    blob = b""
    for p in plains:
        z = zlib.compress(p)
        rec = struct.pack("<4I", 0, 2, len(p), 0) + z
        table.append((off + len(blob), len(rec)))
        blob += rec
    t = 32 + len(blob)
    head = struct.pack("<8I", 0, 0, t, len(plains), 0, 0, 0, 0)
    tab = b"".join(struct.pack("<4I", o, n, 0, 0) for o, n in table)
    return head + blob + tab


class Synthetic(unittest.TestCase):
    def test_exact_and_over_capacity(self):
        dat = fake_dat([b"a" * 10, b"b" * 20])
        r = cap.analyze_dat(dat, capacity=10)
        self.assertEqual([e["exceeds_capacity"] for e in r["entries"]], [False, True])

    def test_exact_capacity_fits(self):
        r = cap.analyze_dat(fake_dat([b"a" * 16]), capacity=16)
        self.assertFalse(r["entries"][0]["exceeds_capacity"])

    def test_bl_target(self):
        self.assertEqual(cap.bl_target(0xEB000000, 0x100), 0x108)
        self.assertIsNone(cap.bl_target(0xE1A00000, 0x100))

    def test_capacities(self):
        self.assertEqual(cap.WORKMEM_USABLE, 4195328)
        self.assertEqual(cap.WORKMEM_ALLOC, 4195392)
        self.assertEqual(cap.RAW_GETBUF_CAPACITY, 131072)


class RealElf(unittest.TestCase):
    @unittest.skipUnless(ELF.exists(), "pinned ELF required")
    def test_site_providers(self):
        b = ELF.read_bytes()
        self.assertEqual(hashlib.sha256(b).hexdigest(), ELF_SHA)
        self.assertTrue(all(cap.elf_words_ok(b).values()))
        d = cap.site_destinations(b)
        self.assertEqual({s for s, g in d.items() if g == cap.WORKMEM_GET}, set(cap.SITES_WORKMEM))
        self.assertEqual({s for s, g in d.items() if g == cap.RAW_GETBUF}, set(cap.SITES_RAW))


if __name__ == "__main__":
    unittest.main()
