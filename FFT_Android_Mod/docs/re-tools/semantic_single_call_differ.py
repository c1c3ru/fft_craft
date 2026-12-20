#!/usr/bin/env python3
"""Per-function live differential runner for the first real
`single_known_callee_stub_v1` instance (T12.2; spec T06-T12-570-560.md,
Q2 decidida 2026-12-17 16:27 -03):
`compress(Bytef *dest, uLongf *destLen, const Bytef *source,
uLong sourceLen)` at 0x73ad4, 28 bytes, whose only call is
`bl compress2` (0x73a2c).

This is the function-specific `differ` for the new class: the generic
default is deliberately absent (each function needs its own stub
contract), mirroring `semantic_leaf_copy_differ.py` (T12.1).

What is proved here -- and only this:
- the 7 real instructions run under Unicorn (no mock of the wrapper);
- the single `bl` goes to the declared callee 0x73a2c and is intercepted
  by an EXPLICIT stub (recorded in `stubbed_calls`; nothing of
  `compress2` executes);
- argument forwarding is verbatim: r0=dest, r1=destLen, r2=source,
  r3=sourceLen unchanged into the call, and the 5th argument `level`
  is -1 (`Z_DEFAULT_COMPRESSION`) on the stack at [sp], per the AAPCS
  stack-argument slot -- `mvn ip,#0; str ip,[sp]` in the body;
- the stub's return value is propagated verbatim in r0 (tested with
  the four real zlib codes Z_OK=0, Z_STREAM_ERROR=-2, Z_MEM_ERROR=-4,
  Z_BUF_ERROR=-5, plus one arbitrary value to prove no code mapping);
- r1/r2/r3/ip/sp/lr discipline: r1-r3 untouched, ip == 0xFFFFFFFF
  (the level), sp restored to the harness value, lr == 0x73ae8 (the
  return address the `bl` itself wrote -- the body restores the saved
  harness LR into PC, never into LR);
- the wrapper itself writes nothing outside the stack: the only two
  memory writes are the saved LR and the level slot, both inside the
  harness stack page; DEST/DESTLEN/SRC buffers are byte-identical.

What is NOT proved here (explicit gap, see T12.570): the callee
`compress2` itself -- its internals (`deflateInit_`/`deflate`/
`deflateEnd`, checkpoint 00073a2c.json, 97,62%) are not executed and
not modelled. The stub stands in for the callee's documented zlib
contract only. A certificate under this class would cover the wrapper
contract, never the callee.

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

ADDRESS = 0x73AD4
SIZE = 28
CALLEE = 0x73A2C  # compress2
CALLEE_NAME = "compress2"
ELF_SHA256 = "bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc"
BODY_SHA256 = "19bec2c5924de1eed0d601e677bae758196e9f8fdedee7091510eaeb15cc694b"
# 7 instructions, confirmed by live Capstone disassembly on 2026-12-18:
# str lr,[sp,#-4]!; mvn ip,#0; sub sp,sp,#0xc; str ip,[sp];
# bl 0x73a2c; add sp,sp,#0xc; pop {pc}.
INSTRUCTIONS_EXPECTED = 7
LEVEL_EXPECTED = -1  # Z_DEFAULT_COMPRESSION, per zlib compress2 API

DEST_ADDR = 0x600000
DESTLEN_ADDR = 0x610000
SRC_ADDR = 0x620000
DEST_SIZE = 16
DESTLEN_SIZE = 8
SRC_SIZE = 64
STACK_BASE = 0x700000
STACK_SIZE = 0x4000
RETURN_SENTINEL = 0x6FFFF0
SP_INITIAL = 0x702000
# After the `bl` at 0x73ae4, LR holds its return address 0x73ae8 -- the
# body saves the harness LR (sentinel) on the stack and restores it into
# PC, never into LR, so the final LR is 0x73ae8, NOT the sentinel.
# (In T12.1 there was no call, so LR stayed the sentinel; here the BL
# overwrites it. The first full run caught exactly this: every other
# field matched and only `lr` differed, 0x73ae8 vs 0x6ffff0.)
LR_AFTER_BL = ADDRESS + 0x14  # 0x73ae8, instruction after the bl
TRACKED_REGISTERS = ["r0", "r1", "r2", "r3", "r12", "sp", "lr"]

# zlib return codes (zlib.h public API; compress/compress2 return these).
Z_OK = 0
Z_STREAM_ERROR = -2
Z_MEM_ERROR = -4
Z_BUF_ERROR = -5


def _to_u32(value: int) -> int:
    return value & 0xFFFFFFFF


def _to_s32(value: int) -> int:
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


class _StubRecorder:
    """Explicit stub for the one known callee.

    Records the exact arguments the wrapper forwards (r0-r3 plus the
    stack-slot 5th argument `level`) and returns a configured value.
    The return is stored unsigned: Unicorn's reg_write takes the raw
    32-bit register value, and the differ compares r0 unsigned.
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
        level_raw = int.from_bytes(bytes(uc.mem_read(sp, 4)), "little")
        self.calls.append({
            "dest": r0, "dest_len_ptr": r1, "source": r2,
            "source_len": r3, "sp_at_call": sp,
            "level_raw": level_raw, "level_signed": _to_s32(level_raw),
        })
        return _to_u32(self.return_value)


def _pattern(length: int, seed: int) -> bytes:
    return bytes((i * 7 + seed) & 0xFF for i in range(length))


# Deterministic cases. Each is (name, dest, dest_len_ptr, src, src_len,
# stub_return). Pointers differ across cases to prove forwarding is not
# hardcoded; stub returns cover the four real zlib codes plus one
# arbitrary value (verbatim passthrough, not a code mapping).
CASES = [
    ("z_ok", DEST_ADDR, DESTLEN_ADDR, SRC_ADDR, 1234, Z_OK),
    ("z_buf_error", DEST_ADDR, DESTLEN_ADDR, SRC_ADDR, 1234, Z_BUF_ERROR),
    ("z_mem_error", DEST_ADDR, DESTLEN_ADDR, SRC_ADDR, 1234, Z_MEM_ERROR),
    ("z_stream_error", DEST_ADDR, DESTLEN_ADDR, SRC_ADDR, 1234, Z_STREAM_ERROR),
    ("arbitrary_return_passthrough", DEST_ADDR, DESTLEN_ADDR, SRC_ADDR,
     1234, 0x5A5A5A5A),
    ("other_pointers_zero_srclen", DEST_ADDR + 0x800, DESTLEN_ADDR + 0x400,
     SRC_ADDR + 0x100, 0, Z_OK),
    ("max_srclen_forwarding", DEST_ADDR + 0x1000, DESTLEN_ADDR + 0x800,
     SRC_ADDR + 0x200, 0xFFFFFFFF, Z_OK),
]


def _run_case(so_path, dest, dest_len_ptr, src, src_len, stub_return):
    dest_bytes = _pattern(DEST_SIZE, 3)
    destlen_bytes = (0x1000).to_bytes(DESTLEN_SIZE, "little")
    src_bytes = _pattern(SRC_SIZE, 11)
    recorder = _StubRecorder(stub_return)
    original = dh.run_original(
        so_path, ADDRESS, ADDRESS + SIZE,
        initial_regs={"r0": dest, "r1": dest_len_ptr, "r2": src,
                      "r3": src_len},
        buffers=[dh.MemoryBuffer("DEST", dest, dest_bytes),
                 dh.MemoryBuffer("DESTLEN", dest_len_ptr, destlen_bytes),
                 dh.MemoryBuffer("SRC", src, src_bytes)],
        stub_calls={CALLEE: recorder},
    )
    expected_regs = {"r0": _to_u32(stub_return), "r1": dest_len_ptr,
                     "r2": src, "r3": src_len, "r12": 0xFFFFFFFF,
                     "sp": SP_INITIAL, "lr": LR_AFTER_BL}
    reference = dh.ExecutionResult(
        True, None, None, expected_regs, [],
        {"DEST": dest_bytes, "DESTLEN": destlen_bytes, "SRC": src_bytes},
        [], [], 0)
    comparison = dh.compare(original, reference,
                            tracked_registers=TRACKED_REGISTERS)
    stack_only = bool(original.memory_writes) and all(
        STACK_BASE <= addr < STACK_BASE + STACK_SIZE
        for addr, _ in original.memory_writes)
    return comparison, original, recorder, {
        "stub_calls": original.stubbed_calls,
        "calls_outside_range": original.calls_outside_range,
        "instructions_executed": original.instructions_executed,
        "memory_writes": len(original.memory_writes),
        "stack_writes_only": stack_only,
        "forwarded": recorder.calls[0] if recorder.calls else None,
        "stub_call_count": len(recorder.calls),
    }


def compress_differ(binary, address, size, record):
    """Gate-compatible differ: (binary, address, size, record) -> report.

    `binary` is a Path to the ELF (same meaning as in
    `semantic_certificate_gate.verify_leaf_copy`). `record` is only used
    for its declared `instruction_sha256` cross-check; the reference
    behaviour comes from the zlib compress/compress2 API contract, never
    from the record.
    """
    report = {"match": False, "cases": [], "cases_passed": 0,
              "cases_total": len(CASES), "address": f"{ADDRESS:08x}",
              "size": SIZE, "callee": f"{CALLEE:08x}",
              "callee_name": CALLEE_NAME, "elf_sha256": ELF_SHA256,
              "instruction_sha256": BODY_SHA256}
    binary = Path(binary)
    if address != ADDRESS or size != SIZE:
        report["reason"] = "differ is specific to compress 0x73ad4+28"
        return report
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    if digest != ELF_SHA256:
        report["reason"] = "ELF digest does not match the reference ELF"
        return report
    try:
        code = semantic_evidence.read_function(binary, ADDRESS, SIZE)
    except ValueError as exc:
        report["reason"] = f"cannot read function bytes: {exc}"
        return report
    if hashlib.sha256(code).hexdigest() != BODY_SHA256:
        report["reason"] = "ELF body digest changed since the reference was derived"
        return report
    if isinstance(record, dict) and record.get("instruction_sha256") not in (None, BODY_SHA256):
        report["reason"] = "record instruction_sha256 does not match the ELF body"
        return report
    if not single_call.is_single_known_callee(code, ADDRESS, CALLEE):
        report["reason"] = (
            "ELF body is no longer a single straight-line block with "
            "exactly one bl to the declared callee")
        return report
    passed = 0
    for name, dest, dest_len_ptr, src, src_len, stub_return in CASES:
        comparison, original, recorder, extra = _run_case(
            binary, dest, dest_len_ptr, src, src_len, stub_return)
        case = {"name": name, "match": bool(comparison["match"]),
                "instructions_executed": extra["instructions_executed"],
                "stub_call_count": extra["stub_call_count"],
                "stubbed_calls": [f"{a:08x}" for a in extra["stub_calls"]],
                "forwarded": extra["forwarded"],
                "memory_writes": extra["memory_writes"],
                "stack_writes_only": extra["stack_writes_only"],
                "fields": comparison["fields"]}
        if not original.ok:
            case["error"] = original.error
        # Fail-closed extras the register/buffer diff alone cannot see:
        # step count, exactly one stubbed call to the declared callee,
        # verbatim forwarding (incl. level == -1), and no write outside
        # the stack page.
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
            if (fwd["dest"], fwd["dest_len_ptr"], fwd["source"],
                    fwd["source_len"]) != (dest, dest_len_ptr, src, src_len):
                reasons.append(f"forwarded args differ from inputs: {fwd}")
            if fwd["level_signed"] != LEVEL_EXPECTED:
                reasons.append(
                    f"level forwarded as {fwd['level_signed']}, "
                    f"expected {LEVEL_EXPECTED}")
            if fwd["sp_at_call"] != SP_INITIAL - 0x10:
                reasons.append(
                    f"sp at call {fwd['sp_at_call']:#x}, "
                    f"expected {SP_INITIAL - 0x10:#x}")
        if not extra["stack_writes_only"] or extra["memory_writes"] != 2:
            reasons.append(
                f"expected exactly 2 stack writes, got "
                f"{extra['memory_writes']} (stack_only="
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
    print(json.dumps(compress_differ(so, ADDRESS, SIZE, {}),
                     indent=2, ensure_ascii=False)[:6000])
    sys.exit(0)
