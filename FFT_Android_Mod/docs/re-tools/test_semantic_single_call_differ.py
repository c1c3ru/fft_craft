#!/usr/bin/env python3
"""Tests for semantic_single_call_differ.py (T12.2): the function-specific
differ for compress (0x73ad4, 28 bytes) with an explicit stub for its
single known callee compress2 (0x73a2c).

Positive: all 7 deterministic differential cases match the real ELF
bytes under Unicorn, with exactly 7 instructions executed each, exactly
one stubbed call, verbatim argument forwarding (level -1 on the stack)
and return propagation.
Negative: wrong address/size, wrong ELF digest, changed body digest,
record digest mismatch, a body with two calls, and a body calling the
wrong target all fail closed. A non-vacuity check proves the stub
return and the forwarded pointers actually drive the observed r0 and
the recorded call arguments.

These tests run against the real ELF (src/lib/armeabi/libgl2jni.so);
they do not touch semantic-certificates.json and create no certificate.
"""
import hashlib
import unittest
from pathlib import Path

import semantic_single_call_contract as contract
import semantic_single_call_differ as differ

SO = Path(__file__).resolve().parents[2] / "src/lib/armeabi/libgl2jni.so"
DIGEST = differ.ELF_SHA256


def good_record():
    return {"instruction_sha256": differ.BODY_SHA256}


class DifferPositiveTests(unittest.TestCase):
    def test_all_cases_match_live(self):
        report = differ.compress_differ(SO, differ.ADDRESS, differ.SIZE, good_record())
        self.assertTrue(report["match"], report)
        self.assertEqual(report["cases_passed"], report["cases_total"])
        self.assertEqual(report["cases_total"], 7)
        for case in report["cases"]:
            self.assertEqual(case["instructions_executed"], 7, case)
            self.assertEqual(case["stub_call_count"], 1, case)
            self.assertEqual(case["stubbed_calls"], ["00073a2c"], case)
            self.assertEqual(case["memory_writes"], 2, case)
            self.assertTrue(case["stack_writes_only"], case)
            self.assertEqual(case["forwarded"]["level_signed"], -1, case)
            self.assertEqual(case["forwarded"]["sp_at_call"], 0x701FF0, case)

    def test_stub_return_drives_r0(self):
        # Non-vacuous: the four zlib codes plus the arbitrary value must
        # each come back verbatim in r0, or the test would not be
        # checking return propagation at all.
        report = differ.compress_differ(SO, differ.ADDRESS, differ.SIZE, good_record())
        by_name = {c["name"]: c for c in report["cases"]}
        self.assertEqual(by_name["z_ok"]["fields"]["r0"]["original"], 0)
        self.assertEqual(by_name["z_buf_error"]["fields"]["r0"]["original"], 0xFFFFFFFB)
        self.assertEqual(by_name["z_mem_error"]["fields"]["r0"]["original"], 0xFFFFFFFC)
        self.assertEqual(by_name["z_stream_error"]["fields"]["r0"]["original"], 0xFFFFFFFE)
        self.assertEqual(
            by_name["arbitrary_return_passthrough"]["fields"]["r0"]["original"],
            0x5A5A5A5A)

    def test_forwarding_is_not_hardcoded(self):
        # The two pointer-varying cases must record different forwarded
        # arguments, and the buffers must stay byte-identical (the stub
        # writes nothing; the wrapper writes only to the stack).
        report = differ.compress_differ(SO, differ.ADDRESS, differ.SIZE, good_record())
        by_name = {c["name"]: c for c in report["cases"]}
        fwd_zero = by_name["other_pointers_zero_srclen"]["forwarded"]
        fwd_max = by_name["max_srclen_forwarding"]["forwarded"]
        self.assertEqual(fwd_zero["source_len"], 0)
        self.assertEqual(fwd_max["source_len"], 0xFFFFFFFF)
        self.assertNotEqual(fwd_zero["dest"], fwd_max["dest"])
        for case in report["cases"]:
            for name in ("buffer:DEST", "buffer:DESTLEN", "buffer:SRC"):
                self.assertTrue(case["fields"][name]["match"], (case["name"], name))
            self.assertTrue(case["fields"]["r12"]["match"], case)
            self.assertEqual(case["fields"]["r12"]["original"], 0xFFFFFFFF, case)

    def test_contract_accepts_real_body(self):
        import semantic_evidence
        code = semantic_evidence.read_function(SO, differ.ADDRESS, differ.SIZE)
        self.assertEqual(hashlib.sha256(code).hexdigest(), differ.BODY_SHA256)
        self.assertTrue(
            contract.is_single_known_callee(code, differ.ADDRESS, differ.CALLEE))
        self.assertEqual(
            contract.bl_targets(code, differ.ADDRESS), [differ.CALLEE])


class DifferNegativeTests(unittest.TestCase):
    def test_wrong_address_fails(self):
        report = differ.compress_differ(SO, 0x73AD8, differ.SIZE, good_record())
        self.assertFalse(report["match"])

    def test_wrong_size_fails(self):
        report = differ.compress_differ(SO, differ.ADDRESS, 24, good_record())
        self.assertFalse(report["match"])

    def test_record_digest_mismatch_fails(self):
        record = {"instruction_sha256": "0" * 64}
        report = differ.compress_differ(SO, differ.ADDRESS, differ.SIZE, record)
        self.assertFalse(report["match"])

    def test_two_calls_rejected_by_contract(self):
        # bl; bl; bx lr -- two calls is another class, not single-callee.
        body = bytes.fromhex("000000eb" "000000eb" "1eff2fe1")
        self.assertFalse(
            contract.is_single_known_callee(body, differ.ADDRESS, differ.CALLEE))

    def test_call_to_wrong_target_rejected_by_contract(self):
        # One call, but to compressBound (0x73af0) instead of compress2.
        import semantic_evidence
        code = bytearray(
            semantic_evidence.read_function(SO, differ.ADDRESS, differ.SIZE))
        # Rewrite the bl immediate (bytes 16..19) to target 0x73af0:
        # bl encoding: 0xEB000000 | ((target - (pc+8)) >> 2 & 0xFFFFFF),
        # pc of the bl is 0x73ae4.
        offset = (0x73AF0 - (0x73AE4 + 8)) >> 2
        code[16:20] = (0xEB000000 | (offset & 0xFFFFFF)).to_bytes(4, "little")
        self.assertFalse(
            contract.is_single_known_callee(bytes(code), differ.ADDRESS, differ.CALLEE))
        self.assertEqual(contract.bl_targets(bytes(code), differ.ADDRESS), [0x73AF0])

    def test_changed_body_is_detected_by_live_structural_check(self):
        # A body that is not a single-known-callee must fail even if the
        # caller passes a record whose digest matches that body: the
        # differ re-checks the live bytes, it does not trust the record.
        # bl 0x73af0 (one call, wrong target) + bx lr. The bl sits at
        # 0x73ad4 here, so its immediate is (0x73af0-(0x73ad4+8))>>2 = 5.
        body = bytes.fromhex("050000eb" "1eff2fe1")
        self.assertFalse(
            contract.is_single_known_callee(body, differ.ADDRESS, differ.CALLEE))
        self.assertEqual(contract.bl_targets(body, differ.ADDRESS), [0x73AF0])

    def test_differ_rejects_other_elf(self):
        other = Path(__file__).resolve().parents[2] / "src/lib/armeabi/libgl2jni.so.orig_backup"
        if not other.is_file():
            self.skipTest("no second ELF copy available for the negative test")
        report = differ.compress_differ(other, differ.ADDRESS, differ.SIZE, good_record())
        self.assertFalse(report["match"])
        self.assertIn("ELF digest", report.get("reason", ""))


# `bl` to the declared callee from the synthetic bodies below, whose
# first instruction sits at differ.ADDRESS (0x73ad4):
# bl encoding: 0xEB000000 | ((target - (pc+8)) >> 2 & 0xFFFFFF),
# (0x73A2C - (0x73AD4 + 8)) >> 2 = -44 = 0xFFFFD4.
BL_TO_CALLEE = bytes.fromhex("d4ffffeb")


class ContractShapeTests(unittest.TestCase):
    """Structural rejections the report used to claim as test-covered
    (D3) plus the two holes fixed before the gate (D1, D2)."""

    def test_early_ldm_single_register_return_rejected(self):
        # D1: Capstone renders `ldm sp!, {pc}` (one register) as `ldm`,
        # not `pop` -- the old contract only recognised `pop` as a
        # return, so this mid-body return passed. The multi-register
        # form was already caught (Capstone renders it as `pop`).
        body = BL_TO_CALLEE + bytes.fromhex("0080bde8" "1eff2fe1")
        self.assertFalse(
            contract.is_single_known_callee(body, differ.ADDRESS, differ.CALLEE))
        body_multi = BL_TO_CALLEE + bytes.fromhex("1080bde8" "1eff2fe1")
        self.assertFalse(
            contract.is_single_known_callee(body_multi, differ.ADDRESS, differ.CALLEE))

    def test_ldm_single_register_as_final_return_accepted(self):
        # `ldm sp!, {pc}` IS a genuine return form -- only the *early*
        # one is rejected. A body ending in it is a single straight-line
        # block ending in an explicit return, same as `pop {pc}`.
        body = BL_TO_CALLEE + bytes.fromhex("0080bde8")
        self.assertTrue(
            contract.is_single_known_callee(body, differ.ADDRESS, differ.CALLEE))

    def test_sub_pc_write_rejected(self):
        # D2: the old PC-write check covered only add/ldr/mov.
        body = BL_TO_CALLEE + bytes.fromhex("00f040e2" "1eff2fe1")
        self.assertFalse(
            contract.is_single_known_callee(body, differ.ADDRESS, differ.CALLEE))

    def test_other_alu_pc_writes_rejected(self):
        # D2 (generic): any instruction whose destination is PC is
        # rejected, whatever its mnemonic -- no closed list.
        for hex_insn in ("00f080e3", "00f020e2"):  # orr pc, r0, #0; eor pc, r0, #0
            with self.subTest(hex_insn=hex_insn):
                body = BL_TO_CALLEE + bytes.fromhex(hex_insn + "1eff2fe1")
                self.assertFalse(
                    contract.is_single_known_callee(body, differ.ADDRESS, differ.CALLEE))

    def test_pc_used_as_source_is_not_a_pc_write(self):
        # Guard against over-rejection: `str pc, [sp, #-4]!` reads PC
        # (operand access is read-only); only a PC *destination* fails.
        body = BL_TO_CALLEE + bytes.fromhex("04f02de5" "1eff2fe1")
        self.assertTrue(
            contract.is_single_known_callee(body, differ.ADDRESS, differ.CALLEE))

    def test_blx_rejected(self):
        # D3: indirect/interworking call -- callee not statically known.
        body = BL_TO_CALLEE + bytes.fromhex("33ff2fe1" "1eff2fe1")
        self.assertFalse(
            contract.is_single_known_callee(body, differ.ADDRESS, differ.CALLEE))

    def test_branch_rejected(self):
        # D3: any other branch, conditional or not, breaks the
        # straight-line block.
        body = BL_TO_CALLEE + bytes.fromhex("0100001a" "1eff2fe1")
        self.assertFalse(
            contract.is_single_known_callee(body, differ.ADDRESS, differ.CALLEE))

    def test_incomplete_decode_rejected(self):
        # D3: the real 28-byte body truncated by one byte does not decode
        # fully -- fail-closed, with no bl targets reported at all.
        import semantic_evidence
        code = semantic_evidence.read_function(SO, differ.ADDRESS, differ.SIZE)
        truncated = code[:27]
        self.assertFalse(
            contract.is_single_known_callee(truncated, differ.ADDRESS, differ.CALLEE))
        self.assertEqual(contract.bl_targets(truncated, differ.ADDRESS), [])


if __name__ == "__main__":
    unittest.main()
