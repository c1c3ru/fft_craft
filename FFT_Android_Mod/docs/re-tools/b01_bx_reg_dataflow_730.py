#!/usr/bin/env python3
"""B01/#730: backward constant-propagation dataflow for every A32 `BLX`/`BX`
register-indirect branch site, to settle whether any of them can be proven
(or honestly left unresolved) to target `__aeabi_drsub`'s entry (0x2ca898)
or its 2nd instruction (0x2ca89c, the #489 `unreached_unresolved` source).

`b01_thumb_origin_classification_730.py` already found 3,534 such sites and
resolved only the ones whose branch register was loaded by an *immediately
adjacent* `ldr rX, [pc, #N]` literal read (a single fixed pattern). Its own
docstring records this as unresolved scope: "this tool does NOT ... resolve
any BLX/BX-register target". This tool replaces that single pattern with a
bounded backward walk, still confined to one interval's own sequential
decode (the same non-CFG assumption every `*_730.py` tool already makes --
a branch inside the interval is not modeled as two paths; see `b01_thumb_
partial_cfg_730.py` for why that is this corpus's accepted convention for
these screens), and still never a cross-function walk: a register whose
definition is not found inside the current interval (a parameter, a
call's return value, a loop-carried value, a stack slot) is left
UNRESOLVED, not guessed.

Modeled defining instructions for the traced register `rX` (anything else
stops the walk at that register and marks the site UNRESOLVED with the
stopping instruction recorded as evidence):
  - `mov/mvn rX, #imm`            -> exact constant, no runtime dependency.
  - `movw rX, #imm16` matched with the nearest preceding `movt rX, #imm16`
    for the same register (or vice versa) -> exact 32-bit constant.
  - `ldr rX, [pc, #N]`            -> exact constant (the literal word).
  - `mov rX, rY`                  -> continue the walk on `rY`.
  - `add/sub rX, rY, #imm`        -> continue on `rY`, offset the result by
    +/-imm once `rY` resolves.
  - `ldr rX, [rY, #N]` where `rY` resolves to a constant address inside a
    section with real file content (not `.bss`/`SHT_NOBITS`) -> reads that
    section's *link-time initial* word. Recorded as `"static_initial_value"`:
    this is the same category of evidence #731 already certifies (a fixed
    table slot's compiled-in value), but is explicitly weaker than the pure
    constant cases above if the slot could be rewritten before the branch
    executes at runtime -- that possibility is reported, never hidden.

Anything else (arithmetic between two still-unresolved registers, a
register whose last definition is a `bl`/`blx` return value, a load from a
register that is itself never defined inside this interval, `ldr` through
`sp`/an unresolved base, 32+ instructions walked with no resolution) stops
the walk; the site is reported `"resolved": false` with a reason, never a
guessed value.
"""
import argparse
import json
import struct
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from capstone.arm import ARM_INS_BLX, ARM_INS_BX, ARM_OP_IMM, ARM_OP_MEM, ARM_OP_REG

import b01_overlap_elf_evidence as baseline
import b01_thumb_origin_classification_730 as origin
from elftools.elf.elffile import ELFFile

SCHEMA = 1
ISSUE = 730
ELF_SHA256 = baseline.PINNED_ELF_SHA
ROOT = Path(__file__).resolve().parents[2]
WATCH_TARGETS = origin.WATCH_TARGETS
MAX_WALK = 32  # instructions walked backward before giving up, not guessing


class BxRegDataflowError(ValueError):
    pass


def _regnum(insn, reg_id):
    name = insn.reg_name(reg_id)
    return {"r0": 0, "r1": 1, "r2": 2, "r3": 3, "r4": 4, "r5": 5, "r6": 6, "r7": 7,
            "r8": 8, "r9": 9, "sb": 9, "sl": 10, "r10": 10, "fp": 11, "r11": 11,
            "ip": 12, "r12": 12, "sp": 13, "lr": 14, "pc": 15}.get(name)


def _const_op(insn):
    """The single immediate of a `mov/mvn rX, #imm`-shaped instruction, else None."""
    if len(insn.operands) != 2:
        return None
    dst, src = insn.operands
    if dst.type != ARM_OP_REG or src.type != ARM_OP_IMM:
        return None
    return dst, src.imm


def trace_register(insns, start_idx, reg, read_word, depth=0, steps=None):
    """Backward constant-propagation for register `reg`, searched in
    `insns[:start_idx]` (reverse order). Returns a dict with `resolved`
    (bool) and either `value`/`chain`/`kind`, or `reason`/`stopped_at`."""
    if steps is None:
        steps = []
    walked = 0
    idx = start_idx - 1
    while idx >= 0 and walked < MAX_WALK:
        insn = insns[idx]
        walked += 1
        defines = [o for o in insn.operands[:1] if o.type == ARM_OP_REG]
        if not defines or _regnum(insn, defines[0].reg) != reg:
            idx -= 1
            continue
        step_site = f"{insn.address:08x}"
        if insn.mnemonic in ("mov", "movs") and len(insn.operands) == 2 \
                and insn.operands[1].type == ARM_OP_IMM:
            value = insn.operands[1].imm & 0xFFFFFFFF
            steps.append({"site": step_site, "op": "mov_imm", "value": f"{value:08x}"})
            return {"resolved": True, "value": value, "kind": "constant", "chain": steps}
        if insn.mnemonic in ("mvn", "mvns") and len(insn.operands) == 2 \
                and insn.operands[1].type == ARM_OP_IMM:
            value = (~insn.operands[1].imm) & 0xFFFFFFFF
            steps.append({"site": step_site, "op": "mvn_imm", "value": f"{value:08x}"})
            return {"resolved": True, "value": value, "kind": "constant", "chain": steps}
        if insn.mnemonic in ("movw", "movt") and len(insn.operands) == 2 \
                and insn.operands[1].type == ARM_OP_IMM:
            # Whichever of the pair is the nearest preceding definition of
            # `reg` (walking backward from the use site) is found first --
            # for the usual movw-then-movt encoding order that is the movt
            # (the later write, closest to the use). Search both directions
            # from it, bounded by MAX_WALK, for the other half of the pair.
            this_half = insn.operands[1].imm & 0xFFFF
            other = None
            for j in list(range(idx - 1, max(-1, idx - 1 - MAX_WALK), -1)) + \
                    list(range(idx + 1, min(len(insns), idx + 1 + MAX_WALK))):
                cand = insns[j]
                cdef = [o for o in cand.operands[:1] if o.type == ARM_OP_REG]
                if cdef and _regnum(cand, cdef[0].reg) == reg \
                        and cand.mnemonic in ("movw", "movt") and cand.mnemonic != insn.mnemonic \
                        and cand.operands[1].type == ARM_OP_IMM:
                    other = cand.operands[1].imm & 0xFFFF
                    break
            if other is None:
                return {"resolved": False, "reason": f"{insn.mnemonic}_without_matching_pair",
                        "stopped_at": step_site, "chain": steps}
            high, low = (this_half, other) if insn.mnemonic == "movt" else (other, this_half)
            value = (high << 16) | low
            steps.append({"site": step_site, "op": insn.mnemonic, "value": f"{value:08x}"})
            return {"resolved": True, "value": value, "kind": "constant", "chain": steps}
        if insn.mnemonic == "ldr" and len(insn.operands) == 2 \
                and insn.operands[1].type == ARM_OP_MEM:
            mem = insn.operands[1].mem
            base_name = insn.reg_name(mem.base) if mem.base else None
            if base_name == "pc":
                lit = ((insn.address + 8) & ~3) + mem.disp
                value = read_word(lit)
                if value is None:
                    return {"resolved": False, "reason": "literal_pool_outside_mapped_sections",
                            "stopped_at": step_site, "chain": steps}
                steps.append({"site": step_site, "op": "ldr_pc_literal",
                              "literal_addr": f"{lit:08x}", "value": f"{value:08x}"})
                return {"resolved": True, "value": value, "kind": "constant", "chain": steps}
            base_num = _regnum(insn, mem.base) if mem.base else None
            if base_num is None or mem.index != 0:
                return {"resolved": False, "reason": "ldr_indexed_or_unresolved_base",
                        "stopped_at": step_site, "chain": steps}
            base_result = trace_register(insns, idx, base_num, read_word, depth + 1, [])
            if not base_result["resolved"]:
                return {"resolved": False,
                        "reason": f"ldr_base_unresolved({base_result['reason']})",
                        "stopped_at": step_site, "chain": steps}
            addr = (base_result["value"] + mem.disp) & 0xFFFFFFFF
            value = read_word(addr)
            if value is None:
                return {"resolved": False, "reason": "ldr_target_outside_mapped_sections",
                        "stopped_at": step_site, "chain": steps}
            steps.append({"site": step_site, "op": "ldr_mem", "base_chain": base_result["chain"],
                          "load_addr": f"{addr:08x}", "value": f"{value:08x}"})
            return {"resolved": True, "value": value, "kind": "static_initial_value",
                    "chain": steps}
        if insn.mnemonic in ("mov", "movs") and len(insn.operands) == 2 \
                and insn.operands[1].type == ARM_OP_REG:
            src_num = _regnum(insn, insn.operands[1].reg)
            if src_num is None:
                return {"resolved": False, "reason": "mov_from_unmodeled_register",
                        "stopped_at": step_site, "chain": steps}
            steps.append({"site": step_site, "op": "mov_reg"})
            return trace_register(insns, idx, src_num, read_word, depth, steps)
        if insn.mnemonic in ("add", "adds", "sub", "subs") and len(insn.operands) == 3 \
                and insn.operands[1].type == ARM_OP_REG and insn.operands[2].type == ARM_OP_IMM:
            src_num = _regnum(insn, insn.operands[1].reg)
            if src_num is None:
                return {"resolved": False, "reason": "add_sub_from_unmodeled_register",
                        "stopped_at": step_site, "chain": steps}
            imm = insn.operands[2].imm
            sign = -1 if insn.mnemonic.startswith("sub") else 1
            steps.append({"site": step_site, "op": insn.mnemonic, "imm": imm})
            base_result = trace_register(insns, idx, src_num, read_word, depth, [])
            if not base_result["resolved"]:
                return {"resolved": False,
                        "reason": f"add_sub_base_unresolved({base_result['reason']})",
                        "stopped_at": step_site, "chain": steps}
            value = (base_result["value"] + sign * imm) & 0xFFFFFFFF
            steps.extend(base_result["chain"])
            return {"resolved": True, "value": value, "kind": base_result["kind"],
                    "chain": steps}
        return {"resolved": False, "reason": f"unmodeled_definition({insn.mnemonic})",
                "stopped_at": step_site, "chain": steps}
    if idx < 0:
        return {"resolved": False, "reason": "no_definition_found_before_start_of_interval",
                "chain": steps}
    return {"resolved": False, "reason": f"walk_limit_reached({MAX_WALK})", "chain": steps}


def find_reg_sites(intervals, tdata, tlo, thi):
    """`[(interval_start, insns, site_idx, reg_num, insn)]` for every A32
    `BLX`/`BX` register-indirect site, decoded the same sequential,
    per-interval way `scan_a32_direct_callers` already does."""
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    md.detail = True
    out = []
    for addr, size, mangled, demangled in intervals:
        if addr & 1 or not (tlo <= addr and addr + size <= thi):
            continue
        data = tdata[addr - tlo: addr - tlo + size]
        insns = list(md.disasm(data, addr))
        for idx, insn in enumerate(insns):
            if insn.id in (ARM_INS_BLX, ARM_INS_BX) and len(insn.operands) == 1 \
                    and insn.operands[0].type == ARM_OP_REG:
                reg_num = _regnum(insn, insn.operands[0].reg)
                out.append((addr, insns, idx, reg_num, insn, demangled or mangled))
    return out


def build(binary_path, inventory_path=None):
    path = Path(binary_path)
    sha = baseline.sha256(path)
    if sha != ELF_SHA256:
        raise BxRegDataflowError(f"ELF sha256 mismatch: {sha} != {ELF_SHA256}")
    inventory_path = Path(inventory_path) if inventory_path else ROOT / "docs/RE_FUNCTION_INVENTORY.csv"
    intervals = origin.load_inventory(inventory_path)
    with path.open("rb") as stream:
        elf = ELFFile(stream)
        text = elf.get_section_by_name(".text")
        tlo = int(text["sh_addr"])
        thi = tlo + int(text["sh_size"])
        stream.seek(int(text["sh_offset"]))
        tdata = stream.read(int(text["sh_size"]))
        sections = [(s.name, int(s["sh_addr"]), int(s["sh_offset"]), int(s["sh_size"]))
                    for s in elf.iter_sections()
                    if int(s["sh_size"]) > 0 and str(s["sh_type"]) != "SHT_NOBITS"]
    raw = path.read_bytes()

    def read_word(vaddr):
        for _name, saddr, soff, ssize in sections:
            if saddr <= vaddr < saddr + ssize and vaddr + 4 <= saddr + ssize:
                return struct.unpack_from("<I", raw, soff + (vaddr - saddr))[0]
        return None

    sites = find_reg_sites(intervals, tdata, tlo, thi)
    resolved, unresolved_by_reason = [], {}
    watch_hits = []
    for addr, insns, idx, reg_num, insn, name in sites:
        if reg_num is None:
            result = {"resolved": False, "reason": "unmodeled_register_operand", "chain": []}
        else:
            result = trace_register(insns, idx, reg_num, read_word)
        record = {"site": f"{insn.address:08x}", "mnemonic": insn.mnemonic,
                  "in_function": f"{addr:08x}", "function_name": name}
        if result["resolved"]:
            value = result["value"]
            even = value & ~1
            record.update(resolved=True, value=f"{value:08x}", kind=result["kind"],
                          chain=result["chain"])
            resolved.append(record)
            if even in WATCH_TARGETS:
                watch_hits.append(record)
        else:
            record.update(resolved=False, reason=result["reason"])
            unresolved_by_reason.setdefault(result["reason"].split("(")[0], 0)
            unresolved_by_reason[result["reason"].split("(")[0]] += 1
    return {
        "schema": SCHEMA,
        "issue": ISSUE,
        "original_elf_sha256": sha,
        "watch_targets": {f"{a:08x}": n for a, n in WATCH_TARGETS.items()},
        "max_walk": MAX_WALK,
        "total_sites": len(sites),
        "resolved_count": len(resolved),
        "unresolved_count": len(sites) - len(resolved),
        "unresolved_by_reason": unresolved_by_reason,
        "resolved_sites": resolved,
        "watch_target_hits": watch_hits,
        "acceptance": {
            "all_sites_classified": len(resolved) + sum(unresolved_by_reason.values()) == len(sites),
            "any_resolved_site_targets_0x2ca89c_or_0x2ca898": bool(watch_hits),
            "reason": (
                f"{len(sites)} A32 BLX/BX register-indirect sites; {len(resolved)} "
                "resolved to a compile-time constant by backward constant "
                "propagation (immediate loads, movw/movt pairs, register "
                "copies, constant-offset arithmetic, and one level of "
                "memory read through a resolved constant address), "
                f"{len(sites) - len(resolved)} left unresolved with a recorded "
                "stopping reason (never guessed). "
                + ("None of the resolved values equal 0x2ca898 or 0x2ca89c."
                   if not watch_hits else
                   f"{len(watch_hits)} resolved site(s) target the watched region -- see watch_target_hits.")
            ),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary")
    parser.add_argument("--inventory", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    result = build(args.binary, inventory_path=args.inventory)
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.write_text(text)
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
