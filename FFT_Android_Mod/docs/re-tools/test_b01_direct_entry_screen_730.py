"""Synthetic branch controls and the pinned #730 direct-edge screen."""
import struct
import tempfile
import unittest
from pathlib import Path

import b01_direct_entry_screen_730 as screen
from b01_thumb_origin_classification_730 import _thumb_branch_target

ROOT = Path(__file__).resolve().parents[2]


class SyntheticControls(unittest.TestCase):
    def test_thumb_blx_aligns_pc_at_halfword_address(self):
        for site in (0x1000, 0x1002):
            with self.subTest(site=site):
                data = struct.pack("<HH", 0xf000, 0xe800)
                _, hits = screen.scan(data, site, {0x1004, 0x1006})
                self.assertEqual(hits["00001004"], [
                    {"site": f"{site:08x}", "isa": "Thumb", "kind": "blx"}])
                self.assertEqual(hits["00001006"], [])

    def test_thumb_bl_does_not_align_pc_to_a_word(self):
        data = struct.pack("<HH", 0xf000, 0xf800)
        _, hits = screen.scan(data, 0x1002, {0x1004, 0x1006})
        self.assertEqual(hits["00001004"], [])
        self.assertEqual(hits["00001006"],
                         [{"site": "00001002", "isa": "Thumb", "kind": "bl"}])

    def test_thumb_blx_fixed_low_bit_must_be_zero(self):
        self.assertEqual(_thumb_branch_target(0xf000, 0xe801, 0x1002), (None, None))

    def test_thumb_blx_negative_displacement_uses_aligned_base(self):
        data = struct.pack("<HH", 0xf7ff, 0xeffe)
        _, hits = screen.scan(data, 0x1002, {0x1000, 0x1002})
        self.assertEqual(hits["00001000"],
                         [{"site": "00001002", "isa": "Thumb", "kind": "blx"}])
        self.assertEqual(hits["00001002"], [])

    def test_a32_b_is_not_a_call_but_can_enter_a_target(self):
        for code in (0xea000000, 0x0a000000):
            with self.subTest(code=code):
                _, hits = screen.scan(struct.pack("<I", code), 0x2000, {0x2008})
                self.assertEqual(hits["00002008"], [
                    {"site": "00002000", "isa": "A32", "kind": "b"}])

    def test_wrong_elf_hash_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "fake.so"
            binary.write_bytes(b"not the pinned ELF")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                screen.build(binary)


class OriginalElfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = screen.build(ROOT / "src/lib/armeabi/libgl2jni.so")

    def test_pinned_sections_and_negative_boundaries(self):
        sections = self.report["sections"]
        self.assertEqual([s["name"] for s in sections], [".plt", ".text"])
        self.assertEqual(sum(s["positions"]["thumb_pairs"] for s in sections), 1238760)
        self.assertEqual(sum(s["positions"]["a32_words"] for s in sections), 619381)
        for s in sections:
            self.assertEqual(s["encoding_candidates"]["002ca898"], [])
            self.assertEqual(s["encoding_candidates"]["002ca89c"], [])
            self.assertFalse([c for hits in s["encoding_candidates"].values()
                              for c in hits if c["isa"] == "Thumb"])
        self.assertEqual(self.report["local_a32_boundary"],
                         {"prior_return": "002ca894", "branch_site": "002ca89c",
                          "target": "002ca8a4"})
        self.assertIs(self.report["thumb_edges_modeled"], False)
        self.assertIs(self.report["runtime_proven"], False)

    def test_committed_report_reproduces(self):
        self.assertEqual((ROOT / "docs/re-results/B01_DIRECT_ENTRY_SCREEN_730.json")
                         .read_text(encoding="utf-8"), screen.render(self.report))


if __name__ == "__main__":
    unittest.main()
