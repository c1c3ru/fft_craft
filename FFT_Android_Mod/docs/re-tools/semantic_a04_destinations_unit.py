#!/usr/bin/env python3
"""A04.2: close the five pending A02 destinations as bounded units.

Each destination is executed in Unicorn on the original ELF bytes up to its
contracted next boundary, against an independent Python model:

- D1 0x000714dc / D2 0x000714e8: PLT veneers. The runtime destination is
  proven by the .rel.plt R_ARM_JUMP_SLOT relocation naming the imported
  symbol (free / malloc); the imported libc body is never executed.
- D3 0x000ab674 (CEGL2_SHADER::Load): prologue executed as a unit up to
  arrival at BL 0x000b6620 (CFILE ctor); the callee/strcpy is not executed.
- D4 0x000b461c (CINPUT_IF_TOUCH::DeleteDevice, 56 bytes): whole function,
  including both leaf callees, against a synthetic object.
- D7 0x002b1bb0 (AppEngine_Dialog_OnClose, 28 bytes): both paths; the
  R0==0 fallthrough tail-calls CFFT_STATE::SetParam, executed as a unit
  with a synthetic GOT slot/global.

No formal semantic certificates are created. Bounded inputs only; this is
not whole-program equivalence and does not close #441/#464.
"""
import argparse
import hashlib
import json
import struct
from pathlib import Path

from elftools.elf.elffile import ELFFile

import semantic_a04_veneer_exec as veneer
import semantic_evidence
import semantic_loop_250 as prior

ELF_SHA = "bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc"
MASK = 0xffffffff
RETURN = 0x710100
STACK = 0x700ffc
STACK_BASE = 0x700000

# D1/D2 PLT veneers -> imported symbol via R_ARM_JUMP_SLOT (type 22).
PLT = {0x714dc: ("free", 0x347d84), 0x714e8: ("malloc", 0x347d88)}
# D3 prologue contract.
D3 = 0xAB674
D3_BL = 0xAB6A4
D3_CALLEE = 0xB6620
D3_LITERAL = 0xAB7F0          # word loaded by LDR R4,[PC,#0x170]
D3_GOT_SLOT = 0x345F0C       # __stack_chk_guard, R_ARM_GLOB_DAT (type 21)
D3_HEX = ("f04f2de970419fe58ddf4de214508de204409fe700c094e50070a0e1"
          "0180a0e10500a0e10210a0e10390a0e12cc28de5dd2b00eb")
GUARD_PTR = 0x500800
CANARY = 0xC0FFEE11
# D4 whole function (56 bytes) + leaves.
D4 = 0xB461C
D4_HEX = ("70402de90050a0e10140a0e1e8ffffeb006050e20600000a0500a0e1"
          "0410a0e1ecffffeb000050e30030e01300308615003080157080bde8")
LEAF1, LEAF1_HEX = 0xB45D0, ("0c30a0e3930101e0013080e04c3193e5010073e3"
                             "01008010530f80120000a0031eff2fe1")
LEAF2, LEAF2_HEX = 0xB45F4, ("593ea0e30c3083e2930101e0012080e0582192e5"
                             "010072e3563f8112030080100000a0031eff2fe1")
OBJ = 0x600000
# D7 whole function (28 bytes) + SetParam leaf (12 bytes).
D7 = 0x2B1BB0
D7_HEX = "002050e21eff2f1108009fe52d10a0e300009fe7716affea94450900"
SETPARAM, SETPARAM_HEX = 0x28C590, "0e1081e2012180e71eff2fe1"
D7_GOT_SLOT = 0x34615C       # R_ARM_RELATIVE (type 23), addend 0x19dd0d0
D7_GOT_ADDEND = 0x19DD0D0
GLOBAL = 0x510000


def original(binary, address, expected_hex):
    raw = semantic_evidence.read_function(
        binary, address, len(bytes.fromhex(expected_hex)))
    if raw.hex() != expected_hex:
        raise ValueError(f"Original ELF byte mismatch 0x{address:x}")
    return raw


def relocations(binary):
    """Map r_offset -> (section, type, symbol name or None)."""
    out = {}
    with binary.open("rb") as stream:
        elf = ELFFile(stream)
        dyn = elf.get_section_by_name(".dynsym")
        for name in (".rel.plt", ".rel.dyn"):
            sec = elf.get_section_by_name(name)
            if sec is None:
                continue
            for rel in sec.iter_relocations():
                sym = (dyn.get_symbol(rel["r_info_sym"])
                       if rel["r_info_sym"] else None)
                out[rel["r_offset"]] = (name, rel["r_info_type"],
                                        sym.name if sym else None)
        symbols = {}
        for sym in dyn.iter_symbols():
            if sym["st_size"]:
                symbols.setdefault(sym["st_value"], []).append(
                    (sym.name, sym["st_size"]))
    return out, symbols


def prove_static(binary):
    if hashlib.sha256(binary.read_bytes()).hexdigest() != ELF_SHA:
        raise ValueError("Wrong ELF original digest")
    rel, symbols = relocations(binary)
    proof = {}
    for addr, (symbol, slot) in PLT.items():
        if rel.get(slot) != (".rel.plt", 22, symbol):
            raise ValueError(f"PLT relocation proof failed 0x{addr:x}")
        proof[f"{addr:08x}"] = {"slot": f"{slot:08x}",
                                "relocation": "R_ARM_JUMP_SLOT",
                                "imported_symbol": symbol}
    if rel.get(D3_GOT_SLOT) != (".rel.dyn", 21, "__stack_chk_guard"):
        raise ValueError("D3 stack guard relocation proof failed")
    if rel.get(D7_GOT_SLOT) != (".rel.dyn", 23, None):
        raise ValueError("D7 GOT relative relocation proof failed")
    data = binary.read_bytes()
    with binary.open("rb") as stream:
        for seg in ELFFile(stream).iter_segments():
            if (seg["p_type"] == "PT_LOAD"
                    and seg["p_vaddr"] <= D7_GOT_SLOT
                    < seg["p_vaddr"] + seg["p_filesz"]):
                off = seg["p_offset"] + D7_GOT_SLOT - seg["p_vaddr"]
                if struct.unpack("<I", data[off:off + 4])[0] != D7_GOT_ADDEND:
                    raise ValueError("D7 GOT addend changed")
                break
        else:
            raise ValueError("D7 GOT slot not file-backed")
    lit = semantic_evidence.read_function(binary, D3_LITERAL, 4)
    if struct.unpack("<I", lit)[0] != 0x29A880:
        raise ValueError("D3 GOT literal changed")
    if (D3 + 0x10 + 8 + 0x29A880) & MASK != D3_GOT_SLOT:
        raise ValueError("D3 GOT slot computation mismatch")
    d7_lit = struct.unpack(
        "<I", semantic_evidence.read_function(binary, D7 + 0x18, 4))[0]
    if d7_lit != 0x94594 or (D7 + 0x10 + 8 + d7_lit) & MASK != D7_GOT_SLOT:
        raise ValueError("D7 GOT slot computation mismatch")
    for addr, size in ((D3, 384), (D4, 56), (D7, 28)):
        if not any(sz == size for _, sz in symbols.get(addr, [])):
            raise ValueError(f"Symbol size proof failed 0x{addr:x}")
    original(binary, D3, D3_HEX)
    original(binary, D4, D4_HEX)
    original(binary, LEAF1, LEAF1_HEX)
    original(binary, LEAF2, LEAF2_HEX)
    original(binary, D7, D7_HEX)
    original(binary, SETPARAM, SETPARAM_HEX)
    veneer.validate_sources(binary)
    return proof


def _uc(pages):
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_PROT_ALL
    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    for page in sorted({p & ~0xfff for p in pages}):
        uc.mem_map(page, 0x1000, UC_PROT_ALL)
    return uc


def _regs():
    from unicorn.arm_const import (
        UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
        UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
        UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
        UC_ARM_REG_R12)
    return (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
            UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7,
            UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10, UC_ARM_REG_R11,
            UC_ARM_REG_R12)


def _run(uc, start, stop, count):
    from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
    trace, reads, writes = [], [], []

    def on_code(machine, pc, size, unused):
        trace.append(pc)
        if pc == stop:
            machine.emu_stop()

    uc.hook_add(UC_HOOK_CODE, on_code)
    uc.hook_add(UC_HOOK_MEM_READ,
                lambda m, a, addr, size, v, u: reads.append((addr, size)))
    uc.hook_add(UC_HOOK_MEM_WRITE,
                lambda m, a, addr, size, v, u: writes.append(
                    (addr, size, v & ((1 << (8 * size)) - 1))))
    uc.emu_start(start, MASK, timeout=1_000_000, count=count)
    return trace, reads, writes


def _seed_regs(seed):
    return [(seed ^ (i * 0x11111111)) & MASK for i in range(13)]


def execute_d3(binary, seed, flags):
    """Prologue unit: stop on arrival at CFILE ctor, never execute it."""
    from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR,
                                   UC_ARM_REG_PC, UC_ARM_REG_SP)
    body = original(binary, D3, D3_HEX)
    initial = _seed_regs(seed)
    uc = _uc([D3, D3_CALLEE, D3_GOT_SLOT, GUARD_PTR, STACK_BASE])
    uc.mem_write(D3, body)
    uc.mem_write(D3_LITERAL, (0x29A880).to_bytes(4, "little"))
    uc.mem_write(D3_GOT_SLOT, GUARD_PTR.to_bytes(4, "little"))
    uc.mem_write(GUARD_PTR, CANARY.to_bytes(4, "little"))
    stack0 = bytes((i * 7 + seed) & 255 for i in range(0x1000))
    uc.mem_write(STACK_BASE, stack0)
    regs = _regs()
    uc.reg_write(UC_ARM_REG_CPSR, flags | 0x10)
    for reg, val in zip(regs, initial):
        uc.reg_write(reg, val)
    uc.reg_write(UC_ARM_REG_SP, STACK)
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    trace, reads, writes = _run(uc, D3, D3_CALLEE, 20)
    want_trace = [D3 + 4 * i for i in range(13)] + [D3_CALLEE]
    if trace != want_trace or uc.reg_read(UC_ARM_REG_PC) != D3_CALLEE:
        raise AssertionError(f"D3 trace {trace}")
    sp = STACK - 36 - 0x234
    expected = initial.copy()
    expected[0] = sp + 0x14          # CFILE buffer on stack
    expected[1] = initial[2]         # path argument
    expected[4] = GUARD_PTR
    expected[5] = sp + 0x14
    expected[7] = initial[0]
    expected[8] = initial[1]
    expected[9] = initial[3]
    expected[12] = CANARY
    if any(uc.reg_read(r) != v for r, v in zip(regs, expected)):
        raise AssertionError("D3 register model mismatch")
    if uc.reg_read(UC_ARM_REG_SP) != sp:
        raise AssertionError("D3 SP mismatch")
    if uc.reg_read(UC_ARM_REG_LR) != D3_BL + 4:
        raise AssertionError("D3 LR continuation mismatch")
    if (uc.reg_read(UC_ARM_REG_CPSR) & 0xf000003f) != (flags | 0x10) & 0xf000003f:
        raise AssertionError("D3 NZCV changed")
    pushed = (initial[4], initial[5], initial[6], initial[7], initial[8],
              initial[9], initial[10], initial[11], RETURN)
    want_writes = [(STACK - 36 + 4 * i, 4, v) for i, v in enumerate(pushed)]
    want_writes.append((sp + 0x22c, 4, CANARY))
    if writes != want_writes:
        raise AssertionError(f"D3 writes {writes}")
    if reads != [(D3_LITERAL, 4), (D3_GOT_SLOT, 4), (GUARD_PTR, 4)]:
        raise AssertionError(f"D3 reads {reads}")


def d4_model(index, dev_field, data_field):
    dev = 0 if dev_field == MASK else OBJ + 12 * index + 0x14c
    if dev == 0:
        return 0, []
    data = 0 if data_field == MASK else OBJ + 0x59c * index + 0x158
    stores = [(dev, MASK), (data, MASK)] if data else []
    return data, stores


def execute_d4(binary, seed, flags, index, dev_field, data_field):
    from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR,
                                   UC_ARM_REG_PC, UC_ARM_REG_SP)
    uc = _uc([D4, LEAF1, OBJ, OBJ + 0x1000, OBJ + 0x2000, OBJ + 0x3000,
              STACK_BASE, RETURN])
    uc.mem_write(D4, original(binary, D4, D4_HEX))
    uc.mem_write(LEAF1, original(binary, LEAF1, LEAF1_HEX))
    uc.mem_write(LEAF2, original(binary, LEAF2, LEAF2_HEX))
    obj0 = bytes((i * 11 + seed) & 255 for i in range(0x4000))
    uc.mem_write(OBJ, obj0)
    dev_addr = OBJ + 12 * index + 0x14c
    data_addr = OBJ + 0x59c * index + 0x158
    uc.mem_write(dev_addr, dev_field.to_bytes(4, "little"))
    uc.mem_write(data_addr, data_field.to_bytes(4, "little"))
    stack0 = bytes((i * 7 + seed) & 255 for i in range(0x1000))
    uc.mem_write(STACK_BASE, stack0)
    initial = _seed_regs(seed)
    initial[0], initial[1] = OBJ, index
    regs = _regs()
    uc.reg_write(UC_ARM_REG_CPSR, flags | 0x10)
    for reg, val in zip(regs, initial):
        uc.reg_write(reg, val)
    uc.reg_write(UC_ARM_REG_SP, STACK)
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    trace, reads, writes = _run(uc, D4, RETURN, 40)
    want_r0, stores = d4_model(index, dev_field, data_field)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN or trace[-1] != RETURN:
        raise AssertionError(f"D4 did not return {trace}")
    expected = initial.copy()
    expected[0] = want_r0
    # Caller-saved scratch per leaves: r1=12*idx or 0x59c*idx, r2, r3.
    expected[1] = (12 * index) & MASK
    expected[3] = dev_field
    if dev_field != MASK:
        expected[1] = (0x59c * index) & MASK
        expected[2] = data_field
        expected[3] = MASK if data_field != MASK else 0x59c
    got = [uc.reg_read(r) for r in regs]
    if got != expected:
        raise AssertionError(f"D4 regs {got} != {expected}")
    last = 0 if dev_field == MASK else want_r0
    nzcv = (((last >> 31) & 1) << 31) | (int(last == 0) << 30) | (1 << 29) | 0x10
    if (uc.reg_read(UC_ARM_REG_CPSR) & 0xf000003f) != nzcv:
        raise AssertionError("D4 NZCV mismatch")
    want_lr = D4 + 0x10 if dev_field == MASK else D4 + 0x24
    if uc.reg_read(UC_ARM_REG_SP) != STACK or uc.reg_read(UC_ARM_REG_LR) != want_lr:
        raise AssertionError("D4 SP/LR mismatch")
    leaf1 = [LEAF1 + 4 * i for i in range(9)]
    if dev_field == MASK:
        want_trace = ([D4, D4 + 4, D4 + 8, D4 + 12] + leaf1
                      + [D4 + 16, D4 + 20, D4 + 52, RETURN])
        want_reads = [(dev_addr, 4)]
    else:
        leaf2 = [LEAF2 + 4 * i for i in range(10)]
        want_trace = ([D4, D4 + 4, D4 + 8, D4 + 12] + leaf1
                      + [D4 + 16, D4 + 20, D4 + 24, D4 + 28, D4 + 32]
                      + leaf2 + [D4 + 36, D4 + 40, D4 + 44, D4 + 48,
                                 D4 + 52, RETURN])
        want_reads = [(dev_addr, 4), (data_addr, 4)]
    want_reads += [(STACK - 16 + 4 * i, 4) for i in range(4)]
    if trace != want_trace or reads != want_reads:
        raise AssertionError(f"D4 trace/reads {trace} {reads}")
    want_writes = [(STACK - 16 + 4 * i, 4, v) for i, v in enumerate(
        (initial[4], initial[5], initial[6], RETURN))]
    want_writes += [(a, 4, v) for a, v in stores]
    if writes != want_writes:
        raise AssertionError(f"D4 writes {writes} != {want_writes}")
    obj = bytearray(obj0)
    obj[dev_addr - OBJ:dev_addr - OBJ + 4] = dev_field.to_bytes(4, "little")
    obj[data_addr - OBJ:data_addr - OBJ + 4] = data_field.to_bytes(4, "little")
    for addr, _, val in [(a, 4, v) for a, v in stores]:
        obj[addr - OBJ:addr - OBJ + 4] = val.to_bytes(4, "little")
    if bytes(uc.mem_read(OBJ, len(obj0))) != bytes(obj):
        raise AssertionError("D4 object memory mismatch")


def execute_d7(binary, seed, flags, value):
    from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR,
                                   UC_ARM_REG_PC, UC_ARM_REG_SP)
    uc = _uc([D7, SETPARAM, D7_GOT_SLOT, GLOBAL, RETURN])
    uc.mem_write(D7, original(binary, D7, D7_HEX))
    uc.mem_write(SETPARAM, original(binary, SETPARAM, SETPARAM_HEX))
    uc.mem_write(D7_GOT_SLOT, GLOBAL.to_bytes(4, "little"))
    glob0 = bytes((i * 13 + seed) & 255 for i in range(0x400))
    uc.mem_write(GLOBAL, glob0)
    initial = _seed_regs(seed)
    initial[0] = value
    regs = _regs()
    uc.reg_write(UC_ARM_REG_CPSR, flags | 0x10)
    for reg, val in zip(regs, initial):
        uc.reg_write(reg, val)
    uc.reg_write(UC_ARM_REG_SP, STACK)
    uc.reg_write(UC_ARM_REG_LR, RETURN)
    trace, reads, writes = _run(uc, D7, RETURN, 12)
    if uc.reg_read(UC_ARM_REG_PC) != RETURN:
        raise AssertionError(f"D7 did not return {trace}")
    expected = initial.copy()
    expected[2] = value
    if value == 0:
        expected[0] = GLOBAL
        expected[1] = 0x2d + 0xe
        want_trace = [D7, D7 + 4, D7 + 8, D7 + 12, D7 + 16, D7 + 20,
                      SETPARAM, SETPARAM + 4, SETPARAM + 8, RETURN]
        want_writes = [(GLOBAL + (0x2d + 0xe) * 4, 4, 0)]
        want_reads = [(D7 + 0x18, 4), (D7_GOT_SLOT, 4)]
    else:
        want_trace = [D7, D7 + 4, RETURN]
        want_writes, want_reads = [], []
    if trace != want_trace:
        raise AssertionError(f"D7 trace {trace}")
    if writes != want_writes or reads != want_reads:
        raise AssertionError(f"D7 effects reads={reads} writes={writes}")
    if any(uc.reg_read(r) != v for r, v in zip(regs, expected)):
        raise AssertionError("D7 register model mismatch")
    if uc.reg_read(UC_ARM_REG_SP) != STACK or uc.reg_read(UC_ARM_REG_LR) != RETURN:
        raise AssertionError("D7 SP/LR changed")
    n, z = (value >> 31) & 1, int(value == 0)
    if (uc.reg_read(UC_ARM_REG_CPSR) & 0xf000003f) != \
            ((n << 31) | (z << 30) | (1 << 29) | 0x10):
        raise AssertionError("D7 NZCV mismatch")
    glob = bytearray(glob0)
    for addr, _, val in want_writes:
        glob[addr - GLOBAL:addr - GLOBAL + 4] = val.to_bytes(4, "little")
    if bytes(uc.mem_read(GLOBAL, len(glob0))) != bytes(glob):
        raise AssertionError("D7 global memory mismatch")


def run_all(binary):
    proof = prove_static(binary)
    counts = {}
    for target in PLT:
        for seed in prior.SEEDS:
            for flags in prior.FLAGS:
                veneer.execute(binary, target, seed, flags)
        counts[f"{target:08x}"] = len(prior.SEEDS) * len(prior.FLAGS)
    n = 0
    for seed in prior.SEEDS:
        for flags in prior.FLAGS:
            execute_d3(binary, seed, flags)
            n += 1
    counts[f"{D3:08x}"] = n
    n = 0
    for dev_field, data_field in ((MASK, MASK), (MASK, 7), (7, MASK), (7, 9)):
        for i, seed in enumerate(prior.SEEDS):
            for flags in prior.FLAGS[:2]:
                execute_d4(binary, seed, flags, i % 4, dev_field, data_field)
                n += 1
    counts[f"{D4:08x}"] = n
    n = 0
    for value in (0, 1, 0x80000000, MASK):
        for seed in prior.SEEDS:
            for flags in prior.FLAGS[:2]:
                execute_d7(binary, seed, flags, value)
                n += 1
    counts[f"{D7:08x}"] = n
    return proof, counts


def snapshot(proof, counts):
    return {"schema": 1, "elf_sha256": ELF_SHA, "plt_proof": proof,
            "cases": counts, "total_cases": sum(counts.values()),
            "modeled_targets": 5, "unmodeled_targets": 0,
            "failed": 0, "new_certificates": 0}


def report(state):
    c = state["cases"]
    return "\n".join([
        "# A04.2 — five destinations closed as bounded units", "",
        "ELF SHA-256: " + state["elf_sha256"], "",
        "| Destination | Contract boundary | Cases | Status |",
        "|---|---|---:|---|",
        f"| 000714dc | PLT veneer -> imported `free` (R_ARM_JUMP_SLOT "
        f"0x347d84); libc body not executed | {c['000714dc']} | modeled |",
        f"| 000714e8 | PLT veneer -> imported `malloc` (R_ARM_JUMP_SLOT "
        f"0x347d88); libc body not executed | {c['000714e8']} | modeled |",
        f"| 000ab674 | CEGL2_SHADER::Load prologue -> arrival at BL "
        f"0x000b6620; callee/strcpy not executed | {c['000ab674']} | modeled |",
        f"| 000b461c | CINPUT_IF_TOUCH::DeleteDevice whole 56-byte "
        f"function incl. both leaves | {c['000b461c']} | modeled |",
        f"| 002b1bb0 | AppEngine_Dialog_OnClose whole 28-byte function; "
        f"R0==0 tail-calls SetParam(global,45,0) | {c['002b1bb0']} | modeled |",
        "",
        "Differential Unicorn x independent Python model on original ELF "
        "bytes: PC trace, R0-R12, SP/LR, NZCV, reads/writes and sentinel "
        "memory checked per case. D1/D2 cases overlap the earlier veneer "
        "executor's 64 cases; coverages are not summed.",
        "",
        "Unknown / not claimed: imported free/malloc bodies and their "
        "runtime addresses, CEGL2_SHADER::Load beyond the first BL, "
        "whole-program equivalence, Android runtime behaviour. "
        "A04 remains in_progress (#441/#464 open). No new certificates.",
        ""])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, required=True)
    p.add_argument("--checkpoint", type=Path, required=True)
    p.add_argument("--report", type=Path, required=True)
    a = p.parse_args()
    proof, counts = run_all(a.binary)
    state = snapshot(proof, counts)
    serialized = json.dumps(state, indent=2, sort_keys=True) + "\n"
    if a.checkpoint.is_file():
        if a.checkpoint.read_text(encoding="utf-8") != serialized:
            raise ValueError("A04.2 checkpoint not reproducible")
    else:
        a.checkpoint.parent.mkdir(parents=True, exist_ok=True)
        a.checkpoint.write_text(serialized, encoding="utf-8")
    a.report.parent.mkdir(parents=True, exist_ok=True)
    a.report.write_text(report(state), encoding="utf-8")
    print("A04_UNIT_TARGETS=5")
    for addr in sorted(counts):
        print(f"A04_UNIT_{addr.upper()}_CASES={counts[addr]}")
    print(f"A04_UNIT_CASES={state['total_cases']}")
    print("A04_UNIT_UNMODELED_TARGETS=0")
    print("A04_FAILED=0")
    print("A04_NEW_CERTIFICATES=0")


if __name__ == "__main__":
    main()
