#!/usr/bin/env python3
"""Per-function live differential runner for the first Thumb
`single_known_callee_branched_v1` instance (spec 2026-12-25):
`__cxa_begin_cleanup` at 0x2ca195 (physical 0x2ca194), 60 bytes,
whose only call is `bl sub_2c8da0` (0x2c8da0).

Body (live Capstone disassembly, Thumb; 24 reachable instructions,
50 B; 10 B tail = 2 B alignment NOP + 8 B literal pool):
    0x2ca194  push   {r4, lr}
    0x2ca196  adds   r4, r0, #0
    0x2ca198  subs   r4, #0x38
    0x2ca19a  bl     #0x2c8da0          ; the one known callee
    0x2ca19e  ldr    r2, [r4, #0x38]    ; [r0]
    0x2ca1a0  ldr    r3, [pc, #0x24]    ; L1 = 0x432b2b00
    0x2ca1a2  cmp    r2, r3
    0x2ca1a4  beq    #0x2ca1ac
    0x2ca1a6  str    r4, [r0, #8]
    0x2ca1a8  movs   r0, #1
    0x2ca1aa  pop    {r4, pc}           ; the only return
    0x2ca1ac  ldr    r2, [r4, #0x3c]    ; [r0, #4]
    0x2ca1ae  ldr    r3, [pc, #0x1c]    ; L2 = 0x474e5543
    0x2ca1b0  cmp    r2, r3
    0x2ca1b2  bne    #0x2ca1a6
    0x2ca1b4  ldr    r3, [r4, #0x20]    ; counter = [r0, #-0x18]
    0x2ca1b6  adds   r3, #1
    0x2ca1b8  str    r3, [r4, #0x20]
    0x2ca1ba  cmp    r3, #1
    0x2ca1bc  bne    #0x2ca1a8
    0x2ca1be  ldr    r3, [r0, #8]
    0x2ca1c0  str    r3, [r4, #0x1c]    ; [r0, #-0x1c] = old [r0, #8]
    0x2ca1c2  str    r4, [r0, #8]
    0x2ca1c4  b      #0x2ca1a8

Four paths (P1-P4), 11/15/19/23 instructions, 12/12/12/20 written
bytes (push 8 B + the path's stores). P3 writes only the counter:
the `bne` at 0x2ca1bc jumps to 0x2ca1a8, skipping both slot stores. The wrapper uses the callee's
returned r0 as the base of `[r0, #8]`, so the stub returns a
per-scenario configured pointer, never an arbitrary value.

Stub contract (declared here; the certificate is CONDITIONAL on it,
Q-D6): the stub receives r0 = P_in and records it; it returns the
configured pointer in r0; it preserves r4-r11 and sp (a property of
the harness stub mechanism, assuming the real callee is AAPCS
conformant); it may clobber r1-r3/r12. What the real `sub_2c8da0`
returns in r0 is unknown (Q-B1) -- S7 proves the wrapper follows the
returned pointer, whatever it is.

What is proved here -- and only this (wrapper properties, spec §3.4):
- the real bytes run under Unicorn (no mock of the wrapper);
- the single `bl` goes to the declared callee and is intercepted by an
  EXPLICIT stub (recorded in `stubbed_calls`; nothing of `sub_2c8da0`
  executes); exactly 1 stub call per case, with r0 = P_in and
  sp == SP_INITIAL - 8 at the call;
- r0 final == 1 on every path; r4 preserved (push/pop); sp restored;
- the per-path stores (addresses and values) and byte-identical
  buffers except the declared writes; writes only inside
  {stack} ∪ {OBJ} ∪ {RET}.

NOT asserted (observations only, or out of scope): final r1/r2/r3/r12,
final lr, lr at the call (recorded as observation), the callee's
internals, the meaning of the pool literals (only their values).

Fail-closed: any structural mismatch, digest mismatch, execution
failure, register/buffer mismatch, unexpected memory write, or a stub
call count != 1 returns `{"match": False, ...}` with a reason.

This module never writes `semantic-certificates.json` and never claims
certification: it only produces the live differential report that a
future `verify_single_known_callee_branched` gate function would
consume. Certification itself still requires the T11 two-phase flow
(phase 1: review request; phase 2: independent human approval
verified via API).
"""
import hashlib
import struct
from pathlib import Path

import differential_harness as dh
import semantic_evidence

ADDRESS = 0x2CA195          # marked (Thumb) address, as in the checkpoint
PHYSICAL = 0x2CA194         # physical entry (address & ~1)
SIZE = 60                   # declared window, literal pool included
CALLEE = 0x2C8DA0           # sub_2c8da0 -- no name; do not invent one
CALLEE_NAME = "sub_2c8da0"
ELF_SHA256 = "bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc"
BODY_SHA256 = "c821068b89c4941615e18b176a872e55ce9241c3f53a60a09a4741f1dd073cf1"
LITERAL1 = 0x432B2B00        # [0x2ca1c8], compared with [r0]
LITERAL2 = 0x474E5543        # [0x2ca1cc], compared with [r0, #4]

P_IN = 0x60001C
OBJ = 0x600000              # P_in - 0x1c, 0x28 B, covers [P_in-0x1c, P_in+0xc)
P_RET = 0x60101C
RET = 0x601000              # buffer for the stub-returned pointer (S7)
OBJ_SIZE = 0x28
STACK_BASE = 0x700000
STACK_SIZE = 0x4000
SP_INITIAL = 0x702000
# The `bl` at 0x2ca19a writes LR = 0x2ca19e | 1. Recorded by the stub
# as an observation only -- never asserted (spec §3.4).
LR_AFTER_BL = 0x2CA19F
# push {r4, lr} moves SP by 8 before the bl.
SP_AT_CALL = SP_INITIAL - 8
R4_SENTINEL = 0x44444444
# Only wrapper properties are tracked: r0 final == 1 (movs before the
# only return), r4 preserved (push/pop), sp restored. r1/r2/r3/r12/lr
# are never asserted.
TRACKED_REGISTERS = ["r0", "r4", "sp"]

# OBJ/RET field offsets (relative to the buffer base = pointer - 0x1c).
_OFF_SAVED = 0x00           # [P, -0x1c]
_OFF_COUNTER = 0x04         # [P, -0x18]
_OFF_WORD0 = 0x1C           # [P]
_OFF_WORD1 = 0x20           # [P, #4]
_OFF_SLOT = 0x24            # [P, #8]


def _to_u32(value: int) -> int:
    return value & 0xFFFFFFFF


class _StubRecorder:
    """Explicit stub for the one known callee.

    Records the exact argument the wrapper forwards (r0), sp at the
    call, and lr at the call (observation only), and returns a
    per-scenario configured pointer in r0 -- never an arbitrary value:
    the wrapper dereferences the returned r0 as `[r0, #8]`, so the
    returned pointer is part of the observable behaviour.
    """

    def __init__(self, return_value: int):
        self.return_value = return_value
        self.calls = []

    def __call__(self, uc):
        import unicorn.arm_const as c
        self.calls.append({
            "ptr": uc.reg_read(c.UC_ARM_REG_R0),
            "sp_at_call": uc.reg_read(c.UC_ARM_REG_SP),
            "lr_at_call": uc.reg_read(c.UC_ARM_REG_LR),
        })
        return _to_u32(self.return_value)


def _pattern(length: int, seed: int) -> bytes:
    return bytes((i * 7 + seed) & 0xFF for i in range(length))


def _obj_bytes(word0, word1, counter, slot, saved, seed):
    data = bytearray(_pattern(OBJ_SIZE, seed))
    struct.pack_into("<I", data, _OFF_SAVED, _to_u32(saved))
    struct.pack_into("<I", data, _OFF_COUNTER, _to_u32(counter))
    struct.pack_into("<I", data, _OFF_WORD0, _to_u32(word0))
    struct.pack_into("<I", data, _OFF_WORD1, _to_u32(word1))
    struct.pack_into("<I", data, _OFF_SLOT, _to_u32(slot))
    return bytes(data)


def _put(data: bytes, offset: int, value: int) -> bytes:
    data = bytearray(data)
    struct.pack_into("<I", data, offset, _to_u32(value))
    return bytes(data)


# Deterministic cases. Each is (name, word0, word1, counter, slot,
# ret_slot, stub_return, instructions, written_bytes).
# ret_slot is the initial [P_ret, #8]; it matters only in S7, where
# the wrapper copies it into OBJ.saved.
CASES = [
    # S1: P1, [r0] != L1.
    ("S1_word0_differs", 0x11111111, 0x22222222, 0, 0xAAAAAAAA,
     0xAAAAAAAA, P_IN, 11, 12),
    # S2: P2, [r0] == L1, [r0,#4] != L2.
    ("S2_word1_differs", LITERAL1, 0x22222222, 0, 0xAAAAAAAA,
     0xAAAAAAAA, P_IN, 15, 12),
    # S3: P3, counter 5 -> 6. P3 executes no slot store (the `bne`
    # at 0x2ca1bc jumps to 0x2ca1a8, skipping blocks B and E), so the
    # only data store is the counter: 8 push bytes + 4 = 12.
    ("S3_counter_5_to_6", LITERAL1, LITERAL2, 5, 0xAAAAAAAA,
     0xAAAAAAAA, P_IN, 19, 12),
    # S4: P3, counter 0xFFFFFFFF -> 0 (u32 wrap). Same as S3: 12.
    ("S4_counter_wrap", LITERAL1, LITERAL2, 0xFFFFFFFF, 0xAAAAAAAA,
     0xAAAAAAAA, P_IN, 19, 12),
    # S5: P4, stub returns P_in (identity).
    ("S5_identity", LITERAL1, LITERAL2, 0, 0xAAAAAAAA,
     0xAAAAAAAA, P_IN, 23, 20),
    # S6: P4, sentinel slot proves the load really reads [r0, #8].
    ("S6_sentinel_slot", LITERAL1, LITERAL2, 0, 0x5EED5EED,
     0xAAAAAAAA, P_IN, 23, 20),
    # S7: P4, stub returns P_ret != P_in -- the wrapper must follow it.
    ("S7_returned_ptr_differs", LITERAL1, LITERAL2, 0, 0xAAAAAAAA,
     0x5EED5EED, P_RET, 23, 20),
]


def _run_case(so_path, name, word0, word1, counter, slot, ret_slot,
              stub_return, instructions, written_bytes):
    saved_init = 0xBBBBBBBB
    obj_init = _obj_bytes(word0, word1, counter, slot, saved_init, 3)
    ret_init = _obj_bytes(0x11111111, 0x22222222, 0, ret_slot,
                          0xCCCCCCCC, 11)
    recorder = _StubRecorder(stub_return)
    buffers = [dh.MemoryBuffer("OBJ", OBJ, obj_init),
               dh.MemoryBuffer("RET", RET, ret_init)]
    original = dh.run_original(
        so_path, ADDRESS, ADDRESS + SIZE,
        initial_regs={"r0": P_IN, "r4": R4_SENTINEL, "sp": SP_INITIAL},
        buffers=buffers,
        stub_calls={CALLEE: recorder},
    )
    # Expected final buffers: the declared stores of each path, applied
    # to the initial bytes. The counter store is addressed via r4
    # (derived from P_in), so it always lands in OBJ; the slot store
    # and the P4 load use the stub-returned pointer.
    obj_exp = obj_init
    ret_exp = ret_init
    if instructions >= 19:  # P3/P4: counter += 1
        obj_exp = _put(obj_exp, _OFF_COUNTER, counter + 1)
    if stub_return == P_RET:  # S7: slot store lands in RET; saved
        # comes from RET.slot; OBJ.slot untouched.
        ret_exp = _put(ret_exp, _OFF_SLOT, P_IN - 0x38)
        obj_exp = _put(obj_exp, _OFF_SAVED, ret_slot)
    else:  # P1/P2/P4 with the identity return: slot store lands in OBJ.
        # P3 (19 instructions) executes neither slot store: the `bne`
        # at 0x2ca1bc jumps to 0x2ca1a8, skipping block B (0x2ca1a6)
        # and block E (0x2ca1c2). Only the counter store happens.
        if instructions != 19:
            obj_exp = _put(obj_exp, _OFF_SLOT, P_IN - 0x38)
        if instructions == 23:  # P4: saved = old slot.
            obj_exp = _put(obj_exp, _OFF_SAVED, slot)
    expected_regs = {"r0": 1, "r4": R4_SENTINEL, "sp": SP_INITIAL}
    reference = dh.ExecutionResult(
        True, None, None, expected_regs, [],
        {"OBJ": obj_exp, "RET": ret_exp}, [], [], 0)
    comparison = dh.compare(original, reference,
                            tracked_registers=TRACKED_REGISTERS)
    allowed = [(STACK_BASE, STACK_BASE + STACK_SIZE),
               (OBJ, OBJ + OBJ_SIZE), (RET, RET + OBJ_SIZE)]
    writes_ok = all(
        any(lo <= addr < hi for lo, hi in allowed)
        for addr, _ in original.memory_writes)
    written = sum(len(b) for _, b in original.memory_writes)
    return comparison, original, recorder, {
        "stub_calls": original.stubbed_calls,
        "calls_outside_range": original.calls_outside_range,
        "instructions_executed": original.instructions_executed,
        "memory_writes": len(original.memory_writes),
        "written_bytes": written,
        "writes_in_allowed_regions": writes_ok,
        "forwarded": recorder.calls[0] if recorder.calls else None,
        "stub_call_count": len(recorder.calls),
    }


def begin_cleanup_differ(binary, address, size, record):
    """Gate-compatible differ: (binary, address, size, record) -> report.

    `binary` is a Path to the ELF (same meaning as in
    `semantic_certificate_gate.verify_leaf_copy`). `record` is only used
    for its declared `instruction_sha256` cross-check; the reference
    behaviour comes from the spec §3.3 path table, never from the
    record. The stub contract is CONDITIONAL (Q-D6): a passing report
    proves the wrapper follows the stub-returned pointer; it does not
    prove what the real `sub_2c8da0` returns in r0.
    """
    report = {"match": False, "cases": [], "cases_passed": 0,
              "cases_total": len(CASES), "address": f"{ADDRESS:08x}",
              "size": SIZE, "callee": f"{CALLEE:08x}",
              "callee_name": CALLEE_NAME, "elf_sha256": ELF_SHA256,
              "instruction_sha256": BODY_SHA256,
              "stub_contract": (
                  "conditional (Q-D6): stub returns a per-scenario "
                  "configured pointer in r0; the real sub_2c8da0 "
                  "return contract is unverified")}
    binary = Path(binary)
    if address != ADDRESS or size != SIZE:
        report["reason"] = "differ is specific to __cxa_begin_cleanup 0x2ca195+60"
        return report
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    if digest != ELF_SHA256:
        report["reason"] = "ELF digest does not match the reference ELF"
        return report
    try:
        code = semantic_evidence.read_function(binary, PHYSICAL, SIZE)
    except ValueError as exc:
        report["reason"] = f"cannot read function bytes: {exc}"
        return report
    if hashlib.sha256(code).hexdigest() != BODY_SHA256:
        report["reason"] = "ELF body digest changed since the reference was derived"
        return report
    if isinstance(record, dict) and record.get("instruction_sha256") not in (None, BODY_SHA256):
        report["reason"] = "record instruction_sha256 does not match the ELF body"
        return report
    try:
        import semantic_single_known_callee_branched_contract as branched
    except ImportError:
        report["reason"] = (
            "branched contract module "
            "semantic_single_known_callee_branched_contract is not "
            "available yet (spec step 1); structural check unavailable")
        return report
    if not branched.is_single_known_callee_branched(code, PHYSICAL,
                                                    CALLEE, is_thumb=True):
        report["reason"] = (
            "ELF body is no longer an acyclic CFG with exactly one bl "
            "to the declared callee, a single return and an accounted "
            "literal-pool tail")
        return report
    passed = 0
    for (name, word0, word1, counter, slot, ret_slot, stub_return,
         instructions, written_bytes) in CASES:
        comparison, original, recorder, extra = _run_case(
            binary, name, word0, word1, counter, slot, ret_slot,
            stub_return, instructions, written_bytes)
        case = {"name": name, "match": bool(comparison["match"]),
                "instructions_executed": extra["instructions_executed"],
                "stub_call_count": extra["stub_call_count"],
                "stubbed_calls": [f"{a:08x}" for a in extra["stub_calls"]],
                "forwarded": extra["forwarded"],
                "memory_writes": extra["memory_writes"],
                "written_bytes": extra["written_bytes"],
                "writes_in_allowed_regions":
                    extra["writes_in_allowed_regions"],
                "fields": comparison["fields"]}
        if not original.ok:
            case["error"] = original.error
        # Fail-closed extras the register/buffer diff alone cannot see:
        # step count, exactly one stubbed call to the declared callee,
        # verbatim forwarding (r0 = P_in), sp at the call, and the
        # exact written bytes, all inside {stack} ∪ {OBJ} ∪ {RET}.
        reasons = []
        if extra["instructions_executed"] != instructions:
            reasons.append(
                f"expected {instructions} instructions, "
                f"executed {extra['instructions_executed']}")
        if extra["stub_call_count"] != 1 or extra["stub_calls"] != [CALLEE]:
            reasons.append(
                f"expected exactly one stubbed call to {CALLEE:#x}, "
                f"got {extra['stub_calls']}")
        fwd = extra["forwarded"]
        if fwd is None:
            reasons.append("stub was never invoked")
        else:
            if fwd["ptr"] != P_IN:
                reasons.append(
                    f"forwarded ptr {fwd['ptr']:#x}, expected {P_IN:#x}")
            if fwd["sp_at_call"] != SP_AT_CALL:
                reasons.append(
                    f"sp at call {fwd['sp_at_call']:#x}, "
                    f"expected {SP_AT_CALL:#x}")
        if (not extra["writes_in_allowed_regions"]
                or extra["written_bytes"] != written_bytes):
            reasons.append(
                f"expected exactly {written_bytes} written bytes inside "
                f"{{stack}} ∪ {{OBJ}} ∪ {{RET}}, got "
                f"{extra['written_bytes']} (allowed_regions="
                f"{extra['writes_in_allowed_regions']})")
        if reasons:
            case["match"] = False
            case["reason"] = "; ".join(reasons)
        report["cases"].append(case)
        passed += 1 if case["match"] else 0
    report["cases_passed"] = passed
    report["match"] = passed == len(CASES)
    if not report["match"]:
        report["reason"] = f"{passed}/{len(CASES)} differential cases matched"
    return report


if __name__ == "__main__":
    import json
    import sys
    so = Path(__file__).resolve().parents[2] / "src/lib/armeabi/libgl2jni.so"
    print(json.dumps(begin_cleanup_differ(so, ADDRESS, SIZE, {}),
                     indent=2, ensure_ascii=False))
    sys.exit(0)
