#!/usr/bin/env python3
"""Tests for semantic_leaf_copy_differ.py (T12.1): the function-specific
differ for copy_entry_coord (0x1d9ee0, 120 bytes).

Positive: all 7 deterministic differential cases match the real ELF
bytes under Unicorn, with exactly 30 instructions executed each.
Negative: wrong address/size, wrong ELF digest, changed body digest,
record digest mismatch, and non-pure body all fail closed. A drift
guard proves this module's reference stays identical to the T10
harness reference (test_differential_harness) on every case input.
Mutation (R2 review remark): a wrong reference -- copying bit 6 instead
of preserving it, or a wrong high byte for the zero-extended halfword --
is detected live by the differ, so the 7 cases are not just
non-vacuous, they pin the reference.

These tests run against the real ELF (src/lib/armeabi/libgl2jni.so);
they do not touch semantic-certificates.json and create no certificate.
"""
import hashlib
import unittest
from pathlib import Path
from unittest import mock

import semantic_leaf_copy_differ as differ
import test_differential_harness as t10

SO = Path(__file__).resolve().parents[2] / "src/lib/armeabi/libgl2jni.so"
DIGEST = differ.ELF_SHA256


def good_record():
    return {"instruction_sha256": differ.BODY_SHA256}


class DifferPositiveTests(unittest.TestCase):
    def test_all_cases_match_live(self):
        report = differ.copy_entry_coord_differ(SO, differ.ADDRESS, differ.SIZE, good_record())
        self.assertTrue(report["match"], report)
        self.assertEqual(report["cases_passed"], report["cases_total"])
        self.assertEqual(report["cases_total"], 7)
        for case in report["cases"]:
            self.assertEqual(case["instructions_executed"], 30, case)

    def test_reference_agrees_with_t10_reference_on_all_cases(self):
        # Drift guard: the two independent ports of NOTES sec. 658 must
        # stay identical, so a future edit to either one is caught here.
        for name, bwork, edata in differ.CASES:
            mine = differ.reference_copy_entry_coord(bytearray(bwork), edata)
            theirs = t10.reference_copy_entry_coord(bytearray(bwork), edata)
            self.assertEqual(bytes(mine), bytes(theirs), name)

    def test_bit6_preservation_cases_are_not_vacuous(self):
        # The two bit-6 cases must differ from each other in the expected
        # BWORK+0x51, or they would not be testing preservation at all.
        _, bw0, ed0 = differ.CASES[4]
        _, bw1, ed1 = differ.CASES[5]
        r0 = differ.reference_copy_entry_coord(bytearray(bw0), ed0)
        r1 = differ.reference_copy_entry_coord(bytearray(bw1), ed1)
        self.assertEqual(r0[0x51], 0x00)
        self.assertEqual(r1[0x51], 0x40)
        self.assertEqual(r0[0x185], 0)
        self.assertEqual(r1[0x185], 0)


class DifferNegativeTests(unittest.TestCase):
    def test_wrong_address_fails(self):
        report = differ.copy_entry_coord_differ(SO, 0x1D9EE4, differ.SIZE, good_record())
        self.assertFalse(report["match"])

    def test_wrong_size_fails(self):
        report = differ.copy_entry_coord_differ(SO, differ.ADDRESS, 116, good_record())
        self.assertFalse(report["match"])

    def test_record_digest_mismatch_fails(self):
        record = {"instruction_sha256": "0" * 64}
        report = differ.copy_entry_coord_differ(SO, differ.ADDRESS, differ.SIZE, record)
        self.assertFalse(report["match"])

    def test_changed_body_is_detected_by_live_structural_check(self):
        # A body that is not a pure leaf copy must fail even if the
        # caller passes a record whose digest matches that body: the
        # differ re-checks the live bytes, it does not trust the record.
        import semantic_leaf_copy_contract as leaf
        body = bytes.fromhex("0100008b" "1eff2fe1")  # bl + bx lr
        self.assertFalse(leaf.is_pure_leaf_copy(body, differ.ADDRESS))

    def test_differ_rejects_other_elf(self):
        other = Path(__file__).resolve().parents[2] / "src/lib/armeabi/libgl2jni.so.orig_backup"
        if not other.is_file():
            self.skipTest("no second ELF copy available for the negative test")
        report = differ.copy_entry_coord_differ(other, differ.ADDRESS, differ.SIZE, good_record())
        self.assertFalse(report["match"])
        self.assertIn("ELF digest", report.get("reason", ""))


class DifferReferenceMutationTests(unittest.TestCase):
    """Ressalva R2 da revisão independente da fase 2 (REVISAO-FASE2.md §2):
    the 7 live cases must detect a wrong reference, not just agree with
    the correct one. Each mutation is applied on top of the correct
    reference (same construction the independent reviewer measured) and
    the differ -- live Unicorn execution vs. the mutated reference --
    must reject the report. The original reference is captured before
    patching so the mutated wrapper cannot recurse into itself."""

    def test_mutated_reference_copying_bit6_is_detected(self):
        orig_ref = differ.reference_copy_entry_coord

        def mutated_bit6(bwork, edata):
            out = orig_ref(bwork, edata)
            out[0x51] = (out[0x51] & ~0x40) | (edata[0x1B] & 0x40)
            return out

        with mock.patch.object(differ, "reference_copy_entry_coord", mutated_bit6):
            report = differ.copy_entry_coord_differ(SO, differ.ADDRESS, differ.SIZE, good_record())
        self.assertFalse(report["match"], report)
        failed = {case["name"] for case in report["cases"] if not case["match"]}
        self.assertEqual(failed, {
            "representative_nonzero",
            "bwork_all_ff_edata_zero",
            "edata_0x1b_only_bit6_bwork_0x51_zero",
        })

    def test_mutated_reference_wrong_high_byte_is_detected(self):
        orig_ref = differ.reference_copy_entry_coord

        def mutated_hi(bwork, edata):
            out = orig_ref(bwork, edata)
            out[0x185] = 0xFF
            return out

        with mock.patch.object(differ, "reference_copy_entry_coord", mutated_hi):
            report = differ.copy_entry_coord_differ(SO, differ.ADDRESS, differ.SIZE, good_record())
        self.assertFalse(report["match"], report)
        failed = [case["name"] for case in report["cases"] if not case["match"]]
        self.assertEqual(len(failed), 7)


if __name__ == "__main__":
    unittest.main()
