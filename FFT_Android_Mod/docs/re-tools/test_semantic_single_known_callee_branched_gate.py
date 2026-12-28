"""Branched-class spec (2026-12-25): verify_single_known_callee_branched,
the fourth supported proof class in semantic_certificate_gate.py,
alongside the pre-existing BX LR, pure leaf-copy and single-call
classes. Mirrors test_semantic_single_call_gate.py's style (synthetic
digest, injected reader/differ -- no real binary or network needed).

The positive case uses a minimal synthetic Thumb body that the
branched contract must accept: push {r4, lr}; bl callee; cmp r0, #0;
beq return; movs r0, #1; pop {r4, pc} -- two paths, one branch, no
pool. The real instance (`__cxa_begin_cleanup`, 0x2ca195) is covered
by the review tests against the live ELF; here it appears only as a
record whose derived fields must NOT match a different live body.

Required by the spec's acceptance criterion (AC6): the gate must
reject a fingerprint bound to another body, re-derived branch sites /
paths that differ from the record, a failed live differential, an
unregistered address, and an incomplete reviewer -- each has its own
test below. `verify_one` / `verify_leaf_copy` / `verify_single_call`
must not change behaviour: each has a non-regression test.
"""
import hashlib
import unittest

import semantic_certificate_gate as gate
import semantic_review_protocol as protocol

DIGEST = "b" * 64
ADDRESS = "00001001"
PHYSICAL = 0x1000
CALLEE = "00001020"
SIZE = 14

# Minimal synthetic Thumb branched body (physical base 0x1000):
#   0x1000  push {r4, lr}
#   0x1002  bl   0x1020          (the declared callee)
#   0x1006  cmp  r0, #0
#   0x1008  beq  0x100c          (taken -> return, skipping movs)
#   0x100a  movs r0, #1
#   0x100c  pop  {r4, pc}        (the single return)
# Paths: [push, bl, cmp, beq, pop] and [push, bl, cmp, beq, movs, pop].
SYNTH_BODY = bytes.fromhex("10b5" "00f00df8" "0020" "00d0" "0120" "10bd")
SYNTH_BRANCH_SITES = [{"site": 0x1008, "target": 0x100c, "condition": "beq"}]
SYNTH_PATHS = [
    [0x1000, 0x1002, 0x1006, 0x1008, 0x100c],
    [0x1000, 0x1002, 0x1006, 0x1008, 0x100a, 0x100c],
]
# bl 0x1024 from 0x1002 (wrong callee); immediate (0x1024 - 0x1006) >> 1 = 0xF.
WRONG_CALLEE_BODY = bytes.fromhex("10b5" "00f00ff8" "0020" "00d0" "0120" "10bd")
# Second bl (to the same callee) where the cmp was: two calls.
TWO_CALL_BODY = bytes.fromhex("10b5" "00f00df8" "00f00bf8" "00d0" "0120" "10bd")
# beq target 0x102c: outside the 14-byte body.
BRANCH_OUTSIDE_BODY = bytes.fromhex("10b5" "00f00df8" "0020" "10d0" "0120" "10bd")

# Real instance, spec §1 values (record shape only -- the live body
# here is the synthetic one, so this record must be refused).
REAL_ADDRESS = "002ca195"
REAL_CALLEE = "002c8da0"
REAL_BRANCH_SITES = [
    {"site": 0x2ca1a4, "target": 0x2ca1ac, "condition": "beq"},
    {"site": 0x2ca1b2, "target": 0x2ca1a6, "condition": "bne"},
    {"site": 0x2ca1bc, "target": 0x2ca1a8, "condition": "bne"},
    {"site": 0x2ca1c4, "target": 0x2ca1a8, "condition": "b"},
]
REAL_PATHS = [
    [0x2ca194, 0x2ca196, 0x2ca198, 0x2ca19a, 0x2ca19e, 0x2ca1a0,
     0x2ca1a2, 0x2ca1a4, 0x2ca1a6, 0x2ca1a8, 0x2ca1aa],
    [0x2ca194, 0x2ca196, 0x2ca198, 0x2ca19a, 0x2ca19e, 0x2ca1a0,
     0x2ca1a2, 0x2ca1a4, 0x2ca1ac, 0x2ca1ae, 0x2ca1b0, 0x2ca1b2,
     0x2ca1a6, 0x2ca1a8, 0x2ca1aa],
    [0x2ca194, 0x2ca196, 0x2ca198, 0x2ca19a, 0x2ca19e, 0x2ca1a0,
     0x2ca1a2, 0x2ca1a4, 0x2ca1ac, 0x2ca1ae, 0x2ca1b0, 0x2ca1b2,
     0x2ca1b4, 0x2ca1b6, 0x2ca1b8, 0x2ca1ba, 0x2ca1bc, 0x2ca1a8,
     0x2ca1aa],
    [0x2ca194, 0x2ca196, 0x2ca198, 0x2ca19a, 0x2ca19e, 0x2ca1a0,
     0x2ca1a2, 0x2ca1a4, 0x2ca1ac, 0x2ca1ae, 0x2ca1b0, 0x2ca1b2,
     0x2ca1b4, 0x2ca1b6, 0x2ca1b8, 0x2ca1ba, 0x2ca1bc, 0x2ca1be,
     0x2ca1c0, 0x2ca1c2, 0x2ca1c4, 0x2ca1a8, 0x2ca1aa],
]
REAL_POOL_LITERALS = {"002ca1c8": 0x432b2b00, "002ca1cc": 0x474e5543}


def approved(**overrides):
    record = {
        "status": "certified",
        "proof_class": gate.BRANCHED_SCOPE,
        "scope": gate.BRANCHED_SCOPE,
        "binary_sha256": DIGEST,
        "size": SIZE,
        "instruction_sha256": hashlib.sha256(SYNTH_BODY).hexdigest(),
        "callee": CALLEE,
        "preconditions": ["Thumb state at entry; valid mapped LR destination"],
        "postconditions": ["r0 == 1 on every path"],
        "memory_effects": ["push 8 B on the stack"],
        "control_flow": list(gate.BRANCHED_CONTROL_FLOW),
        "test_evidence": ["Unicorn differential vs. independent C reference model"],
        "branch_sites": [dict(site) for site in SYNTH_BRANCH_SITES],
        "paths": [list(path) for path in SYNTH_PATHS],
        "pool_literals": {},
        "return_site": 0x100c,
        "path_count": 2,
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


def make_reader(body=SYNTH_BODY):
    def read(binary, address, size):
        return body
    return read


def make_differ(match=True):
    def differ(binary, address, size, record):
        return {"match": match}
    return differ


class BranchedGateTests(unittest.TestCase):
    def test_well_formed_certificate_passes(self):
        self.assertTrue(gate.verify_single_known_callee_branched(
            approved(), {"address": ADDRESS, "size": SIZE}, None, DIGEST,
            reader=make_reader(), differ=make_differ(True)))

    def test_hex_spelled_derived_fields_pass(self):
        # A record written in JSON spells addresses as 8-hex strings;
        # the live analysis spells them as ints. Both spellings must
        # compare equal -- this is the gate's normalisation contract.
        record = approved(
            branch_sites=[{"site": "00001008", "target": "0000100c",
                           "condition": "beq"}],
            paths=[["00001000", "00001002", "00001006", "00001008", "0000100c"],
                   ["00001000", "00001002", "00001006", "00001008", "0000100a",
                    "0000100c"]],
            return_site="0000100c")
        self.assertTrue(gate.verify_single_known_callee_branched(
            record, {"address": ADDRESS, "size": SIZE}, None, DIGEST,
            reader=make_reader(), differ=make_differ(True)))

    def test_rejects_other_proof_classes_misapplied_here(self):
        for proof_class, scope in (
                (gate.SCOPE, gate.SCOPE),
                (gate.LEAF_COPY_SCOPE, gate.LEAF_COPY_SCOPE),
                (gate.SINGLE_CALL_SCOPE, gate.SINGLE_CALL_SCOPE)):
            with self.subTest(proof_class=proof_class):
                record = approved(proof_class=proof_class, scope=scope)
                with self.assertRaises(ValueError):
                    gate.verify_single_known_callee_branched(
                        record, {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                        reader=make_reader(), differ=make_differ(True))

    def test_rejects_incomplete_certificate(self):
        for missing in ("preconditions", "postconditions", "memory_effects",
                        "control_flow", "test_evidence", "callee",
                        "branch_sites", "paths", "pool_literals",
                        "return_site", "path_count"):
            with self.subTest(missing=missing):
                record = approved()
                del record[missing]
                with self.assertRaises(ValueError):
                    gate.verify_single_known_callee_branched(
                        record, {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                        reader=make_reader(), differ=make_differ(True))

    def test_rejects_wrong_control_flow(self):
        record = approved(control_flow=["some other claim"])
        with self.assertRaises(ValueError):
            gate.verify_single_known_callee_branched(
                record, {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                reader=make_reader(), differ=make_differ(True))

    def test_rejects_function_calling_wrong_callee(self):
        # The record CLAIMS the declared callee, but the actual ELF bytes
        # (as the live reader returns them) call another address -- the
        # gate must catch this from the real bytes, not trust the claim.
        record = approved(instruction_sha256=hashlib.sha256(WRONG_CALLEE_BODY).hexdigest())
        with self.assertRaises(ValueError):
            gate.verify_single_known_callee_branched(
                record, {"address": ADDRESS, "size": len(WRONG_CALLEE_BODY)}, None, DIGEST,
                reader=make_reader(WRONG_CALLEE_BODY), differ=make_differ(True))

    def test_rejects_function_with_two_calls(self):
        record = approved(instruction_sha256=hashlib.sha256(TWO_CALL_BODY).hexdigest())
        with self.assertRaises(ValueError):
            gate.verify_single_known_callee_branched(
                record, {"address": ADDRESS, "size": len(TWO_CALL_BODY)}, None, DIGEST,
                reader=make_reader(TWO_CALL_BODY), differ=make_differ(True))

    def test_rejects_branch_target_outside_body(self):
        record = approved(instruction_sha256=hashlib.sha256(BRANCH_OUTSIDE_BODY).hexdigest())
        with self.assertRaises(ValueError):
            gate.verify_single_known_callee_branched(
                record, {"address": ADDRESS, "size": len(BRANCH_OUTSIDE_BODY)}, None, DIGEST,
                reader=make_reader(BRANCH_OUTSIDE_BODY), differ=make_differ(True))

    def test_rejects_undeclared_or_malformed_callee(self):
        for callee in (None, "1020", "0000102G", "00001021"):
            with self.subTest(callee=callee):
                record = approved(callee=callee)
                with self.assertRaises(ValueError):
                    gate.verify_single_known_callee_branched(
                        record, {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                        reader=make_reader(), differ=make_differ(True))

    def test_rejects_evidence_bound_to_a_different_elf(self):
        record = approved(binary_sha256="c" * 64)  # does not match `digest` below
        with self.assertRaises(ValueError):
            gate.verify_single_known_callee_branched(
                record, {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                reader=make_reader(), differ=make_differ(True))

    def test_rejects_wrong_body_digest(self):
        record = approved(instruction_sha256="0" * 64)
        with self.assertRaises(ValueError):
            gate.verify_single_known_callee_branched(
                record, {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                reader=make_reader(), differ=make_differ(True))

    def test_rejects_rederived_branch_sites_differing(self):
        # Same body, same digest -- but the record claims a branch site
        # the live CFG does not have. The digest binds the bytes; the
        # re-derivation binds the claimed CFG interpretation of them.
        record = approved(branch_sites=[
            {"site": 0x1008, "target": 0x100a, "condition": "beq"}])
        with self.assertRaises(ValueError):
            gate.verify_single_known_callee_branched(
                record, {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                reader=make_reader(), differ=make_differ(True))

    def test_rejects_rederived_paths_differing(self):
        record = approved(paths=[
            [0x1000, 0x1002, 0x1006, 0x1008, 0x100c],
            [0x1000, 0x1002, 0x1006, 0x1008, 0x100a, 0x100c],
            [0x1000, 0x1002, 0x1006, 0x1008, 0x100a, 0x100a, 0x100c],
        ], path_count=3)
        with self.assertRaises(ValueError):
            gate.verify_single_known_callee_branched(
                record, {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                reader=make_reader(), differ=make_differ(True))

    def test_rejects_rederived_pool_literals_differing(self):
        record = approved(pool_literals={"00001004": 0x11223344})
        with self.assertRaises(ValueError):
            gate.verify_single_known_callee_branched(
                record, {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                reader=make_reader(), differ=make_differ(True))

    def test_rejects_real_instance_record_against_synthetic_body(self):
        # A proof written for `__cxa_begin_cleanup` (correct shape, real
        # derived fields) must not validate a different live body, even
        # when the structural predicate itself passes on that body.
        record = approved(
            callee=CALLEE,
            branch_sites=[dict(site) for site in REAL_BRANCH_SITES],
            paths=[list(path) for path in REAL_PATHS],
            pool_literals=dict(REAL_POOL_LITERALS),
            return_site=0x2ca1aa,
            path_count=4)
        with self.assertRaises(ValueError):
            gate.verify_single_known_callee_branched(
                record, {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                reader=make_reader(), differ=make_differ(True))

    def test_rejects_failed_live_differential(self):
        with self.assertRaises(ValueError):
            gate.verify_single_known_callee_branched(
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
                    gate.verify_single_known_callee_branched(
                        record, {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                        reader=make_reader(), differ=make_differ(True))

    def test_default_differ_is_not_silently_permissive(self):
        # No `differ` injected -- the gate must not fall back to a
        # default that quietly accepts an arbitrary function.
        with self.assertRaises(NotImplementedError):
            gate.verify_single_known_callee_branched(
                approved(), {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                reader=make_reader())

    def test_unregistered_address_has_no_differ(self):
        with self.assertRaisesRegex(ValueError, "no registered branched differ"):
            gate._branched_differ_for("00000000")

    def test_branched_differ_dispatch_for_begin_cleanup(self):
        import begin_cleanup_differ as differ_mod
        self.assertIs(gate._branched_differ_for("002ca195"),
                      differ_mod.begin_cleanup_differ)

    def test_branched_scope_constants(self):
        self.assertEqual(gate.BRANCHED_SCOPE, "single_known_callee_branched_v1")
        self.assertEqual(
            list(gate.BRANCHED_CONTROL_FLOW),
            ["acyclic CFG, exactly one bl to the declared callee on every "
             "path, branches internal only, single return, literal pool "
             "accounted"])


class BranchedDerivedComparisonTests(unittest.TestCase):
    """`_branched_derived_equal` on its own (fabricated analyses, no
    contract import needed): the comparison logic the gate trusts."""

    def _analysis(self, **overrides):
        analysis = {
            "ok": True,
            "branch_sites": [dict(site) for site in SYNTH_BRANCH_SITES],
            "paths": [list(path) for path in SYNTH_PATHS],
            "pool_literals": {},
            "return_site": 0x100c,
            "path_count": 2,
        }
        analysis.update(overrides)
        return analysis

    def test_equal_when_spellings_differ(self):
        record = approved(
            branch_sites=[{"site": "00001008", "target": "0000100c",
                           "condition": "beq"}],
            paths=[["00001000", "00001002", "00001006", "00001008", "0000100c"],
                   ["00001000", "00001002", "00001006", "00001008", "0000100a",
                    "0000100c"]],
            return_site="0000100c")
        self.assertTrue(gate._branched_derived_equal(record, self._analysis()))

    def test_equal_when_path_order_differs(self):
        record = approved(paths=list(reversed(SYNTH_PATHS)))
        self.assertTrue(gate._branched_derived_equal(record, self._analysis()))

    def test_not_equal_when_analysis_not_ok(self):
        self.assertFalse(gate._branched_derived_equal(
            approved(), self._analysis(ok=False, reason="cycle")))

    def test_not_equal_when_path_count_disagrees(self):
        self.assertFalse(gate._branched_derived_equal(
            approved(), self._analysis(path_count=3)))

    def test_not_equal_when_pool_differs(self):
        self.assertFalse(gate._branched_derived_equal(
            approved(), self._analysis(pool_literals={"00001004": 0x11223344})))


class NoRegressionTests(unittest.TestCase):
    """`verify_one` / `verify_leaf_copy` / `verify_single_call` must
    behave exactly as before the branched addition."""

    def test_verify_one_still_passes_bxlr(self):
        import semantic_bxlr_contract_pilot as bxlr
        body = bytes.fromhex("1eff2fe1")
        record = {
            "status": "certified",
            "proof_class": gate.SCOPE,
            "scope": "normal_a32_valid_abi_return",
            "binary_sha256": DIGEST,
            "size": 4,
            "instruction_encoding": "1eff2fe1",
            "instruction_sha256": hashlib.sha256(body).hexdigest(),
            "contract": bxlr.isa_contract(body),
            "preconditions": list(gate.PRECONDITIONS),
            "postconditions": list(gate.POSTCONDITIONS),
            "memory_effects": list(gate.MEMORY_EFFECTS),
            "control_flow": list(gate.CONTROL_FLOW),
            "test_evidence": list(gate.REQUIRED_EVIDENCE),
            "reviewer": approved()["reviewer"],
        }
        self.assertTrue(gate.verify_one(
            record, {"address": "00001000", "size": 4}, None, DIGEST,
            reader=lambda binary, address, size: body,
            executor=lambda address, original: 32))

    def test_verify_single_call_still_passes(self):
        # bl 0x73a2c from 0x73ad4; bx lr -- the single-call mold body.
        body = bytes.fromhex("d4ffffeb" "1eff2fe1")
        record = {
            "status": "certified",
            "proof_class": gate.SINGLE_CALL_SCOPE,
            "scope": gate.SINGLE_CALL_SCOPE,
            "binary_sha256": DIGEST,
            "size": 8,
            "instruction_sha256": hashlib.sha256(body).hexdigest(),
            "callee": "00073a2c",
            "preconditions": ["dest, destLen and source point to mapped memory"],
            "postconditions": ["r0 is the callee return value, propagated verbatim"],
            "memory_effects": ["exactly 2 writes, both inside the stack page"],
            "control_flow": list(gate.SINGLE_CALL_CONTROL_FLOW),
            "test_evidence": ["Unicorn differential vs. independent zlib-API reference"],
            "reviewer": approved()["reviewer"],
        }
        self.assertTrue(gate.verify_single_call(
            record, {"address": "00073ad4", "size": 8}, None, DIGEST,
            reader=lambda binary, address, size: body,
            differ=make_differ(True)))

    def test_verify_leaf_copy_still_rejects_branched_proof_class(self):
        # The new class must not be absorbed into leaf-copy, and
        # leaf-copy's own proof-class gate must be untouched.
        with self.assertRaises(ValueError):
            gate.verify_leaf_copy(
                approved(), {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                reader=make_reader(), differ=make_differ(True))

    def test_verify_single_call_still_rejects_branched_proof_class(self):
        with self.assertRaises(ValueError):
            gate.verify_single_call(
                approved(), {"address": ADDRESS, "size": SIZE}, None, DIGEST,
                reader=make_reader(), differ=make_differ(True))


if __name__ == "__main__":
    unittest.main()
