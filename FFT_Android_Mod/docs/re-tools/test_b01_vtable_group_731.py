"""#731: pointer-table edges for 32 of #489's 33 `unreached_unresolved` sources."""
import unittest
from pathlib import Path

import b01_vtable_group_731 as vg

ROOT = Path(__file__).resolve().parents[2]
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"


class ContiguousRunSyntheticTests(unittest.TestCase):
    """The bug this tool exists to avoid: grouping by slot adjacency alone
    (ignoring the value's class) merges unrelated arrays. These synthetic
    cases prove the run stops exactly at the class boundary."""

    def test_stops_when_value_leaves_the_class(self):
        relocs = {0x1000: 10, 0x1004: 11, 0x1008: 12, 0x100c: 999, 0x1010: 13}
        start, end = vg.contiguous_run_within_class(relocs, 0x1004, lambda v: v < 100)
        self.assertEqual((start, end), (0x1000, 0x1008))

    def test_grows_both_directions(self):
        relocs = {0x2000: 1, 0x2004: 2, 0x2008: 3}
        self.assertEqual(vg.contiguous_run_within_class(relocs, 0x2004, lambda v: True),
                          (0x2000, 0x2008))

    def test_non_adjacent_slot_does_not_join(self):
        relocs = {0x3000: 1, 0x3008: 2}  # gap at 0x3004
        self.assertEqual(vg.contiguous_run_within_class(relocs, 0x3000, lambda v: True),
                          (0x3000, 0x3000))

    def test_seed_must_itself_qualify(self):
        relocs = {0x4000: 999}
        with self.assertRaises(vg.VtableGroupError):
            vg.contiguous_run_within_class(relocs, 0x4000, lambda v: v < 100)

    def test_seed_must_be_a_relocation_slot(self):
        with self.assertRaises(vg.VtableGroupError):
            vg.contiguous_run_within_class({}, 0x5000, lambda v: True)


class ReferencingRelocationsSyntheticTests(unittest.TestCase):
    def test_excludes_slots_inside_the_table_itself(self):
        relocs = {0x1000: 1, 0x1004: 2, 0x9000: 0x1004}
        hits = vg.referencing_relocations(relocs, 0x1000, 0x1004)
        self.assertEqual(hits, [{"slot_addr": "00009000", "value": "00001004"}])

    def test_includes_header_slop_before_the_table(self):
        relocs = {0x2000: 0x0ff8}  # 8 bytes before a table starting at 0x1000
        hits = vg.referencing_relocations(relocs, 0x1000, 0x1010)
        self.assertEqual(hits, [{"slot_addr": "00002000", "value": "00000ff8"}])

    def test_excludes_values_before_the_slop_window(self):
        relocs = {0x2000: 0x0fe0}  # 32 bytes before a table starting at 0x1000
        self.assertEqual(vg.referencing_relocations(relocs, 0x1000, 0x1010), [])


class RealElfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = vg.build(ELF)

    def test_elf_identity(self):
        self.assertEqual(self.report["original_elf_sha256"], vg.ELF_SHA256)

    def test_table_is_18_slots_not_the_old_76_slot_estimate(self):
        table = self.report["table"]
        self.assertEqual(table["start"], "0034314c")
        self.assertEqual(table["end"], "00343190")
        self.assertEqual(table["slot_count"], 18)
        self.assertEqual(len(table["slots"]), 18)

    def test_both_target_functions_are_slots_in_that_table(self):
        targets = {s["target"] for s in self.report["table"]["slots"]}
        self.assertIn("00088d70", targets)
        self.assertIn("0008e634", targets)

    def test_every_slot_value_is_a_text_address(self):
        with ELF.open("rb") as stream:
            from elftools.elf.elffile import ELFFile
            text = ELFFile(stream).get_section_by_name(".text")
            lo, hi = text["sh_addr"], text["sh_addr"] + text["sh_size"]
        for slot in self.report["table"]["slots"]:
            value = int(slot["target"], 16)
            self.assertTrue(lo <= value < hi, f"{slot} not in .text [{lo:#x},{hi:#x})")

    def test_the_old_doc_neighbour_claim_is_not_part_of_the_real_table(self):
        # B01_SOURCE_CLASSIFICATION.md §9 named 0x2f1938 as a "neighbour" of
        # the table for 0x8e634. It is not one of the 18 real slots: it comes
        # from an unrelated adjacent run this tool's class check excludes.
        table_values = {s["target"] for s in self.report["table"]["slots"]}
        self.assertNotIn("002f1938", table_values)

    def test_referencing_relocations_are_real_and_reproducible(self):
        self.assertEqual(self.report["referencing_relocations"], [
            {"slot_addr": "00344920", "value": "00343180"},
            {"slot_addr": "00344930", "value": "00343148"},
            {"slot_addr": "00344934", "value": "00343164"},
        ])

    def test_no_text_literal_pool_reference_found(self):
        # Honest negative result, not a gap: see the module docstring.
        self.assertEqual(self.report["text_literal_pool_references_to_table_or_referencers"], [])
        self.assertFalse(self.report["acceptance"]["indirect_call_site_in_text_proven"])
        self.assertTrue(self.report["acceptance"]["edge_proven_by_relocation_not_proximity"])

    def test_committed_artifact_matches_regeneration(self):
        import json
        artifact = ROOT / "docs/re-results/B01_VTABLE_GROUP_731.json"
        self.assertEqual(json.loads(artifact.read_text()), self.report)


if __name__ == "__main__":
    unittest.main()
