"""Tests for semantic_single_known_callee_branched_contract.py
(branched-class spec, 2026-12-25).

Positive: the synthetic 14 B Thumb body from the gate tests is
accepted with exactly the derived fields the gate expects, and the
real instance (`__cxa_begin_cleanup`, 0x2ca195, 60 B) read from the
live ELF is accepted with exactly the spec section 1 values (4 paths
of 11/15/19/23 instructions, 4 branch sites, 2 pool words, return
0x2ca1aa). The marked (odd) entry address normalises to the physical
entry.

Negative: one test per violated rule, each a small synthetic Thumb
body -- wrong callee / zero calls / two calls (R2), a path skipping
the call (R3), `blx` and a direct PC write (R4), a branch outside
the window and a branch landing mid-instruction (R5), a cycle (R6),
zero and two returns (R8), an unreferenced pool word and a literal
outside the pool (R9), a trap (R10), more than 16 paths and more
than 128 instructions (R11), and a truncated body (R1). A body with
exactly 16 paths and one with exactly 128 instructions are accepted
(boundary).
"""
import unittest
from pathlib import Path

import semantic_evidence
import semantic_single_known_callee_branched_contract as contract

SO = Path(__file__).resolve().parents[2] / "src/lib/armeabi/libgl2jni.so"

# Real instance (spec section 1).
REAL_ADDRESS = 0x2CA195          # marked (Thumb) address
REAL_PHYSICAL = 0x2CA194         # physical entry
REAL_CALLEE = 0x2C8DA0
REAL_SIZE = 60
REAL_PATHS = [
    [0x2CA194, 0x2CA196, 0x2CA198, 0x2CA19A, 0x2CA19E, 0x2CA1A0,
     0x2CA1A2, 0x2CA1A4, 0x2CA1A6, 0x2CA1A8, 0x2CA1AA],
    [0x2CA194, 0x2CA196, 0x2CA198, 0x2CA19A, 0x2CA19E, 0x2CA1A0,
     0x2CA1A2, 0x2CA1A4, 0x2CA1AC, 0x2CA1AE, 0x2CA1B0, 0x2CA1B2,
     0x2CA1A6, 0x2CA1A8, 0x2CA1AA],
    [0x2CA194, 0x2CA196, 0x2CA198, 0x2CA19A, 0x2CA19E, 0x2CA1A0,
     0x2CA1A2, 0x2CA1A4, 0x2CA1AC, 0x2CA1AE, 0x2CA1B0, 0x2CA1B2,
     0x2CA1B4, 0x2CA1B6, 0x2CA1B8, 0x2CA1BA, 0x2CA1BC, 0x2CA1A8,
     0x2CA1AA],
    [0x2CA194, 0x2CA196, 0x2CA198, 0x2CA19A, 0x2CA19E, 0x2CA1A0,
     0x2CA1A2, 0x2CA1A4, 0x2CA1AC, 0x2CA1AE, 0x2CA1B0, 0x2CA1B2,
     0x2CA1B4, 0x2CA1B6, 0x2CA1B8, 0x2CA1BA, 0x2CA1BC, 0x2CA1BE,
     0x2CA1C0, 0x2CA1C2, 0x2CA1C4, 0x2CA1A8, 0x2CA1AA],
]
REAL_BRANCH_SITES = [
    {"site": 0x2CA1A4, "target": 0x2CA1AC, "condition": "beq"},
    {"site": 0x2CA1B2, "target": 0x2CA1A6, "condition": "bne"},
    {"site": 0x2CA1BC, "target": 0x2CA1A8, "condition": "bne"},
    {"site": 0x2CA1C4, "target": 0x2CA1A8, "condition": "b"},
]
REAL_POOL_LITERALS = {0x2CA1C8: 0x432B2B00, 0x2CA1CC: 0x474E5543}

# Minimal synthetic Thumb body (physical base 0x1000), shared with
# the gate tests: push {r4, lr}; bl 0x1020; movs r0, #0; beq 0x100c;
# movs r0, #1; pop {r4, pc}. Two paths, one branch, no pool.
SYNTH_BODY = bytes.fromhex("10b5" "00f00df8" "0020" "00d0" "0120" "10bd")
SYNTH_CALLEE = 0x1020
SYNTH_ADDRESS = 0x1000
SYNTH_PATHS = [
    [0x1000, 0x1002, 0x1006, 0x1008, 0x100C],
    [0x1000, 0x1002, 0x1006, 0x1008, 0x100A, 0x100C],
]
# bl 0x1024 from 0x1002 (wrong callee).
WRONG_CALLEE_BODY = bytes.fromhex("10b5" "00f00ff8" "0020" "00d0" "0120" "10bd")
# Second bl (to the same callee) where the movs was: two calls.
TWO_CALL_BODY = bytes.fromhex("10b5" "00f00df8" "00f00bf8" "00d0" "0120" "10bd")
# No bl at all: the call slot holds `movs r0, #0` + NOP.
ZERO_CALL_BODY = bytes.fromhex("10b5" "0020" "c046" "0020" "00d0" "0120" "10bd")
# beq target 0x102c: outside the 14-byte body.
BRANCH_OUTSIDE_BODY = bytes.fromhex("10b5" "00f00df8" "0020" "10d0" "0120" "10bd")
# beq target 0x1004: inside the 4-byte `bl` at 0x1002.
BRANCH_MID_BODY = bytes.fromhex("10b5" "00f00df8" "0020" "fcd0" "0120" "10bd")
# `blx r3` where the bl was (kept 4 bytes with a NOP).
BLX_BODY = bytes.fromhex("10b5" "b047" "c046" "0020" "00d0" "0120" "10bd")
# `mov pc, r0` where the second movs was: a direct PC write.
MOV_PC_BODY = bytes.fromhex("10b5" "00f00df8" "0020" "00d0" "8746" "10bd")
# beq 0x1006 from 0x1008: a cycle back to the movs.
CYCLE_BODY = bytes.fromhex("10b5" "00f00df8" "0020" "fdd0" "0120" "10bd")
# beq 0x1008 from 0x1002 skips the bl at 0x1004: a path without the call.
SKIP_BL_BODY = bytes.fromhex("10b5" "01d0" "00f00cf8" "0020" "0120" "10bd")
# `pop {r4, pc}` at 0x100a too: two returns.
TWO_RETURNS_BODY = bytes.fromhex("10b5" "00f00df8" "0020" "00d0" "10bd" "10bd")
# `b 0x1006` from 0x1008: the pop is unreachable, no return at all.
NO_RETURN_BODY = bytes.fromhex("10b5" "00f00df8" "0020" "fde7" "0120" "10bd")
# `svc #0` where the second movs was: a trap.
SVC_BODY = bytes.fromhex("10b5" "00f00df8" "0020" "00d0" "00df" "10bd")
# Pool bodies (base 0x1000): push; bl 0x1020; ldr r3, [pc, #disp];
# pop {r4, pc}; NOP padding; pool words. The ldr at 0x1006 reads the
# literal at Align(0x100a, 4) + disp = 0x1008 + disp.
POOL_OK_BODY = bytes.fromhex("10b5" "00f00df8" "014b" "10bd" "c046" "78563412")
POOL_EXTRA_BODY = bytes.fromhex(
    "10b5" "00f00df8" "014b" "10bd" "c046" "78563412" "efbeadde")
POOL_WRONG_REF_BODY = bytes.fromhex("10b5" "00f00df8" "034b" "10bd" "c046" "78563412")


def read_real_body():
    """The 60 B of `__cxa_begin_cleanup` from the live ELF."""
    return semantic_evidence.read_function(SO, REAL_PHYSICAL, REAL_SIZE)


def stages_body(n):
    """A body with `n` independent beq stages (each branch either
    skips its `movs` or falls through), so 2**n entry->return paths.
    push; bl 0x1020; (beq +0; movs r0, #0) * n; pop {r4, pc}."""
    return (bytes.fromhex("10b5" "00f00df8")
            + (bytes.fromhex("00d0" "0020") * n)
            + bytes.fromhex("10bd"))


def straight_body(n_movs):
    """A straight-line body with 3 + n_movs instructions:
    push; bl 0x1020; `movs r0, #0` * n_movs; pop {r4, pc}."""
    return (bytes.fromhex("10b5" "00f00df8")
            + (bytes.fromhex("0020") * n_movs)
            + bytes.fromhex("10bd"))


def assert_rejected(testcase, body, address, callee, rule, is_thumb=True):
    """The body must be rejected, naming the expected rule."""
    result = contract.analyze_branched_body(body, address, callee,
                                            is_thumb=is_thumb)
    testcase.assertFalse(result["ok"], result)
    testcase.assertTrue(result["reason"].startswith(rule),
                        result["reason"])
    testcase.assertFalse(
        contract.is_single_known_callee_branched(
            body, address, callee, is_thumb=is_thumb))


class BranchedContractPositiveTests(unittest.TestCase):
    def test_synthetic_body_accepted_with_exact_fields(self):
        result = contract.analyze_branched_body(
            SYNTH_BODY, SYNTH_ADDRESS, SYNTH_CALLEE, is_thumb=True)
        self.assertTrue(result["ok"], result["reason"])
        self.assertEqual(result["path_count"], 2)
        self.assertEqual({tuple(p) for p in result["paths"]},
                         {tuple(p) for p in SYNTH_PATHS})
        self.assertEqual(result["branch_sites"], [
            {"site": 0x1008, "target": 0x100C, "condition": "beq"}])
        self.assertEqual(result["pool_literals"], {})
        self.assertEqual(result["return_site"], 0x100C)
        self.assertEqual(result["instruction_count"], 6)
        self.assertEqual(result["tail"],
                         {"padding_bytes": 0, "pool_words": []})
        self.assertTrue(contract.is_single_known_callee_branched(
            SYNTH_BODY, SYNTH_ADDRESS, SYNTH_CALLEE, is_thumb=True))

    def test_real_body_accepted_with_spec_values(self):
        body = read_real_body()
        self.assertEqual(len(body), REAL_SIZE)
        result = contract.analyze_branched_body(
            body, REAL_PHYSICAL, REAL_CALLEE, is_thumb=True)
        self.assertTrue(result["ok"], result["reason"])
        self.assertEqual(result["path_count"], 4)
        self.assertEqual(sorted(len(p) for p in result["paths"]),
                         [11, 15, 19, 23])
        self.assertEqual({tuple(p) for p in result["paths"]},
                         {tuple(p) for p in REAL_PATHS})
        self.assertEqual(result["branch_sites"], REAL_BRANCH_SITES)
        self.assertEqual(result["pool_literals"], REAL_POOL_LITERALS)
        self.assertEqual(result["return_site"], 0x2CA1AA)
        self.assertEqual(result["instruction_count"], 24)
        self.assertEqual(result["tail"], {
            "padding_bytes": 2,
            "pool_words": [0x2CA1C8, 0x2CA1CC],
        })
        self.assertEqual(result["reachable"], [
            0x2CA194, 0x2CA196, 0x2CA198, 0x2CA19A, 0x2CA19E, 0x2CA1A0,
            0x2CA1A2, 0x2CA1A4, 0x2CA1A6, 0x2CA1A8, 0x2CA1AA, 0x2CA1AC,
            0x2CA1AE, 0x2CA1B0, 0x2CA1B2, 0x2CA1B4, 0x2CA1B6, 0x2CA1B8,
            0x2CA1BA, 0x2CA1BC, 0x2CA1BE, 0x2CA1C0, 0x2CA1C2, 0x2CA1C4,
        ])

    def test_marked_address_normalises_to_physical(self):
        body = read_real_body()
        marked = contract.analyze_branched_body(
            body, REAL_ADDRESS, REAL_CALLEE, is_thumb=True)
        physical = contract.analyze_branched_body(
            body, REAL_PHYSICAL, REAL_CALLEE, is_thumb=True)
        self.assertTrue(marked["ok"], marked["reason"])
        self.assertEqual(marked["paths"], physical["paths"])
        self.assertEqual(marked["branch_sites"], physical["branch_sites"])
        self.assertEqual(marked["pool_literals"], physical["pool_literals"])
        self.assertEqual(marked["return_site"], physical["return_site"])

    def test_pool_body_accepted(self):
        result = contract.analyze_branched_body(
            POOL_OK_BODY, SYNTH_ADDRESS, SYNTH_CALLEE, is_thumb=True)
        self.assertTrue(result["ok"], result["reason"])
        self.assertEqual(result["path_count"], 1)
        self.assertEqual(result["paths"],
                         [[0x1000, 0x1002, 0x1006, 0x1008]])
        self.assertEqual(result["branch_sites"], [])
        self.assertEqual(result["pool_literals"], {0x100C: 0x12345678})
        self.assertEqual(result["return_site"], 0x1008)
        self.assertEqual(result["tail"], {
            "padding_bytes": 2, "pool_words": [0x100C],
        })

    def test_sixteen_paths_is_the_limit_and_passes(self):
        result = contract.analyze_branched_body(
            stages_body(4), SYNTH_ADDRESS, SYNTH_CALLEE, is_thumb=True)
        self.assertTrue(result["ok"], result["reason"])
        self.assertEqual(result["path_count"], 16)

    def test_128_instructions_is_the_limit_and_passes(self):
        result = contract.analyze_branched_body(
            straight_body(125), SYNTH_ADDRESS, SYNTH_CALLEE, is_thumb=True)
        self.assertTrue(result["ok"], result["reason"])
        self.assertEqual(result["instruction_count"], 128)


class BranchedContractNegativeTests(unittest.TestCase):
    def test_wrong_callee_rejected_r2(self):
        assert_rejected(self, WRONG_CALLEE_BODY, SYNTH_ADDRESS,
                        SYNTH_CALLEE, "R2")

    def test_zero_calls_rejected_r2(self):
        assert_rejected(self, ZERO_CALL_BODY, SYNTH_ADDRESS,
                        SYNTH_CALLEE, "R2")

    def test_two_calls_rejected_r2(self):
        assert_rejected(self, TWO_CALL_BODY, SYNTH_ADDRESS,
                        SYNTH_CALLEE, "R2")

    def test_path_skipping_the_call_rejected_r3(self):
        assert_rejected(self, SKIP_BL_BODY, SYNTH_ADDRESS,
                        SYNTH_CALLEE, "R3")

    def test_blx_rejected_r4(self):
        assert_rejected(self, BLX_BODY, SYNTH_ADDRESS,
                        SYNTH_CALLEE, "R4")

    def test_direct_pc_write_rejected_r4(self):
        assert_rejected(self, MOV_PC_BODY, SYNTH_ADDRESS,
                        SYNTH_CALLEE, "R4")

    def test_branch_outside_body_rejected_r1(self):
        assert_rejected(self, BRANCH_OUTSIDE_BODY, SYNTH_ADDRESS,
                        SYNTH_CALLEE, "R1")

    def test_branch_landing_mid_instruction_rejected_r1(self):
        assert_rejected(self, BRANCH_MID_BODY, SYNTH_ADDRESS,
                        SYNTH_CALLEE, "R1")

    def test_truncated_body_rejected_r1(self):
        assert_rejected(self, SYNTH_BODY[:-1], SYNTH_ADDRESS,
                        SYNTH_CALLEE, "R1")

    def test_empty_body_rejected_r1(self):
        assert_rejected(self, b"", SYNTH_ADDRESS, SYNTH_CALLEE, "R1")

    def test_cycle_rejected_r6(self):
        assert_rejected(self, CYCLE_BODY, SYNTH_ADDRESS,
                        SYNTH_CALLEE, "R6")

    def test_two_returns_rejected_r8(self):
        assert_rejected(self, TWO_RETURNS_BODY, SYNTH_ADDRESS,
                        SYNTH_CALLEE, "R8")

    def test_no_return_rejected_r8(self):
        assert_rejected(self, NO_RETURN_BODY, SYNTH_ADDRESS,
                        SYNTH_CALLEE, "R8")

    def test_unreferenced_pool_word_rejected_r9(self):
        assert_rejected(self, POOL_EXTRA_BODY, SYNTH_ADDRESS,
                        SYNTH_CALLEE, "R9")

    def test_literal_outside_pool_rejected_r9(self):
        assert_rejected(self, POOL_WRONG_REF_BODY, SYNTH_ADDRESS,
                        SYNTH_CALLEE, "R9")

    def test_trap_rejected_r10(self):
        assert_rejected(self, SVC_BODY, SYNTH_ADDRESS,
                        SYNTH_CALLEE, "R10")

    def test_32_paths_rejected_r11(self):
        assert_rejected(self, stages_body(5), SYNTH_ADDRESS,
                        SYNTH_CALLEE, "R11")

    def test_129_instructions_rejected_r11(self):
        assert_rejected(self, straight_body(126), SYNTH_ADDRESS,
                        SYNTH_CALLEE, "R11")


class BranchedContractScopeTests(unittest.TestCase):
    def test_scope_and_control_flow_claim(self):
        self.assertEqual(contract.SCOPE, "single_known_callee_branched_v1")
        self.assertEqual(contract.CONTROL_FLOW_CLAIM, (
            "acyclic CFG, exactly one bl to the declared callee on every "
            "path, branches internal only, single return, literal pool "
            "accounted"))
        self.assertEqual(contract.MAX_INSTRUCTIONS, 128)
        self.assertEqual(contract.MAX_PATHS, 16)
        self.assertEqual(contract.MAX_CONDITIONAL_BRANCHES, 8)


if __name__ == "__main__":
    unittest.main()
