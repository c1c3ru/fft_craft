"""T12.2 (RE_COMPLETUDE_TASKS.md): verify_single_call, the third supported
proof class in semantic_certificate_gate.py, alongside the pre-existing
BX LR and pure leaf-copy classes. Mirrors
test_semantic_leaf_copy_gate.py's style (synthetic digest, injected
reader/differ -- no real binary or network needed).

Required by T12.2's acceptance criterion (AC6): the gate must reject a
BX LR proof misapplied here, an incomplete certificate, a function
calling the wrong callee, a function with two calls, and evidence bound
to another ELF -- each has its own test below. The callee itself
(compress2) is never covered: only its documented contract via the
explicit stub.
"""
import hashlib
import unittest

import semantic_certificate_gate as gate
import semantic_review_protocol as protocol

DIGEST = "b" * 64
ADDRESS = "00073ad4"
CALLEE = "00073a2c"
SIZE = 8

# bl 0x73a2c from 0x73ad4; bx lr -- a clean single-known-callee body.
# bl encoding: 0xEB000000 | ((0x73A2C - (0x73AD4 + 8)) >> 2 & 0xFFFFFF)
# = 0xEBFFFFD4.
SINGLE_CALL_BODY = bytes.fromhex("d4ffffeb" "1eff2fe1")
# bl 0x73af0 (wrong callee) from 0x73ad4; bx lr. Immediate:
# (0x73AF0 - (0x73AD4 + 8)) >> 2 = 5.
WRONG_CALLEE_BODY = bytes.fromhex("050000eb" "1eff2fe1")
TWO_CALL_BODY = bytes.fromhex("d4ffffeb" "d4ffffeb" "1eff2fe1")

# Thumb instance (ataque-92): operator delete[] (0x2c9121, 8 bytes).
# The real body: push {r3, lr}; bl 0x2c9114; pop {r3, pc}.
THUMB_ADDRESS = "002c9121"
THUMB_CALLEE = "002c9114"
THUMB_BODY = bytes.fromhex("08b5fff7f7ff08bd")
THUMB_BODY_SHA256 = (
    "a8b894cfbbccbaca9e9a55cdb95dcd14c3645b17565cffc23ef96c1b14239d6e")
THUMB_ELF_SHA256 = (
    "bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc")


def approved(**overrides):
    record = {
        "status": "certified",
        "proof_class": gate.SINGLE_CALL_SCOPE,
        "scope": gate.SINGLE_CALL_SCOPE,
        "binary_sha256": DIGEST,
        "size": SIZE,
        "instruction_sha256": hashlib.sha256(SINGLE_CALL_BODY).hexdigest(),
        "callee": CALLEE,
        "preconditions": ["dest, destLen and source point to mapped memory"],
        "postconditions": ["r0 is the callee return value, propagated verbatim"],
        "memory_effects": ["exactly 2 writes, both inside the stack page"],
        "control_flow": list(gate.SINGLE_CALL_CONTROL_FLOW),
        "test_evidence": ["Unicorn differential vs. independent zlib-API reference"],
        "reviewer": {
            "type": "human", "name": "Independent Reviewer",
            "github_login": "independent-reviewer",
            "decision": "approved",
            "approval_pr": "https://github.com/c1c3ru/fft_craft/pull/900",
            "approved_at": "2026-10-31", "notes": "Signed human-scoped review",
            "review_protocol": protocol.PROTOCOL,
        },
    }
    record.update(overrides)
    return record


def make_reader(body=SINGLE_CALL_BODY):
    def read(binary, address, size):
        return body
    return read


def make_differ(match=True):
    def differ(binary, address, size, record):
        return {"match": match}
    return differ


class SingleCallGateTests(unittest.TestCase):
    def test_well_formed_certificate_passes(self):
        self.assertTrue(gate.verify_single_call(
            approved(), {"address": ADDRESS, "size": SIZE}, None, DIGEST,
            reader=make_reader(), differ=make_differ(True)))

    def test_rejects_bxlr_proof_class_misapplied_here(self):
        record = approved(proof_class=gate.SCOPE, scope=gate.SCOPE)
        with self.assertRaises(ValueError):
            gate.verify_single_call(
                record, {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                reader=make_reader(), differ=make_differ(True))

    def test_rejects_leaf_copy_proof_class_misapplied_here(self):
        record = approved(proof_class=gate.LEAF_COPY_SCOPE,
                          scope=gate.LEAF_COPY_SCOPE)
        with self.assertRaises(ValueError):
            gate.verify_single_call(
                record, {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                reader=make_reader(), differ=make_differ(True))

    def test_rejects_incomplete_certificate(self):
        for missing in ("preconditions", "postconditions", "memory_effects",
                        "control_flow", "test_evidence", "callee"):
            with self.subTest(missing=missing):
                record = approved()
                del record[missing]
                with self.assertRaises(ValueError):
                    gate.verify_single_call(
                        record, {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                        reader=make_reader(), differ=make_differ(True))

    def test_rejects_function_calling_wrong_callee(self):
        # The record CLAIMS the declared callee, but the actual ELF bytes
        # (as the live reader returns them) call another address -- the
        # gate must catch this from the real bytes, not trust the claim.
        record = approved(instruction_sha256=hashlib.sha256(WRONG_CALLEE_BODY).hexdigest())
        with self.assertRaises(ValueError):
            gate.verify_single_call(
                record, {"address": ADDRESS, "size": len(WRONG_CALLEE_BODY)}, None, DIGEST,
                reader=make_reader(WRONG_CALLEE_BODY), differ=make_differ(True))

    def test_rejects_function_with_two_calls(self):
        record = approved(instruction_sha256=hashlib.sha256(TWO_CALL_BODY).hexdigest())
        with self.assertRaises(ValueError):
            gate.verify_single_call(
                record, {"address": ADDRESS, "size": len(TWO_CALL_BODY)}, None, DIGEST,
                reader=make_reader(TWO_CALL_BODY), differ=make_differ(True))

    def test_rejects_undeclared_or_malformed_callee(self):
        for callee in (None, "73a2c", "00073A2C", "00073a2d"):
            with self.subTest(callee=callee):
                record = approved(callee=callee)
                with self.assertRaises(ValueError):
                    gate.verify_single_call(
                        record, {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                        reader=make_reader(), differ=make_differ(True))

    def test_rejects_evidence_bound_to_a_different_elf(self):
        record = approved(binary_sha256="c" * 64)  # does not match `digest` below
        with self.assertRaises(ValueError):
            gate.verify_single_call(
                record, {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                reader=make_reader(), differ=make_differ(True))

    def test_rejects_failed_live_differential(self):
        with self.assertRaises(ValueError):
            gate.verify_single_call(
                approved(), {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                reader=make_reader(), differ=make_differ(False))

    def test_rejects_missing_or_bot_reviewer(self):
        for reviewer in (None, {"type": "bot", "github_login": "ci[bot]",
                                "decision": "approved",
                                "approval_pr": "https://github.com/c1c3ru/fft_craft/pull/1",
                                "name": "x", "approved_at": "2026-10-31",
                                "notes": "x", "review_protocol": protocol.PROTOCOL}):
            with self.subTest(reviewer=reviewer):
                record = approved(reviewer=reviewer)
                with self.assertRaises(ValueError):
                    gate.verify_single_call(
                        record, {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                        reader=make_reader(), differ=make_differ(True))

    def test_default_differ_is_not_silently_permissive(self):
        # No `differ` injected -- the gate must not fall back to a
        # default that quietly accepts an arbitrary function.
        with self.assertRaises(NotImplementedError):
            gate.verify_single_call(
                approved(), {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                reader=make_reader())

    def test_unregistered_address_has_no_differ(self):
        with self.assertRaisesRegex(ValueError, "no registered single-call differ"):
            gate._single_call_differ_for("00073ad8")

    def test_single_call_differ_dispatch_for_delete_array(self):
        import delete_array_differ as delete_array_mod
        self.assertIs(gate._single_call_differ_for("002c9121"),
                      delete_array_mod.delete_array_differ)

    def test_thumb_single_callee_passes_structural_check(self):
        # The marked (odd) address must not break the gate: the
        # structural check runs on the physical entry, so the `bl`
        # target resolves to the declared callee 0x2c9114 (from the
        # marked address it would compute 0x2c9115 and fail).
        record = approved(
            size=8, callee=THUMB_CALLEE,
            instruction_sha256=THUMB_BODY_SHA256,
            binary_sha256=THUMB_ELF_SHA256)
        self.assertTrue(gate.verify_single_call(
            record, {"address": THUMB_ADDRESS, "size": 8},
            None, THUMB_ELF_SHA256,
            reader=make_reader(THUMB_BODY), differ=make_differ(True)))

    def test_thumb_single_callee_passes_live_reader(self):
        # Same proof, but with the real ELF reader: read_function
        # rejects odd starts, so the gate must read the physical
        # entry. The live differ is still injected (this test covers
        # the gate's read + structural path, not the Unicorn run).
        from pathlib import Path
        so = Path(__file__).resolve().parents[2] / "src/lib/armeabi/libgl2jni.so"
        if not so.is_file():
            self.skipTest("real ELF not available")
        record = approved(
            size=8, callee=THUMB_CALLEE,
            instruction_sha256=THUMB_BODY_SHA256,
            binary_sha256=THUMB_ELF_SHA256)
        self.assertTrue(gate.verify_single_call(
            record, {"address": THUMB_ADDRESS, "size": 8},
            so, THUMB_ELF_SHA256, differ=make_differ(True)))


if __name__ == "__main__":
    unittest.main()
