"""#730: per-case Thumb-origin classification for #489's `0x2ca89c` and the
#701 libgcc / Thumb residual cases (b01_thumb_origin_classification_730)."""
import json
import struct
import unittest
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB

import b01_thumb_origin_classification_730 as oc

ROOT = Path(__file__).resolve().parents[2]
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"
RESULTS = ROOT / "docs/re-results"


class BranchDecoderSyntheticTests(unittest.TestCase):
    """The decode-independent pattern decoders, on fixed byte fixtures."""

    def test_a32_bl_target_from_real_bytes(self):
        # `bl #0x2ca8a0` at 0x84940 (vorbis_bitrate_addblock, pinned ELF).
        word = struct.unpack("<I", bytes.fromhex("d61709eb"))[0]
        target, kind = oc._a32_branch_target(word, 0x84940)
        self.assertEqual((target, kind), (0x2ca8a0, "bl"))

    def test_a32_blx_immediate_target_synthetic(self):
        # BLX-imm to 0x2ca898 from 0x1000: H=0, imm24=0xB2624.
        target, kind = oc._a32_branch_target(0xFA0B2624, 0x1000)
        self.assertEqual((target, kind), (0x2ca898, "blx"))

    def test_a32_non_branch_word_is_not_a_call(self):
        self.assertEqual(oc._a32_branch_target(0xE1A00000, 0x1000), (None, None))
        self.assertEqual(oc._a32_branch_target(0x000000EA, 0x2ca89c), (None, None))

    def test_thumb_bl_backward_from_real_bytes(self):
        # `bl #0x2c9114` at 0x2c9122 (operator delete[], pinned ELF).
        hw1, hw2 = struct.unpack("<HH", bytes.fromhex("fff7f7ff"))
        target, kind = oc._thumb_branch_target(hw1, hw2, 0x2c9122)
        self.assertEqual((target, kind), (0x2c9114, "bl"))

    def test_thumb_bl_forward_from_real_bytes(self):
        # `bl #0x2ce07c` at 0x2c911a (operator delete, pinned ELF).
        hw1, hw2 = struct.unpack("<HH", bytes.fromhex("04f0afff"))
        target, kind = oc._thumb_branch_target(hw1, hw2, 0x2c911a)
        self.assertEqual((target, kind), (0x2ce07c, "bl"))

    def test_thumb_non_branch_halfwords_are_not_a_call(self):
        self.assertEqual(oc._thumb_branch_target(0x08B5, 0x08BD, 0x1000), (None, None))


class ClassifyThumbCaseSyntheticTests(unittest.TestCase):
    def test_tiny_thumb_function_classified_from_bytes(self):
        # operator delete[] bytes (pinned ELF), decoded standalone.
        data = bytes.fromhex("08b5fff7f7ff08bd")
        decoder = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        decoder.detail = True
        case = oc.classify_thumb_case(decoder, data, 0x2c9120, 0x2c9120,
                                      "operator delete[](void*)", 8)
        self.assertTrue(case["full_range_decoded"])
        self.assertEqual(case["calls"], [{"site": "002c9122", "mnemonic": "bl",
                                          "target": "002c9114"}])
        self.assertEqual(case["calls_in_watch_or_libgcc"], [])
        self.assertEqual(case["trailing_bytes"], None)


class RealElfTests(unittest.TestCase):
    """Facts about the pinned real ELF (`src/lib/armeabi/libgl2jni.so`)."""

    @classmethod
    def setUpClass(cls):
        cls.result = oc.build(ELF, microexec=True)

    def test_elf_sha_matches_pinned(self):
        self.assertEqual(self.result["original_elf_sha256"], oc.ELF_SHA256)

    def test_eight_thumb_cases_classified(self):
        cases = {c["start"]: c for c in self.result["thumb_cases"]}
        self.assertEqual(len(cases), 8)
        self.assertEqual(
            {c["start"]: len(c["calls"]) for c in self.result["thumb_cases"]},
            {"002c9114": 1, "002c9120": 1, "002c99b4": 7, "002c9a24": 3,
             "002c9b10": 14, "002ca124": 1, "002ca194": 1, "002ca214": 24})
        self.assertEqual(self.result["thumb_cases_with_watch_or_libgcc_call"], 0)

    def test_six_thumb_cases_decode_fully_two_have_trailing_bytes(self):
        cases = {c["start"]: c for c in self.result["thumb_cases"]}
        for start in ("002c9114", "002c9120", "002c9a24", "002c9b10", "002ca124", "002ca194"):
            self.assertTrue(cases[start]["full_range_decoded"], start)
        self.assertFalse(cases["002c99b4"]["full_range_decoded"])
        self.assertEqual(cases["002c99b4"]["trailing_bytes"],
                         {"start": "002c99fc", "length": 4, "bytes": "17ffffff",
                          "decodable_as_thumb": False, "decodable_as_a32": False})
        self.assertFalse(cases["002ca214"]["full_range_decoded"])
        self.assertEqual(cases["002ca214"]["trailing_bytes"],
                         {"start": "002ca318", "length": 8, "bytes": "c8ffffffccffffff",
                          "decodable_as_thumb": False, "decodable_as_a32": False})

    def test_seven_checkpoints_agree_and_the_eighth_finds_more(self):
        cases = {c["start"]: c for c in self.result["thumb_cases"]}
        for start in ("002c9114", "002c9120", "002c99b4", "002c9b10",
                      "002ca124", "002ca194", "002ca214"):
            self.assertTrue(cases[start]["checkpoint_agrees"], start)
        # operator new[]: the CFG walk stopped at `pop {r3, pc}`; the
        # full-range decode also sees the two BLs after it (both to Thumb
        # functions, neither into the watch region).
        case = cases["002c9a24"]
        self.assertFalse(case["checkpoint_agrees"])
        self.assertEqual(case["checkpoint_delta"]["only_in_checkpoint"], [])
        self.assertEqual(case["checkpoint_delta"]["only_in_full_range_decode"],
                         ["0x002c9a30 -> 0x002ca114", "0x002c9a34 -> 0x002ca214"])

    def test_libgcc_entries_decode_as_a32_and_0x2ca89c_is_a_branch(self):
        entries = {e["start"]: e for e in self.result["libgcc_entries"]}
        self.assertEqual(len(entries), 10)
        for start in ("002ca8a0", "002ca8a4", "002cabdc", "002cac50",
                      "002cb0c0", "002cb484", "002cb4ac", "002cb830", "002ca878"):
            self.assertTrue(entries[start]["full_range_decoded"], start)
        self.assertIsNone(entries["002ca898"]["size"])  # zero-size alias
        drsub = entries["002ca898"]["first_instructions"]
        self.assertEqual(drsub[0]["address"], "002ca898")
        self.assertEqual(drsub[0]["mnemonic"], "eor")
        self.assertEqual(drsub[1], {"address": "002ca89c", "bytes": "000000ea",
                                    "mnemonic": "b", "op_str": "#0x2ca8a4"})

    def test_no_a32_direct_caller_for_drsub_and_known_callers_for_helpers(self):
        sites = self.result["a32_direct_sites_by_watch_target"]
        self.assertEqual(sites, {"002ca898": 0, "002ca89c": 0, "002ca8a0": 20,
                                 "002ca8a4": 57, "002cac50": 72})
        hits = self.result["a32_direct_caller_scan"]["watch_hits_by_target"]
        self.assertIn({"site": "00084940", "mnemonic": "bl", "bytes": "d61709eb",
                       "in_function": "00084790",
                       "function_name": "vorbis_bitrate_addblock"},
                      hits["002ca8a0"])
        self.assertIn({"site": "00088884", "mnemonic": "bl", "bytes": "060809eb",
                       "in_function": "00088718",
                       "function_name": "_ve_envelope_init"},
                      hits["002ca8a4"])

    def test_no_direct_a32_to_thumb_transition_and_no_literal_resolution(self):
        scan = self.result["a32_direct_caller_scan"]
        self.assertEqual(scan["blx_imm_odd_targets"], [])
        self.assertEqual(scan["totals"]["blx_bx_reg_sites"], 3534)
        self.assertEqual(scan["blx_bx_reg_literal_resolved"], [])
        self.assertEqual(scan["totals"]["intervals_decoded"], 6321)
        self.assertEqual(scan["totals"]["instructions"], 380777)
        self.assertEqual(scan["totals"]["bytes_decoded"], 1523108)
        self.assertEqual(scan["totals"]["intervals_early_stop"], 1044)

    def test_raw_word_screen_finds_no_pointer_to_0x2ca89c(self):
        raw = self.result["raw_word_occurrences"]
        self.assertEqual(raw["002ca89c"]["occurrences"], [])
        self.assertEqual([(h["section"], h["vaddr"]) for h in raw["002ca898"]["occurrences"]],
                         [(".dynsym", "0002383c")])
        self.assertEqual([(h["section"], h["vaddr"]) for h in raw["002ca215"]["occurrences"]],
                         [(".dynsym", "00022e1c"), (".got", "00347d54")])

    def test_branch_pattern_scans_find_nothing_for_drsub(self):
        patterns = self.result["branch_pattern_scan"]
        for target in ("002ca898", "002ca89c"):
            self.assertEqual(patterns["a32_bl_blx_immediate"][target], {"bl": [], "blx": []})
            self.assertEqual(patterns["thumb_bl_blx_immediate"][target], [])
        self.assertEqual({k: len(v["bl"]) for k, v in
                          patterns["a32_bl_blx_immediate"].items()},
                         {"002ca898": 0, "002ca89c": 0, "002ca8a0": 39,
                          "002ca8a4": 115, "002cac50": 121})

    def test_checkpoint_cross_check_finds_nothing_for_drsub(self):
        cross = self.result["checkpoint_cross_check"]
        self.assertEqual(cross["entries_into_region"], 208)
        self.assertEqual(cross["entries_into_drsub_or_0x2ca89c"], 0)
        self.assertEqual(cross["entries_into_float_helpers"], 11)

    def test_microexecution_idivmod_and_drsub_results(self):
        micro = self.result["microexecution"]
        idiv = micro["aeabi_idivmod_100_7"]
        self.assertIsNone(idiv["error"])
        self.assertEqual((idiv["r0"], idiv["r1"]), ("0000000e", "00000002"))
        idiv2 = micro["aeabi_idivmod_7_2"]
        self.assertIsNone(idiv2["error"])
        self.assertEqual((idiv2["r0"], idiv2["r1"]), ("00000003", "00000001"))
        drsub = micro["aeabi_drsub_5_3"]
        self.assertIsNone(drsub["error"])
        self.assertEqual((drsub["r0"], drsub["r1"]), ("00000000", "c0000000"))
        self.assertIn("002ca89c", drsub["visited"])
        self.assertIn("002ca8a4", drsub["visited"])

    def test_microexecution_thumb_functions(self):
        micro = self.result["microexecution"]
        delete = micro["thumb_operator delete(void*)"]
        self.assertIsNone(delete["error"])
        self.assertEqual(delete["calls_observed"], [])
        self.assertEqual(delete["end_pc"], "20000000")
        delete_array = micro["thumb_operator delete[](void*)"]
        self.assertIsNone(delete_array["error"])
        self.assertEqual(delete_array["calls_observed"],
                         [{"site": "002c9122", "mnemonic": "bl", "target": "002c9114"}])
        new = micro["thumb_operator new(unsigned int)"]
        self.assertIn({"site": "002c99c6", "mnemonic": "bl", "target": "002ce06c"},
                      new["calls_observed"])
        self.assertIn("UC_ERR_READ_UNMAPPED", new["error"])
        for name in ("thumb___gxx_personality_v0", "thumb___cxa_type_match",
                     "thumb___cxa_call_unexpected"):
            self.assertIn("UC_ERR_READ_UNMAPPED", micro[name]["error"])

    def test_acceptance_marks_nothing_proven_and_lists_unresolved(self):
        acceptance = self.result["acceptance"]
        self.assertFalse(acceptance["thumb_source_for_0x2ca89c_found"])
        self.assertFalse(acceptance["a32_direct_caller_for_0x2ca89c_found"])
        self.assertTrue(acceptance["a32_direct_callers_for_float_helpers_found"])
        self.assertFalse(acceptance["thumb_edges_modeled"])
        self.assertEqual(len(self.result["unresolved"]), 6)

    def test_committed_artifact_matches_regeneration(self):
        committed = (RESULTS / "B01_THUMB_ORIGIN_730.json").read_text()
        regenerated = (oc.build(ELF, microexec=True))
        self.assertEqual(json.loads(committed), regenerated)


if __name__ == "__main__":
    unittest.main()
