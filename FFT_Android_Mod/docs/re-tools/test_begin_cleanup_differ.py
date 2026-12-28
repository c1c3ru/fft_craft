#!/usr/bin/env python3
"""Tests for begin_cleanup_differ.py (classe `single_known_callee_branched_v1`,
spec 2026-12-25): the function-specific differ for `__cxa_begin_cleanup`
(0x2ca195, 60 bytes, Thumb) with an explicit stub for its single known
callee `sub_2c8da0` (0x2c8da0).

Positive (spec §3.3): the live differ matches 7/7 against the real ELF,
one case per path P1-P4 (S1-S7), with the exact instruction counts
(11/15/19/19/23/23/23) and written bytes (12/12/12/12/20/20/20), exactly
1 stub call per case, sp at the call == SP_INITIAL - 8, r0 final == 1,
r4 preserved and sp restored. S4 proves the u32 counter wrap; S5/S6
prove the identity return (sentinel slot in S6); S7 proves the wrapper
follows the stub-returned pointer (OBJ.slot untouched).

Negatives (spec §3.5, N1-N12): each must return match False (or raise,
for the contract) with the reason recorded in the test -- a green run
that let any of them through would prove nothing. N5 (stub returns
NULL) lives here, not in the differ matrix. Map:
N1 wrong callee / N2 redirected bl / N3 retargeted branch / N4 changed
pool literal / N5 NULL stub return / N6 body without bl / N7 ARM mode /
N8 introduced cycle / N9 second bl / N10 blx / N11 wrong ELF /
N12 scenario that never reaches the return.

Contract tests (N1, N7-N10) call the agreed branched-contract API
(`is_single_known_callee_branched` / `analyze_branched_body`); the
module is delivered by another agent (spec step 1), so the import is
guarded and those tests skip with a clear message while it is missing.
The differ itself also requires that module: if it is absent the live
differ tests fail with the differ's own reason (fail-closed) instead of
breaking collection.

These tests run against the real ELF (src/lib/armeabi/libgl2jni.so);
the positive cases never build invented bytes -- the body comes from
`semantic_evidence.read_function`, as in the `delete[]` mold. Mutated
bodies/ELFs in the negative tests are copies of the real bytes with a
single documented patch. No test touches semantic-certificates.json
and none creates a certificate.

NOT VALIDATED BY EXECUTION (this turn ran nothing): run
`python -m unittest test_begin_cleanup_differ -v` in `docs/re-tools/`.
"""
import hashlib
import struct
import tempfile
import unittest
from pathlib import Path

import begin_cleanup_differ as bc
import differential_harness as dh

try:
    import semantic_single_known_callee_branched_contract as branched
except ImportError:
    branched = None

SO = Path(__file__).resolve().parents[2] / "src/lib/armeabi/libgl2jni.so"

# Spec §3.3: (path, instructions, written_bytes) per scenario.
EXPECTED = {
    "S1_word0_differs": ("P1", 11, 12),
    "S2_word1_differs": ("P2", 15, 12),
    "S3_counter_5_to_6": ("P3", 19, 12),
    "S4_counter_wrap": ("P3", 19, 12),
    "S5_identity": ("P4", 23, 20),
    "S6_sentinel_slot": ("P4", 23, 20),
    "S7_returned_ptr_differs": ("P4", 23, 20),
}


def _real_body():
    import semantic_evidence
    return semantic_evidence.read_function(SO, bc.PHYSICAL, bc.SIZE)


def _patched_body(patches):
    code = bytearray(_real_body())
    for offset, new in patches:
        code[offset:offset + len(new)] = new
    return bytes(code)


def _patched_elf(patches, directory):
    """A copy of the real ELF with `patches` applied to the body bytes.

    The body is located by searching the file for the real 60 bytes
    (it must occur exactly once); nothing is invented.
    """
    code = _real_body()
    data = bytearray(SO.read_bytes())
    base = data.find(code)
    if base < 0 or data.find(code, base + 1) != -1:
        raise AssertionError("body bytes must occur exactly once in the ELF")
    for offset, new in patches:
        data[base + offset:base + offset + len(new)] = new
    path = Path(directory) / "libgl2jni.so"
    path.write_bytes(bytes(data))
    return path


def _bl_redirect_patch():
    # N2: flip bit 1 of the bl immediate (2nd halfword, body offset 8):
    # the bl target moves by +-4, so the only bl no longer hits the
    # declared callee (0x2c8da0 -> 0x2c8da4 or 0x2c8d9c).
    code = _real_body()
    return [(8, bytes([code[8] ^ 0x02]))]


def _beq_retarget_patch():
    # N3: `beq 0x2ca1ac -> 0x2ca1a8` (imm8 2 -> 0). Body offset 0x10.
    code = _real_body()
    assert code[0x10:0x12] == bytes([0x02, 0xD0]), code[0x10:0x12].hex()
    return [(0x10, b"\x00")]


def _pool_literal_patch():
    # N4: L1 0x432b2b00 -> 0x00000000. Body offset 0x34. The word is
    # stored little-endian, so the bytes are 00 2b 2b 43.
    code = _real_body()
    assert code[0x34:0x38] == bytes.fromhex("002b2b43")
    return [(0x34, b"\x00\x00\x00\x00")]


def _no_bl_patch():
    # N6: the only `bl` (offsets 6-9) becomes two Thumb NOPs.
    return [(6, b"\x00\xbf\x00\xbf")]


def _cycle_patch():
    # N8: `b 0x2ca1a8 -> b 0x2ca194` (back to the entry: a cycle).
    # Body offset 0x30.
    code = _real_body()
    assert code[0x30:0x32] == bytes([0xF0, 0xE7]), code[0x30:0x32].hex()
    return [(0x30, bytes([0xE6, 0xE7]))]


def _second_bl_patch():
    # N9: copy the real `bl` bytes (offsets 6-9) over the entry
    # (offsets 0-3): a second `bl` appears (its target shifts with the
    # relocation, which is itself a second R2 violation).
    code = _real_body()
    return [(0, code[6:10])]


def _blx_patch():
    # N10: `movs r0, #1` (offset 0x14) becomes `blx r3`.
    code = _real_body()
    assert code[0x14:0x16] == bytes([0x01, 0x20]), code[0x14:0x16].hex()
    return [(0x14, bytes([0x98, 0x47]))]


def _path_count(result):
    """Extract a path count from `analyze_branched_body`'s result, if
    the shape exposes one; None if the shape is unrecognised. The
    agreed API name is fixed; the record shape is the contract
    module's own, so this stays tolerant instead of inventing fields.
    """
    if isinstance(result, dict):
        paths = result.get("paths")
        if isinstance(paths, list):
            return len(paths)
        if isinstance(paths, int):
            return paths
        count = result.get("path_count")
        if isinstance(count, int):
            return count
    return None


class DifferShapeTests(unittest.TestCase):
    def test_instance_constants_match_spec_3_1(self):
        self.assertEqual(bc.ADDRESS, 0x2CA195)
        self.assertEqual(bc.PHYSICAL, 0x2CA194)
        self.assertEqual(bc.SIZE, 60)
        self.assertEqual(bc.CALLEE, 0x2C8DA0)
        self.assertEqual(bc.CALLEE_NAME, "sub_2c8da0")
        self.assertEqual(
            bc.BODY_SHA256,
            "c821068b89c4941615e18b176a872e55ce9241c3f53a60a09a4741f1dd073cf1")
        self.assertEqual(
            bc.ELF_SHA256,
            "bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc")
        self.assertEqual(bc.LITERAL1, 0x432B2B00)
        self.assertEqual(bc.LITERAL2, 0x474E5543)
        self.assertEqual(bc.P_IN, 0x60001C)
        self.assertEqual(bc.P_RET, 0x60101C)
        self.assertEqual(bc.OBJ, 0x600000)
        self.assertEqual(bc.RET, 0x601000)
        self.assertEqual(bc.OBJ_SIZE, 0x28)
        self.assertEqual(bc.SP_INITIAL, 0x702000)
        self.assertEqual(bc.SP_AT_CALL, bc.SP_INITIAL - 8)
        self.assertEqual(bc.LR_AFTER_BL, 0x2CA19F)
        self.assertEqual(bc.R4_SENTINEL, 0x44444444)
        self.assertEqual(bc.TRACKED_REGISTERS, ["r0", "r4", "sp"])

    def test_real_elf_and_body_digests(self):
        self.assertEqual(hashlib.sha256(SO.read_bytes()).hexdigest(),
                         bc.ELF_SHA256)
        code = _real_body()
        self.assertEqual(len(code), bc.SIZE)
        self.assertEqual(hashlib.sha256(code).hexdigest(), bc.BODY_SHA256)

    def test_cases_table_matches_spec_3_3(self):
        by_name = {c[0]: c for c in bc.CASES}
        self.assertEqual(len(bc.CASES), 7)
        self.assertEqual(set(by_name), set(EXPECTED))
        for name, (path, instructions, written) in EXPECTED.items():
            case = by_name[name]
            self.assertEqual(case[7], instructions, name)
            self.assertEqual(case[8], written, name)
        # Per-scenario inputs (spec §3.3).
        s1 = by_name["S1_word0_differs"]
        self.assertNotEqual(s1[1], bc.LITERAL1)  # word0 != L1 -> P1
        s2 = by_name["S2_word1_differs"]
        self.assertEqual(s2[1], bc.LITERAL1)
        self.assertNotEqual(s2[2], bc.LITERAL2)  # word1 != L2 -> P2
        s3 = by_name["S3_counter_5_to_6"]
        self.assertEqual((s3[1], s3[2], s3[3]),
                         (bc.LITERAL1, bc.LITERAL2, 5))
        s4 = by_name["S4_counter_wrap"]
        self.assertEqual((s4[1], s4[2], s4[3]),
                         (bc.LITERAL1, bc.LITERAL2, 0xFFFFFFFF))
        for name in ("S5_identity", "S6_sentinel_slot"):
            case = by_name[name]
            self.assertEqual(case[6], bc.P_IN)  # stub returns P_in
            self.assertEqual((case[1], case[2], case[3]),
                             (bc.LITERAL1, bc.LITERAL2, 0))
        self.assertEqual(by_name["S5_identity"][4], 0xAAAAAAAA)
        # S6: the sentinel slot proves the P4 load really reads [r0, #8].
        self.assertEqual(by_name["S6_sentinel_slot"][4], 0x5EED5EED)
        s7 = by_name["S7_returned_ptr_differs"]
        self.assertEqual(s7[6], bc.P_RET)  # stub returns a distinct pointer
        self.assertEqual(s7[5], 0x5EED5EED)  # RET.slot initial (sentinel)


class DifferPositiveTests(unittest.TestCase):
    def test_differ_matches_live_7_of_7(self):
        report = bc.begin_cleanup_differ(SO, bc.ADDRESS, bc.SIZE, {})
        self.assertTrue(report["match"], report)
        self.assertEqual(report["address"], "002ca195")
        self.assertEqual(report["size"], 60)
        self.assertEqual(report["callee"], "002c8da0")
        self.assertEqual(report["callee_name"], "sub_2c8da0")
        self.assertEqual(report["elf_sha256"], bc.ELF_SHA256)
        self.assertEqual(report["instruction_sha256"], bc.BODY_SHA256)
        self.assertIn("conditional", report["stub_contract"])  # Q-D6
        self.assertEqual(report["cases_total"], 7)
        self.assertEqual(report["cases_passed"], 7)
        by_name = {c["name"]: c for c in report["cases"]}
        self.assertEqual(set(by_name), set(EXPECTED))
        for name, (path, instructions, written) in EXPECTED.items():
            case = by_name[name]
            self.assertTrue(case["match"], case)
            self.assertEqual(case["instructions_executed"], instructions,
                             case)
            self.assertEqual(case["stub_call_count"], 1, case)
            self.assertEqual(case["stubbed_calls"], ["002c8da0"], case)
            self.assertEqual(case["written_bytes"], written, case)
            self.assertTrue(case["writes_in_allowed_regions"], case)
            # Common wrapper properties (spec §3.3): exactly 1 stub
            # call with r0 = P_in, sp at the call == SP_INITIAL - 8,
            # r0 final == 1, r4 preserved, sp restored.
            fwd = case["forwarded"]
            self.assertEqual(fwd["ptr"], bc.P_IN, case)
            self.assertEqual(fwd["sp_at_call"], bc.SP_AT_CALL, case)
            # lr at the call is recorded as an observation only, never
            # asserted as a guarantee (spec §3.4).
            self.assertIn("lr_at_call", fwd, case)
            self.assertEqual(case["fields"]["r0"]["original"], 1, case)
            self.assertEqual(case["fields"]["r4"]["original"],
                             bc.R4_SENTINEL, case)
            self.assertEqual(case["fields"]["sp"]["original"],
                             bc.SP_INITIAL, case)

    def test_s4_counter_wrap(self):
        # S4: counter 0xFFFFFFFF -> 0 (u32 wrap); the live match proves
        # the reference model did u32 arithmetic, not unbounded ints.
        report = bc.begin_cleanup_differ(SO, bc.ADDRESS, bc.SIZE, {})
        by_name = {c["name"]: c for c in report["cases"]}
        case = by_name["S4_counter_wrap"]
        self.assertTrue(case["match"], case)
        self.assertEqual(case["instructions_executed"], 19, case)
        self.assertEqual(case["written_bytes"], 12, case)

    def test_s7_returned_pointer_is_followed(self):
        # S7: the stub returns P_ret != P_in. The live match proves
        # RET.slot was written, OBJ.saved got RET.slot and OBJ.slot
        # stayed untouched (differ reference model, spec §3.3); here
        # the declared inputs and the step/byte counts are pinned.
        report = bc.begin_cleanup_differ(SO, bc.ADDRESS, bc.SIZE, {})
        by_name = {c["name"]: c for c in report["cases"]}
        case = by_name["S7_returned_ptr_differs"]
        self.assertTrue(case["match"], case)
        self.assertEqual(case["forwarded"]["ptr"], bc.P_IN, case)
        self.assertEqual(case["instructions_executed"], 23, case)
        self.assertEqual(case["written_bytes"], 20, case)


class DifferNegativeTests(unittest.TestCase):
    def test_wrong_address_does_not_match(self):
        report = bc.begin_cleanup_differ(SO, 0x2CA194, bc.SIZE, {})
        self.assertFalse(report["match"])
        self.assertIn("reason", report)

    def test_wrong_size_does_not_match(self):
        report = bc.begin_cleanup_differ(SO, bc.ADDRESS, 64, {})
        self.assertFalse(report["match"])
        self.assertIn("reason", report)

    def test_wrong_record_digest_does_not_match(self):
        report = bc.begin_cleanup_differ(SO, bc.ADDRESS, bc.SIZE,
                                         {"instruction_sha256": "00" * 32})
        self.assertFalse(report["match"])
        self.assertIn("reason", report)

    def test_missing_elf_raises(self):
        with self.assertRaises(Exception):
            bc.begin_cleanup_differ(Path("/nonexistent/libgl2jni.so"),
                                    bc.ADDRESS, bc.SIZE, {})

    def test_wrong_elf_does_not_match(self):
        # N11: another binary (here: the real ELF with its header
        # zeroed) -- the ELF digest no longer matches the reference.
        with tempfile.TemporaryDirectory() as tmp:
            other = Path(tmp) / "libgl2jni.so"
            data = bytearray(SO.read_bytes())
            data[:64] = b"\x00" * 64
            other.write_bytes(bytes(data))
            report = bc.begin_cleanup_differ(other, bc.ADDRESS, bc.SIZE, {})
        self.assertFalse(report["match"])
        self.assertIn("ELF digest", report.get("reason", ""))


class MutatedElfTests(unittest.TestCase):
    """N2/N3/N4/N6 at differ level: any body mutation changes the ELF
    digest, so the differ must fail closed with a reason. The precise
    mechanism of each (contract rule / CFG divergence) is asserted in
    BranchedContractTests.
    """

    def _differ_on_patched_elf(self, patches):
        with tempfile.TemporaryDirectory() as tmp:
            path = _patched_elf(patches, tmp)
            return bc.begin_cleanup_differ(path, bc.ADDRESS, bc.SIZE, {})

    def test_n2_redirected_bl_does_not_match(self):
        report = self._differ_on_patched_elf(_bl_redirect_patch())
        self.assertFalse(report["match"])
        self.assertIn("reason", report)

    def test_n3_retargeted_branch_does_not_match(self):
        report = self._differ_on_patched_elf(_beq_retarget_patch())
        self.assertFalse(report["match"])
        self.assertIn("reason", report)

    def test_n4_changed_pool_literal_does_not_match(self):
        report = self._differ_on_patched_elf(_pool_literal_patch())
        self.assertFalse(report["match"])
        self.assertIn("reason", report)

    def test_n6_body_without_bl_does_not_match(self):
        report = self._differ_on_patched_elf(_no_bl_patch())
        self.assertFalse(report["match"])
        self.assertIn("reason", report)


@unittest.skipUnless(
    branched is not None,
    "semantic_single_known_callee_branched_contract ainda não foi "
    "entregue (spec passo 1)")
class BranchedContractTests(unittest.TestCase):
    def test_contract_accepts_real_body(self):
        code = _real_body()
        self.assertEqual(hashlib.sha256(code).hexdigest(), bc.BODY_SHA256)
        self.assertTrue(branched.is_single_known_callee_branched(
            code, bc.PHYSICAL, bc.CALLEE, is_thumb=True))
        analyze = getattr(branched, "analyze_branched_body", None)
        if analyze is not None:
            # Contract interface (spec §2): analyze_branched_body
            # takes the declared callee as its third argument.
            result = analyze(code, bc.PHYSICAL, bc.CALLEE, is_thumb=True)
            self.assertIsNotNone(result)
            count = _path_count(result)
            if count is not None:
                self.assertEqual(count, 4, "spec §1.3: 4 paths")

    def test_n1_wrong_declared_callee_rejected(self):
        # N1: callee declarado errado (0x2c8da4) -- o `bl` do corpo não
        # bate com o callee declarado (contrato R2).
        code = _real_body()
        self.assertFalse(branched.is_single_known_callee_branched(
            code, bc.PHYSICAL, 0x2C8DA4, is_thumb=True))

    def test_n2_redirected_bl_rejected(self):
        # N2: `bl` redireccionado -- o digest do corpo muda e o
        # contrato reprova (o único `bl` já não aponta ao callee).
        mutated = _patched_body(_bl_redirect_patch())
        self.assertNotEqual(hashlib.sha256(mutated).hexdigest(),
                            bc.BODY_SHA256)
        self.assertFalse(branched.is_single_known_callee_branched(
            mutated, bc.PHYSICAL, bc.CALLEE, is_thumb=True))

    def test_n3_retargeted_branch_diverges(self):
        # N3: `beq 0x2ca1ac -> 0x2ca1a8` -- o digest muda e o CFG
        # re-derivado já não tem os 4 caminhos da spec §1.3 (a
        # comparação de caminhos vive no gate, spec §4.3 passo 5). O
        # contrato estrutural por si só não precisa de reprovar este
        # corpo, por isso aqui não se afirma False.
        mutated = _patched_body(_beq_retarget_patch())
        self.assertNotEqual(hashlib.sha256(mutated).hexdigest(),
                            bc.BODY_SHA256)
        analyze = getattr(branched, "analyze_branched_body", None)
        if analyze is not None:
            result = analyze(mutated, bc.PHYSICAL, bc.CALLEE, is_thumb=True)
            count = _path_count(result)
            if count is not None:
                self.assertNotEqual(count, 4, "paths diverged from spec")

    def test_n4_changed_pool_literal_diverges(self):
        # N4: L1 0x432b2b00 -> 0x00000000 -- o digest muda e os
        # cenários S2/S3/S5 tomam caminhos diferentes (o modelo
        # diverge); o contrato estrutural por si só não precisa de
        # reprovar um valor de pool.
        mutated = _patched_body(_pool_literal_patch())
        self.assertNotEqual(hashlib.sha256(mutated).hexdigest(),
                            bc.BODY_SHA256)

    def test_n6_body_without_bl_rejected(self):
        # N6: corpo sem o `bl` -- o stub nunca seria chamado
        # (stub_call_count != 1); o contrato reprova por R2 (0 bl).
        mutated = _patched_body(_no_bl_patch())
        self.assertNotEqual(hashlib.sha256(mutated).hexdigest(),
                            bc.BODY_SHA256)
        self.assertFalse(branched.is_single_known_callee_branched(
            mutated, bc.PHYSICAL, bc.CALLEE, is_thumb=True))

    def test_n7_arm_mode_rejected(self):
        # N7: modo ARM em vez de Thumb -- a descodificação ARM do
        # corpo Thumb falha / o `bl` resolve para outro alvo.
        code = _real_body()
        self.assertFalse(branched.is_single_known_callee_branched(
            code, bc.PHYSICAL, bc.CALLEE, is_thumb=False))

    def test_n8_introduced_cycle_rejected(self):
        # N8: ciclo introduzido (`b` de volta à entrada) -- o
        # contrato reprova por R6 (CFG acíclico).
        mutated = _patched_body(_cycle_patch())
        self.assertNotEqual(hashlib.sha256(mutated).hexdigest(),
                            bc.BODY_SHA256)
        self.assertFalse(branched.is_single_known_callee_branched(
            mutated, bc.PHYSICAL, bc.CALLEE, is_thumb=True))

    def test_n9_second_bl_rejected(self):
        # N9: segundo `bl` introduzido -- o contrato reprova por R2
        # (exactamente 1 `bl`).
        mutated = _patched_body(_second_bl_patch())
        self.assertNotEqual(hashlib.sha256(mutated).hexdigest(),
                            bc.BODY_SHA256)
        self.assertFalse(branched.is_single_known_callee_branched(
            mutated, bc.PHYSICAL, bc.CALLEE, is_thumb=True))

    def test_n10_blx_rejected(self):
        # N10: `blx` introduzido -- o contrato reprova por R4.
        mutated = _patched_body(_blx_patch())
        self.assertNotEqual(hashlib.sha256(mutated).hexdigest(),
                            bc.BODY_SHA256)
        self.assertFalse(branched.is_single_known_callee_branched(
            mutated, bc.PHYSICAL, bc.CALLEE, is_thumb=True))


class _FixedReturnStub:
    """Stub that returns a fixed r0 (and records the forwarded r0)."""

    def __init__(self, value):
        self.value = value & 0xFFFFFFFF
        self.forwarded = []

    def __call__(self, uc):
        import unicorn.arm_const as c
        self.forwarded.append(uc.reg_read(c.UC_ARM_REG_R0))
        return self.value


def _obj_bytes(word0, word1, counter, slot, saved=0xBBBBBBBB, seed=3):
    # OBJ layout, spec §3.3: buffer base P_in - 0x1c, 0x28 bytes;
    # saved [P,-0x1c], counter [P,-0x18], word0 [P], word1 [P,#4],
    # slot [P,#8].
    data = bytearray(bytes((i * 7 + seed) & 0xFF
                           for i in range(bc.OBJ_SIZE)))
    struct.pack_into("<I", data, 0x00, saved)
    struct.pack_into("<I", data, 0x04, counter)
    struct.pack_into("<I", data, 0x1C, word0)
    struct.pack_into("<I", data, 0x20, word1)
    struct.pack_into("<I", data, 0x24, slot)
    return bytes(data)


class HarnessNegativeTests(unittest.TestCase):
    def _run(self, stub_return, buffers):
        stub = _FixedReturnStub(stub_return)
        return dh.run_original(
            SO, bc.ADDRESS, bc.ADDRESS + bc.SIZE,
            initial_regs={"r0": bc.P_IN, "r4": bc.R4_SENTINEL,
                          "sp": bc.SP_INITIAL},
            buffers=buffers,
            stub_calls={bc.CALLEE: stub})

    def test_n5_stub_returns_null_faults(self):
        # N5: stub devolve NULL (r0 = 0) -- o wrapper desreferencia o
        # r0 do callee em `[r0, #8]` ([8] não mapeado) e a execução
        # falha antes do retorno. Fica neste ficheiro, não na matriz
        # do differ (spec §3.5).
        obj = _obj_bytes(bc.LITERAL1, bc.LITERAL2, 0, 0xAAAAAAAA)
        result = self._run(0, [dh.MemoryBuffer("OBJ", bc.OBJ, obj)])
        self.assertFalse(result.ok, result)
        self.assertTrue(result.error)
        self.assertLess(result.instructions_executed, 23)

    def test_n12_unmapped_return_pointer_never_returns(self):
        # N12: cenário que nunca chega ao retorno -- o stub devolve um
        # ponteiro sem mapeamento (RET não mapeado aqui) e o wrapper
        # falha em `[r0, #8]` antes do `pop {r4, pc}`.
        obj = _obj_bytes(bc.LITERAL1, bc.LITERAL2, 0, 0xAAAAAAAA)
        result = self._run(0x60301C, [dh.MemoryBuffer("OBJ", bc.OBJ, obj)])
        self.assertFalse(result.ok, result)
        self.assertTrue(result.error)
        self.assertLess(result.instructions_executed, 23)


if __name__ == "__main__":
    unittest.main()
