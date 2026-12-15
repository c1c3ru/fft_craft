"""Backlog #701: verify the sibling-overlap classification against real data."""
import json
import tempfile
import unittest
from pathlib import Path

import b01_sibling_overlap_701 as m


class SiblingCoveringSyntheticTests(unittest.TestCase):
    def test_finds_covering_sibling_excluding_self(self):
        symbols = [(0x1000, 32, "owner"), (0x1010, 16, "sibling")]
        self.assertIsNone(m.sibling_covering(symbols, 0x1004, 0x1000))
        self.assertEqual(m.sibling_covering(symbols, 0x1010, 0x1000),
                          (0x1010, 16, "sibling"))

    def test_no_sibling_returns_none(self):
        symbols = [(0x1000, 32, "owner")]
        self.assertIsNone(m.sibling_covering(symbols, 0x5000, 0x1000))


class ClassifySyntheticTests(unittest.TestCase):
    def test_slot_covered_by_auto_structural_sibling_is_explained(self):
        symbols = [(0x1000, 16, "owner"), (0x1008, 8, "sibling")]
        checkpoints = {
            0x1000: {"status": "needs_review", "reason": "unexplained_code_slots",
                      "unexplained_slots": ["0x1008"]},
            0x1008: {"status": "auto_structural"},
        }
        explained, unverified = m.classify(symbols, checkpoints)
        self.assertEqual(len(explained), 1)
        self.assertEqual(explained[0]["address"], "0x1000")
        self.assertFalse(unverified)

    def test_slot_with_no_covering_symbol_is_unverified(self):
        symbols = [(0x1000, 16, "owner")]
        checkpoints = {
            0x1000: {"status": "needs_review", "reason": "unexplained_code_slots",
                      "unexplained_slots": ["0x2000"]},
        }
        explained, unverified = m.classify(symbols, checkpoints)
        self.assertFalse(explained)
        self.assertEqual(len(unverified), 1)

    def test_sibling_not_itself_auto_structural_is_unverified(self):
        symbols = [(0x1000, 16, "owner"), (0x1008, 8, "sibling")]
        checkpoints = {
            0x1000: {"status": "needs_review", "reason": "unexplained_code_slots",
                      "unexplained_slots": ["0x1008"]},
            0x1008: {"status": "needs_review"},
        }
        explained, unverified = m.classify(symbols, checkpoints)
        self.assertFalse(explained)
        self.assertEqual(len(unverified), 1)

    def test_sibling_with_no_checkpoint_at_all_is_unverified(self):
        symbols = [(0x1000, 16, "owner"), (0x1008, 8, "sibling")]
        checkpoints = {
            0x1000: {"status": "needs_review", "reason": "unexplained_code_slots",
                      "unexplained_slots": ["0x1008"]},
        }
        explained, unverified = m.classify(symbols, checkpoints)
        self.assertFalse(explained)
        self.assertEqual(len(unverified), 1)

    def test_ignores_checkpoints_that_are_not_unexplained_code_slots(self):
        symbols = [(0x1000, 16, "owner")]
        checkpoints = {
            0x1000: {"status": "needs_review", "reason": "instruction_conflict",
                      "unexplained_slots": []},
        }
        explained, unverified = m.classify(symbols, checkpoints)
        self.assertFalse(explained)
        self.assertFalse(unverified)


class LoadCheckpointsSyntheticTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def write(self, name, value):
        (self.root / name).write_text(json.dumps(value), encoding="utf-8")

    def test_reads_v3_status_from_structural_v3_block(self):
        self.write("00001000.json",
                    {"address": "00001000",
                     "structural_v3": {"status": "needs_review"}})
        out = m.load_checkpoints(self.root)
        self.assertEqual(out[0x1000]["status"], "needs_review")

    def test_falls_back_to_legacy_top_level_status(self):
        self.write("00001008.json",
                    {"address": "00001008", "status": "auto_structural"})
        out = m.load_checkpoints(self.root)
        self.assertEqual(out[0x1008]["status"], "auto_structural")

    def test_v3_block_takes_precedence_over_legacy_status(self):
        self.write("00001000.json",
                    {"address": "00001000", "status": "auto_structural",
                     "structural_v3": {"status": "needs_review",
                                        "reason": "unexplained_code_slots"}})
        out = m.load_checkpoints(self.root)
        self.assertEqual(out[0x1000]["status"], "needs_review")

    def test_non_checkpoint_files_are_ignored(self):
        self.write("SUMMARY.json", {"status": "auto_structural"})
        out = m.load_checkpoints(self.root)
        self.assertFalse(out)


class RealElfAndCorpusTests(unittest.TestCase):
    def test_elf_sha_is_pinned(self):
        self.assertEqual(len(m.ELF_SHA256), 64)

    def test_build_rejects_wrong_elf_sha(self):
        with self.assertRaises(m.SiblingOverlapError):
            m.build(elf_path=Path(__file__))

    def test_every_current_unexplained_code_slots_checkpoint_is_sibling_overlap(self):
        result = m.build()
        self.assertTrue(result["acceptance"]["all_unexplained_code_slots_classified"],
                         f"not sibling-overlap: {result['unverified_by_this_tool']}")
        self.assertTrue(result["sibling_overlap_explained"])

    def test_known_libgcc_pair_is_among_the_explained_siblings(self):
        result = m.build()
        addrs = {e["address"] for e in result["sibling_overlap_explained"]}
        self.assertIn("0x2cabdc", addrs)
        entry = next(e for e in result["sibling_overlap_explained"]
                      if e["address"] == "0x2cabdc")
        names = {s["name"] for s in entry["siblings"]}
        self.assertIn("__aeabi_l2d", names)

    def test_committed_artifact_matches_regeneration(self):
        path = (Path(__file__).resolve().parents[1]
                / "re-results/B01_SIBLING_OVERLAP_701.json")
        committed = json.loads(path.read_text(encoding="utf-8"))
        fresh = m.build()
        self.assertEqual(committed, fresh)


if __name__ == "__main__":
    unittest.main()
