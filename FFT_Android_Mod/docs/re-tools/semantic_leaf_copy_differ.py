#!/usr/bin/env python3
"""Per-function live differential runner for the first real
`pure_leaf_copy_v1` certification candidate:
`copy_entry_coord(BWORK*, EDATA*)` at 0x1d9ee0, 120 bytes
(RE_COMPLETUDE_TASKS.md T12.1; spec T06-T12-570-560.md, T12.1).

This is the function-specific `differ` that
`semantic_certificate_gate._default_leaf_copy_differ` deliberately does
NOT provide: a generic default would have to guess buffers/inputs, which
violates "nenhuma estrutura inventada". Everything here is grounded in
prior evidence:

- Body shape: `semantic_leaf_copy_contract.is_pure_leaf_copy` re-checked
  live on the current ELF bytes (30 instructions, 0 bl, 0 branches,
  ends in `bx lr`; checkpoint `docs/re-results/001d9ee0.json`,
  100% coverage, 0 distinct bl).
- Semantics: pseudocode confirmed in
  `docs/REVERSE_ENGINEERING_NOTES.md` sec. 658 (T08) and in
  `docs/re-baseline/types/bwork.h` / `docs/re-baseline/types/edata.h`
  (`sizeof(BWORK) = 0x1e6` confirmed; `sizeof(EDATA)` unknown -- only
  the 5 bytes actually read are modelled, 0x19/0x1a/0x1b/0x1e/0x1f).
- Reference implementation: independent Python port of that pseudocode,
  kept byte-identical in semantics to the T10 harness reference
  (`test_differential_harness.reference_copy_entry_coord`); a test in
  `test_semantic_leaf_copy_differ.py` guards against drift between the
  two copies on a deterministic input set.
- Execution: real ELF bytes under Unicorn via
  `differential_harness.run_original` (T10); no stubs -- the function
  has zero callees, so any escape from [start, end) is a hard failure.

Fail-closed: any structural mismatch, digest mismatch, execution
failure, register or buffer mismatch returns `{"match": False, ...}`
with a reason; nothing here can silently pass.

This module never writes `semantic-certificates.json` and never claims
certification: it only produces the live differential report that
`verify_leaf_copy` consumes. Certification itself still requires the
T11 two-phase flow (phase 1: review request; phase 2: independent
human approval verified via API) -- see
`semantic_leaf_copy_review.py`.
"""
import hashlib
from pathlib import Path

import differential_harness as dh
import semantic_evidence
import semantic_leaf_copy_contract as leaf_copy

ADDRESS = 0x1D9EE0
SIZE = 120
ELF_SHA256 = "bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc"
BODY_SHA256 = "934d934e058bc913b3812fbe9218e318b9ad94be5b4f88992798040cb4bad44c"
# 30 instructions, confirmed by live Capstone disassembly on 2026-12-17.
INSTRUCTIONS_EXPECTED = 30

BWORK_ADDR = 0x600000
EDATA_ADDR = 0x610000
BWORK_SIZE = 0x1E6  # confirmed sizeof(BWORK), see types/bwork.h
EDATA_SIZE = 0x20   # only bytes 0x19..0x1f are read; size is a buffer bound, not sizeof(EDATA)
R4_SENTINEL = 0xA5A55A5A  # proves r4 save/restore across the call
TRACKED_REGISTERS = ["r0", "r1", "r4", "lr", "sp"]


def reference_copy_entry_coord(bwork: bytearray, edata: bytes) -> bytearray:
    """Python port of the cited pseudocode (NOTES sec. 658).

    out[0x4f] = edata[0x19]; out[0x50] = edata[0x1a];
    out[0x51] bit-merge from edata[0x1b] in 3 steps
      (bit 7; bits 0-1, clearing bits 2-3; bits 4-5; bit 6 PRESERVED);
    out[0x184..0x185] = zero-extended halfword of edata[0x1e];
    out[0x186] = edata[0x1f].
    """
    out = bytearray(bwork)
    out[0x4F] = edata[0x19]
    out[0x50] = edata[0x1A]
    b51 = out[0x51]
    b51 = (b51 & ~0x80) | (edata[0x1B] & 0x80)
    b51 = (b51 & ~0x0F) | (edata[0x1B] & 0x03)
    b51 = (b51 & ~0x30) | (edata[0x1B] & 0x30)
    out[0x51] = b51 & 0xFF
    out[0x184] = edata[0x1E]
    out[0x185] = 0  # zero-extended halfword, high byte always 0 here
    out[0x186] = edata[0x1F]
    return out


def _pattern_bwork() -> bytes:
    return bytes((i * 7 + 3) & 0xFF for i in range(BWORK_SIZE))


def _pattern_bwork_alt() -> bytes:
    return bytes((i * 11 + 1) & 0xFF for i in range(BWORK_SIZE))


def _edata(**overrides) -> bytes:
    buf = bytearray(EDATA_SIZE)
    for offset, value in overrides.items():
        buf[int(offset, 16)] = value
    return bytes(buf)


# Deterministic cases. Each is (name, bwork_bytes, edata_bytes).
# Cases 4-6 exist to prove the bit-6 preservation and the bit 2-3
# clearing of BWORK+0x51, which a naive "copy the byte" model would get
# wrong; case 7 proves the zero-extended halfword clears +0x185.
CASES = [
    ("zero_input", bytes(BWORK_SIZE), bytes(EDATA_SIZE)),
    ("representative_nonzero", _pattern_bwork(),
     _edata(**{"0x19": 0x42, "0x1a": 0x9A, "0x1b": 0xD5,
               "0x1e": 0xCC, "0x1f": 0xDD})),
    ("all_bits_set_edata_0x1b", _pattern_bwork_alt(),
     _edata(**{"0x1b": 0xFF})),
    ("bwork_all_ff_edata_zero", bytes([0xFF]) * BWORK_SIZE, bytes(EDATA_SIZE)),
    ("edata_0x1b_only_bit6_bwork_0x51_zero",
     bytes(BWORK_SIZE), _edata(**{"0x1b": 0x40})),
    ("edata_0x1b_only_bit6_bwork_0x51_ff",
     bytes([0xFF]) * BWORK_SIZE, _edata(**{"0x1b": 0x40})),
    ("coord_extremes", _pattern_bwork(),
     _edata(**{"0x1e": 0xFF, "0x1f": 0xFF})),
]


def _run_case(so_path, bwork_bytes, edata_bytes):
    original = dh.run_original(
        so_path, ADDRESS, ADDRESS + SIZE,
        initial_regs={"r0": BWORK_ADDR, "r1": EDATA_ADDR,
                      "r4": R4_SENTINEL},
        buffers=[dh.MemoryBuffer("BWORK", BWORK_ADDR, bwork_bytes),
                 dh.MemoryBuffer("EDATA", EDATA_ADDR, edata_bytes)],
    )
    expected = bytes(reference_copy_entry_coord(
        bytearray(bwork_bytes), edata_bytes))
    # r0/r1 are the input pointers (never written by the body), r4 is
    # saved/restored (str [sp,#-4]! / pop {r4}), lr/sp are the harness
    # return sentinel / stack base, both untouched by the body.
    reference = dh.ExecutionResult(
        True, None, None,
        {"r0": BWORK_ADDR, "r1": EDATA_ADDR, "r4": R4_SENTINEL,
         "lr": 0x6FFFF0, "sp": 0x702000},
        [], {"BWORK": expected, "EDATA": edata_bytes}, [], [], 0)
    return dh.compare(original, reference, tracked_registers=TRACKED_REGISTERS), original


def copy_entry_coord_differ(binary, address, size, record):
    """Gate-compatible differ: (binary, address, size, record) -> report.

    `binary` is a Path to the ELF (same meaning as in
    `semantic_certificate_gate.verify_leaf_copy`). `record` is only used
    for its declared `instruction_sha256` cross-check; the reference
    behaviour comes from NOTES sec. 658, never from the record.
    """
    report = {"match": False, "cases": [], "cases_passed": 0,
              "cases_total": len(CASES), "address": f"{ADDRESS:08x}",
              "size": SIZE, "elf_sha256": ELF_SHA256,
              "instruction_sha256": BODY_SHA256}
    binary = Path(binary)
    if address != ADDRESS or size != SIZE:
        report["reason"] = "differ is specific to copy_entry_coord 0x1d9ee0+120"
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
    if not leaf_copy.is_pure_leaf_copy(code, ADDRESS, is_thumb=False):
        report["reason"] = "ELF body is no longer a pure branch-free, call-free leaf copy"
        return report
    passed = 0
    for name, bwork_bytes, edata_bytes in CASES:
        comparison, original = _run_case(binary, bwork_bytes, edata_bytes)
        case = {"name": name, "match": bool(comparison["match"]),
                "instructions_executed": original.instructions_executed,
                "fields": comparison["fields"]}
        if not original.ok:
            case["error"] = original.error
        if (original.instructions_executed != INSTRUCTIONS_EXPECTED
                and comparison["match"]):
            # A match with a different step count would mean the body
            # changed shape under us; fail closed instead of trusting it.
            case["match"] = False
            case["reason"] = (
                f"expected {INSTRUCTIONS_EXPECTED} instructions, "
                f"executed {original.instructions_executed}")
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
    print(json.dumps(copy_entry_coord_differ(so, ADDRESS, SIZE, {}),
                     indent=2, ensure_ascii=False)[:4000])
    sys.exit(0)
