#!/usr/bin/env python3
"""Per-function live differential runner for the first Thumb
`single_known_callee_stub_v1` instance (ataque-92, 2026-12-21):
`operator delete[](void*)` at 0x2c9121 (physical 0x2c9120), 8 bytes,
whose only call is `bl operator delete` (0x2c9114).

Body (live Capstone disassembly, Thumb, 3 instructions, 8/8 bytes):
    0x2c9120  push {r3, lr}
    0x2c9122  bl   #0x2c9114   ; operator delete(void*)
    0x2c9126  pop  {r3, pc}

Mold: T12.2 (`compress` -> `compress2`, ARM). Differences vs. T12.2:
- Thumb, not ARM; the gate contract already supports `is_thumb=True`
  (main, D1/D2 version).
- The callee returns void (C++ `operator delete(void*)`): there is no
  return code to propagate. The stub still returns a configured value
  and the differ asserts r0 final equals it verbatim -- proving the
  wrapper does not remap or depend on r0 after the call, without
  inventing a return contract for a void function.
- No stack argument: forwarding is r0 only. In the stubbed execution
  r1/r2/r3 are observed preserved (distinct values per case); only r3
  is a property of the wrapper itself (saved/restored by push/pop) --
  r1/r2 are caller-saved (AAPCS) and the real callee may clobber them.
- The callee itself (`operator delete`, 12 B, `beq` null-check + call
  to sub_2ce07c) is NOT executed and NOT modelled: the stub stands in
  for its documented C++ contract only (free the pointer; no-op for
  NULL is the callee's decision, not the wrapper's -- the wrapper
  forwards unconditionally, including NULL, proven by the null_ptr
  case). A certificate under this class would cover the wrapper
  contract, never the callee.

What is proved here -- and only this:
- the 3 real instructions run under Unicorn (no mock of the wrapper);
- the single `bl` goes to the declared callee 0x2c9114 and is
  intercepted by an EXPLICIT stub (recorded in `stubbed_calls`;
  nothing of `operator delete` executes);
- argument forwarding is verbatim: r0 reaches the stub identical to
  the input (pointers vary across cases, incl. NULL and 0xFFFFFFFF,
  to prove it is not hardcoded);
- Wrapper discipline (properties of the wrapper itself): r3 preserved
  (push/pop), sp restored to the harness value, r0 after the call
  equal to whatever the callee leaves (the wrapper does not touch r0
  after the call). Stubbed-execution observations only, not wrapper
  guarantees: r1/r2/r12 untouched and lr == 0x2c9127 (the return
  address the `bl` itself wrote, with the Thumb bit -- the body
  restores the saved harness LR into PC, never into LR). With the real
  callee, r1/r2/r12 are caller-saved (AAPCS) and LR is overwritten by
  the callee's own `bl` (observed 0x2c911f on the non-null path).
- the wrapper itself writes nothing outside the stack: the only
  memory written is the 8 bytes of `push {r3, lr}`, inside the
  harness stack page; the pointee buffers are byte-identical.

Fail-closed: any structural mismatch, digest mismatch, execution
failure, register/buffer mismatch, unexpected memory write, or a stub
call count != 1 returns `{"match": False, ...}` with a reason.

This module never writes `semantic-certificates.json` and never claims
certification: it only produces the live differential report that a
future `verify_single_call` gate function would consume. Certification
itself still requires the T11 two-phase flow (phase 1: review request;
phase 2: independent human approval verified via API).
"""
import hashlib
from pathlib import Path

import differential_harness as dh
import semantic_evidence
import semantic_single_call_contract as single_call

ADDRESS = 0x2C9121          # marked (Thumb) address, as in the checkpoint
PHYSICAL = 0x2C9120         # physical entry (address & ~1)
SIZE = 8
CALLEE = 0x2C9114           # operator delete(void*), physical entry
CALLEE_NAME = "operator delete(void*)"
ELF_SHA256 = "bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc"
BODY_SHA256 = "a8b894cfbbccbaca9e9a55cdb95dcd14c3645b17565cffc23ef96c1b14239d6e"
# 3 instructions, confirmed by live Capstone disassembly on 2026-12-21:
# push {r3, lr}; bl 0x2c9114; pop {r3, pc}.
INSTRUCTIONS_EXPECTED = 3

PTR_A = 0x600000
PTR_B = 0x601000
PTR_SIZE = 16
STACK_BASE = 0x700000
STACK_SIZE = 0x4000
RETURN_SENTINEL = 0x6FFFF0
SP_INITIAL = 0x702000
# After the `bl` at 0x2c9122, LR holds its return address 0x2c9127
# (0x2c9126 with the Thumb bit set) -- a Thumb `bl` writes
# LR = (next instruction) | 1. The body saves the harness LR
# (sentinel) on the stack and restores it into PC, never into LR
# (same pattern as T12.2 tentativa 2, where the ARM `bl` wrote the
# plain return address; here the Thumb bit is part of LR).
LR_AFTER_BL = 0x2C9127
# push {r3, lr} moves SP by 8 before the bl.
SP_AT_CALL = SP_INITIAL - 8
R12_SENTINEL = 0x77777777
TRACKED_REGISTERS = ["r0", "r1", "r2", "r3", "r12", "sp", "lr"]


def _to_u32(value: int) -> int:
    return value & 0xFFFFFFFF


class _StubRecorder:
    """Explicit stub for the one known callee (void return).

    Records the exact argument the wrapper forwards (r0, plus r1-r3
    as observed at the call) and returns a configured value in r0.
    The value is arbitrary by design: the callee returns void, so the
    differ asserts only that the wrapper passes the stub's r0 through
    untouched -- it claims no return contract for `operator delete`.
    """

    def __init__(self, return_value: int):
        self.return_value = return_value
        self.calls = []

    def __call__(self, uc):
        import unicorn.arm_const as c
        r0 = uc.reg_read(c.UC_ARM_REG_R0)
        r1 = uc.reg_read(c.UC_ARM_REG_R1)
        r2 = uc.reg_read(c.UC_ARM_REG_R2)
        r3 = uc.reg_read(c.UC_ARM_REG_R3)
        sp = uc.reg_read(c.UC_ARM_REG_SP)
        self.calls.append({
            "ptr": r0, "r1": r1, "r2": r2, "r3": r3,
            "sp_at_call": sp,
        })
        return _to_u32(self.return_value)


def _pattern(length: int, seed: int) -> bytes:
    return bytes((i * 7 + seed) & 0xFF for i in range(length))


# Deterministic cases. Each is (name, ptr, r1, r2, r3, stub_return,
# pointee_buffer_or_None). Pointers vary across cases to prove
# forwarding is not hardcoded; stub returns vary to prove the wrapper
# does not remap r0 after the call.
CASES = [
    ("heap_ptr", PTR_A, 0x11111111, 0x22222222, 0x33333333, 0x0, "PTR_A"),
    ("null_ptr", 0x0, 0xAAAAAAAA, 0xBBBBBBBB, 0xCCCCCCCC, 0x0, None),
    ("arbitrary_return_passthrough", PTR_A, 0x0BADF00D, 0x12345678,
     0x87654321, 0x5A5A5A5A, "PTR_A"),
    ("max_ptr", 0xFFFFFFFF, 0x11112222, 0x33334444, 0x55556666, 0x0, None),
    ("other_ptr", PTR_B, 0xDEADBEEF, 0x0C0FFEE0, 0xFEEDFACE, 0x12345678,
     "PTR_B"),
    ("zero_regs", PTR_A, 0x0, 0x0, 0x0, 0x0, "PTR_A"),
    ("stack_ptr", 0x701000, 0x11112222, 0x33334444, 0x55556666, 0x0, None),
]


def _run_case(so_path, ptr, r1, r2, r3, stub_return, pointee):
    ptr_a_bytes = _pattern(PTR_SIZE, 3)
    ptr_b_bytes = _pattern(PTR_SIZE, 11)
    recorder = _StubRecorder(stub_return)
    buffers = []
    if pointee == "PTR_A":
        buffers.append(dh.MemoryBuffer("PTR_A", PTR_A, ptr_a_bytes))
    if pointee == "PTR_B":
        buffers.append(dh.MemoryBuffer("PTR_B", PTR_B, ptr_b_bytes))
    original = dh.run_original(
        so_path, ADDRESS, ADDRESS + SIZE,
        initial_regs={"r0": ptr, "r1": r1, "r2": r2, "r3": r3,
                      "r12": R12_SENTINEL},
        buffers=buffers,
        stub_calls={CALLEE: recorder},
    )
    expected_regs = {"r0": _to_u32(stub_return), "r1": r1, "r2": r2,
                     "r3": r3, "r12": R12_SENTINEL,
                     "sp": SP_INITIAL, "lr": LR_AFTER_BL}
    expected_buffers = {}
    if pointee == "PTR_A":
        expected_buffers["PTR_A"] = ptr_a_bytes
    if pointee == "PTR_B":
        expected_buffers["PTR_B"] = ptr_b_bytes
    reference = dh.ExecutionResult(
        True, None, None, expected_regs, [],
        expected_buffers, [], [], 0)
    comparison = dh.compare(original, reference,
                            tracked_registers=TRACKED_REGISTERS)
    stack_only = bool(original.memory_writes) and all(
        STACK_BASE <= addr < STACK_BASE + STACK_SIZE
        for addr, _ in original.memory_writes)
    written_bytes = sum(len(b) for _, b in original.memory_writes)
    return comparison, original, recorder, {
        "stub_calls": original.stubbed_calls,
        "calls_outside_range": original.calls_outside_range,
        "instructions_executed": original.instructions_executed,
        "memory_writes": len(original.memory_writes),
        "written_bytes": written_bytes,
        "stack_writes_only": stack_only,
        "forwarded": recorder.calls[0] if recorder.calls else None,
        "stub_call_count": len(recorder.calls),
    }


def delete_array_differ(binary, address, size, record):
    """Gate-compatible differ: (binary, address, size, record) -> report.

    `binary` is a Path to the ELF (same meaning as in
    `semantic_certificate_gate.verify_leaf_copy`). `record` is only used
    for its declared `instruction_sha256` cross-check; the reference
    behaviour comes from the C++ `operator delete` contract, never from
    the record.
    """
    report = {"match": False, "cases": [], "cases_passed": 0,
              "cases_total": len(CASES), "address": f"{ADDRESS:08x}",
              "size": SIZE, "callee": f"{CALLEE:08x}",
              "callee_name": CALLEE_NAME, "elf_sha256": ELF_SHA256,
              "instruction_sha256": BODY_SHA256}
    binary = Path(binary)
    if address != ADDRESS or size != SIZE:
        report["reason"] = "differ is specific to operator delete[] 0x2c9121+8"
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
    if not single_call.is_single_known_callee(code, PHYSICAL, CALLEE,
                                              is_thumb=True):
        report["reason"] = (
            "ELF body is no longer a single straight-line block with "
            "exactly one bl to the declared callee")
        return report
    passed = 0
    for name, ptr, r1, r2, r3, stub_return, pointee in CASES:
        comparison, original, recorder, extra = _run_case(
            binary, ptr, r1, r2, r3, stub_return, pointee)
        case = {"name": name, "match": bool(comparison["match"]),
                "instructions_executed": extra["instructions_executed"],
                "stub_call_count": extra["stub_call_count"],
                "stubbed_calls": [f"{a:08x}" for a in extra["stub_calls"]],
                "forwarded": extra["forwarded"],
                "memory_writes": extra["memory_writes"],
                "written_bytes": extra["written_bytes"],
                "stack_writes_only": extra["stack_writes_only"],
                "fields": comparison["fields"]}
        if not original.ok:
            case["error"] = original.error
        # Fail-closed extras the register/buffer diff alone cannot see:
        # step count, exactly one stubbed call to the declared callee,
        # verbatim forwarding, sp at the call, and exactly the 8 push
        # bytes, all inside the stack page.
        reasons = []
        if extra["instructions_executed"] != INSTRUCTIONS_EXPECTED:
            reasons.append(
                f"expected {INSTRUCTIONS_EXPECTED} instructions, "
                f"executed {extra['instructions_executed']}")
        if extra["stub_call_count"] != 1 or extra["stub_calls"] != [CALLEE]:
            reasons.append(
                f"expected exactly one stubbed call to {CALLEE:#x}, "
                f"got {extra['stub_calls']}")
        fwd = extra["forwarded"]
        if fwd is None:
            reasons.append("stub was never invoked")
        else:
            if fwd["ptr"] != ptr:
                reasons.append(
                    f"forwarded ptr {fwd['ptr']:#x}, expected {ptr:#x}")
            if (fwd["r1"], fwd["r2"], fwd["r3"]) != (r1, r2, r3):
                reasons.append(f"r1-r3 at call differ from inputs: {fwd}")
            if fwd["sp_at_call"] != SP_AT_CALL:
                reasons.append(
                    f"sp at call {fwd['sp_at_call']:#x}, "
                    f"expected {SP_AT_CALL:#x}")
        if not extra["stack_writes_only"] or extra["written_bytes"] != 8:
            reasons.append(
                f"expected exactly 8 stack bytes written, got "
                f"{extra['written_bytes']} (stack_only="
                f"{extra['stack_writes_only']})")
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
    print(json.dumps(delete_array_differ(so, ADDRESS, SIZE, {}),
                     indent=2, ensure_ascii=False))
    sys.exit(0)
