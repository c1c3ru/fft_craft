"""Tests for the T06.570 genuine-caller audit (issue #570).

The audit runs against the pinned original ELF only. The full audit takes
~1-3 minutes (whole-.text decode), so the suite runs it once in setUpClass
and asserts on the recorded evidence; the unit tests cover the
sub-function walk on small decoded slices.
"""
import json
import tempfile
import unittest
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB

import b01_overlap_elf_evidence as original
import t06_570_callers as callers

ELF = Path(__file__).resolve().parents[2] / "src/lib/armeabi/libgl2jni.so"


class CallerAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if original.sha256(ELF) != original.PINNED_ELF_SHA:
            raise AssertionError("Wrong ELF file in T06.570 tests")
        cls.result = callers.audit(ELF)

    def test_elf_sha_pinned(self):
        self.assertEqual(self.result["original_elf_sha256"],
                         original.PINNED_ELF_SHA)

    def test_delete_has_one_genuine_caller_zda(self):
        entry = self.result["callers_by_target"]["_ZdlPv"]
        self.assertEqual(entry["status"], "callers_found")
        self.assertEqual(entry["genuine_caller_count"], 1)
        hit = entry["genuine_callers"][0]
        self.assertEqual(hit["site"], "0x002c9122")
        self.assertEqual(hit["instruction"], "bl #0x2c9114")
        self.assertEqual(hit["kind"], "direct_bl")
        self.assertEqual(hit["mode"], "thumb")
        self.assertEqual(hit["containing_function"], "_ZdaPv")
        self.assertEqual(hit["containing_start"], "0x002c9120")
        self.assertTrue(hit["cfg_reachable_from_entry"])
        self.assertTrue(hit["genuine_caller"])
        self.assertEqual(hit["reachability_basis"], "exported_dynamic_symbol")
        # No intra-library direct caller of _ZdaPv itself was found; its
        # reachability rests on the dynamic export, stated as a caveat.
        self.assertEqual(hit["containing_incoming_direct_calls"], [])

    def test_new_array_has_no_genuine_caller(self):
        entry = self.result["callers_by_target"]["_Znaj"]
        self.assertEqual(entry["status"], "unresolved")
        self.assertEqual(entry["genuine_caller_count"], 0)
        self.assertEqual(entry["genuine_callers"], [])

    def test_no_plt_got_or_pointer_callers(self):
        self.assertEqual(self.result["relocations_naming_wrappers"], [])
        self.assertEqual(
            self.result["relative_relocations_with_wrapper_value"], [])
        self.assertEqual(self.result["pointer_table_hits"], [])
        self.assertIn("no .rel.plt/.rel.dyn entry names",
                      self.result["plt_got_callers"])

    def test_fifteen_gap_candidates_none_genuine(self):
        gaps = self.result["gap_candidates"]
        self.assertEqual(len(gaps), 15)
        for cand in gaps:
            with self.subTest(site=cand["site"]):
                self.assertEqual(cand["target"], "0x002c9114")
                self.assertTrue(cand["subfunction_site_cfg_reachable"])
                self.assertIsNotNone(cand["subfunction_entry"])
                self.assertEqual(cand["subfunction_incoming_direct_calls"], [])
                self.assertFalse(cand["subfunction_exported"])
                self.assertFalse(cand.get("genuine_caller", False))
                self.assertEqual(
                    cand["exidx_validation"],
                    "enclosing_subfunction_without_incoming_call")

    def test_gap_candidate_subfunction_entries(self):
        by_site = {c["site"]: c for c in self.result["gap_candidates"]}
        self.assertEqual(by_site["0x002c8bfa"]["subfunction_entry"], "0x002c8bf0")
        self.assertEqual(by_site["0x002c9e70"]["subfunction_entry"], "0x002c9e64")
        self.assertEqual(by_site["0x002ca4a4"]["subfunction_entry"], "0x002ca498")

    def test_scan_coverage_recorded(self):
        scan = self.result["scan"]
        self.assertGreater(scan["functions_scanned"], 6000)
        self.assertGreater(scan["function_bytes_scanned"], 1000000)
        self.assertGreater(scan["gap_bytes_scanned"], 100000)
        self.assertEqual(self.result["direct_hits_total"], 1)
        self.assertEqual(self.result["genuine_callers_total"], 1)

    def test_wrong_elf_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.so"
            bad.write_bytes(b"not an elf")
            with self.assertRaises(ValueError):
                callers.audit(bad)


class SubfunctionWalkTests(unittest.TestCase):
    def _decode(self, code, base):
        md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        md.detail = True
        return {i.address: i for i in md.disasm(code, base)}

    def test_push_before_site_is_entry(self):
        insns = self._decode(bytes.fromhex("08b5fff7f7ff08bd"), 0x2C9120)
        self.assertEqual(
            callers.enclosing_subfunction(insns, 0x2C9122), 0x2C9120)

    def test_return_before_site_gives_none(self):
        # pop {r4,pc} then a new push: the site belongs to the later fn.
        insns = self._decode(
            bytes.fromhex("08b508bd08b5fff7f7ff08bd"), 0x2C9000)
        self.assertEqual(
            callers.enclosing_subfunction(insns, 0x2C9006), 0x2C9004)

    def test_site_not_decoded_gives_none(self):
        insns = self._decode(bytes.fromhex("08b508bd"), 0x2C9000)
        self.assertIsNone(callers.enclosing_subfunction(insns, 0x2C9004))


if __name__ == "__main__":
    unittest.main()
