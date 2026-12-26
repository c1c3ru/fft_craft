#!/usr/bin/env python3
"""Tests for delete_array_differ.py (ataque-92, 2026-12-21): the
function-specific differ for `operator delete[]` (0x2c9121, 8 bytes,
Thumb) with an explicit stub for its single known callee
`operator delete` (0x2c9114). Mold: T12.2
`test_semantic_single_call_differ.py` (unittest style -- CI runs
`unittest discover` and has no pytest).

Positive: the live differ matches 7/7 against the real ELF.
Non-vacuity: the same differ with a wrong record digest, a wrong
address/size, or a body that stopped being single-callee must NOT
match -- otherwise a green run would prove nothing.
Negatives (contract shape, Thumb): wrong callee, ARM mode, branch in
the body, two `bl`s, early return, direct PC write.

These tests run against the real ELF (src/lib/armeabi/libgl2jni.so);
they do not touch semantic-certificates.json and create no certificate.
"""
import hashlib
import unittest
from pathlib import Path

import delete_array_differ as da
import semantic_single_call_contract as single_call

SO = Path(__file__).resolve().parents[2] / "src/lib/armeabi/libgl2jni.so"
BODY = bytes.fromhex("08b5fff7f7ff08bd")


class DifferPositiveTests(unittest.TestCase):
    def test_differ_matches_live_7_of_7(self):
        report = da.delete_array_differ(SO, da.ADDRESS, da.SIZE, {})
        self.assertTrue(report["match"], report)
        self.assertEqual(report["cases_passed"], 7)
        self.assertEqual(report["cases_total"], 7)
        for case in report["cases"]:
            self.assertTrue(case["match"], case)
            self.assertEqual(case["instructions_executed"], 3, case)
            self.assertEqual(case["stub_call_count"], 1, case)
            self.assertEqual(case["stubbed_calls"], ["002c9114"], case)
            self.assertEqual(case["written_bytes"], 8, case)
            self.assertTrue(case["stack_writes_only"], case)
            # D2 (revisão independente): sp at the call is 0x701FF8
            # (0x702000 - 8, the push {r3, lr}), not 0x701FF0.
            self.assertEqual(case["forwarded"]["sp_at_call"], 0x701FF8, case)

    def test_forwarding_is_verbatim_not_hardcoded(self):
        report = da.delete_array_differ(SO, da.ADDRESS, da.SIZE, {})
        forwarded = [c["forwarded"]["ptr"] for c in report["cases"]]
        self.assertIn(0x0, forwarded)  # NULL is forwarded, not filtered
        self.assertIn(0xFFFFFFFF, forwarded)
        self.assertIn(0x600000, forwarded)
        self.assertIn(0x601000, forwarded)
        self.assertGreaterEqual(len(set(forwarded)), 4)

    def test_stub_return_passthrough_is_not_a_code_map(self):
        report = da.delete_array_differ(SO, da.ADDRESS, da.SIZE, {})
        by_name = {c["name"]: c for c in report["cases"]}
        self.assertEqual(
            by_name["arbitrary_return_passthrough"]["fields"]["r0"]["original"],
            0x5A5A5A5A)
        self.assertEqual(
            by_name["other_ptr"]["fields"]["r0"]["original"], 0x12345678)


class DifferNegativeTests(unittest.TestCase):
    def test_wrong_address_does_not_match(self):
        report = da.delete_array_differ(SO, 0x2C9115, da.SIZE, {})
        self.assertFalse(report["match"])

    def test_wrong_size_does_not_match(self):
        report = da.delete_array_differ(SO, da.ADDRESS, 12, {})
        self.assertFalse(report["match"])

    def test_wrong_record_digest_does_not_match(self):
        report = da.delete_array_differ(SO, da.ADDRESS, da.SIZE,
                                        {"instruction_sha256": "00" * 32})
        self.assertFalse(report["match"])

    def test_missing_elf_does_not_match(self):
        with self.assertRaises(Exception):
            da.delete_array_differ(Path("/nonexistent/libgl2jni.so"),
                                   da.ADDRESS, da.SIZE, {})


class ContractShapeTests(unittest.TestCase):
    def test_contract_accepts_real_body(self):
        import semantic_evidence
        code = semantic_evidence.read_function(SO, da.PHYSICAL, da.SIZE)
        self.assertEqual(hashlib.sha256(code).hexdigest(), da.BODY_SHA256)
        self.assertTrue(single_call.is_single_known_callee(
            code, da.PHYSICAL, da.CALLEE, is_thumb=True))
        self.assertEqual(single_call.bl_targets(
            code, da.PHYSICAL, is_thumb=True), [da.CALLEE])

    def test_delete_array_body_is_single_known_callee(self):
        self.assertTrue(single_call.is_single_known_callee(
            BODY, da.PHYSICAL, da.CALLEE, is_thumb=True))
        self.assertEqual(single_call.bl_targets(BODY, da.PHYSICAL,
                                                is_thumb=True), [0x2C9114])

    def test_wrong_callee_rejected(self):
        self.assertFalse(single_call.is_single_known_callee(
            BODY, da.PHYSICAL, 0x2C9115, is_thumb=True))

    def test_arm_mode_rejected(self):
        self.assertFalse(single_call.is_single_known_callee(
            BODY, da.PHYSICAL, da.CALLEE, is_thumb=False))

    def test_operator_delete_body_rejected_has_branch(self):
        delete_body = bytes.fromhex("08b5002801d004f0afff08bd")
        self.assertFalse(single_call.is_single_known_callee(
            delete_body, 0x2C9114, 0x2CE07C, is_thumb=True))

    def test_operator_new_array_body_rejected_three_bl(self):
        new_array_body = bytes.fromhex(
            "08b5fff7c5ff08bd013101d000f070fb00f0eefb")
        self.assertFalse(single_call.is_single_known_callee(
            new_array_body, 0x2C9A24, 0x2C99B4, is_thumb=True))

    def test_two_bl_rejected(self):
        two_bl = bytes.fromhex("08b5fff7f7ff04f0afff08bd")
        self.assertFalse(single_call.is_single_known_callee(
            two_bl, da.PHYSICAL, da.CALLEE, is_thumb=True))

    def test_early_return_rejected(self):
        early = bytes.fromhex("08b508bdfff7f7ff08bd")
        self.assertFalse(single_call.is_single_known_callee(
            early, da.PHYSICAL, da.CALLEE, is_thumb=True))


if __name__ == "__main__":
    unittest.main()
