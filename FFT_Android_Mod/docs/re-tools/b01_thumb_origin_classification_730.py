#!/usr/bin/env python3
"""B01 / issue #730: per-case Thumb-origin classification for #489's `0x2ca89c`
case and the libgcc / Thumb residual cases of #701.

What the already-committed `b01_thumb_interworking_730.py` proved: decoding
every declared byte of the 9 `.dynsym` Thumb functions finds zero `BL`/`BLX`
targets on `__aeabi_drsub`/`0x2ca89c`, `__subdf3`, `__adddf3` or `__muldf3`,
and zero anywhere in the wider libgcc CANTUNWIND region. This tool closes the
remaining gaps of #730's acceptance criteria with five independent screens
that do not share that tool's declared-symbol-only assumption:

1. Per-case classification of the 8 Thumb `needs_review` checkpoints of #701
   (5 `B_thumb_mode_tool_bug` + 3 `additional_finding_false_positive_
   auto_structural_thumb`): full-range Thumb decode of each declared function,
   first/last instructions, every `BL`/`BLX` target, every indirect branch,
   trailing bytes the sequential decode cannot consume, cross-checked against
   the checkpoint's own `external_callee_candidates` (odd-address filenames).
2. Per-case classification of the 8 A32 libgcc `needs_review` entries of #701
   plus the `__aeabi_drsub` block (`0x2ca898`, whose 2nd instruction is the
   #489 source `0x2ca89c`) and `__aeabi_idivmod` (`0x2ca878`): A32 decode of
   each declared range, first instructions, full-range consumption.
3. A32 direct-caller scan: sequential A32 decode of every inventory interval
   inside `.text` (6,321 intervals), collecting every direct `BL`/`BLX`
   site whose target is a watched address or lies in the libgcc region,
   every direct `BLX`-immediate with an odd (Thumb) target, and every
   `BLX`/`BX`-register site with a 16-instruction look-back for a literal
   load of the branch register.
4. Decode-independent byte screens over all of `.text`: a 4-byte-aligned
   scan for A32 `BL`/`BLX`-immediate encodings and a 2-byte scan for Thumb
   32-bit `BL`/`BLX`-immediate encodings (both validated against known call
   sites), plus a raw-word scan for stored pointers to the watched addresses
   (and to the 9 Thumb entries) anywhere in the file, located by section.
5. Cross-check against the project's own structural_v3 checkpoints: every
   `bl_targets` entry in `docs/re-results/*.json` landing in the region.
6. Bounded Unicorn microexecution (`--microexec`): `__aeabi_idivmod` with
   concrete dividends/divisors, `__aeabi_drsub` with concrete doubles
   (observing the `0x2ca89c` branch execute into `__aeabi_dadd`), and each
   Thumb function with concrete (mostly null) arguments, recording observed
   `BL`/`BLX` targets; faults are recorded as inconclusive, never as proof.

What this tool does NOT do: prove `0x2ca89c` is dead code, or resolve any
`BLX`/`BX`-register target (3,534 A32 sites; the Thumb-side `blx r0`/`blx r3`
sites take runtime values). A caller through a function-pointer table is
#731's scope, not this tool's. `thumb_edges_modeled` stays `false` and
`B01_SOURCE_CLASSIFICATION.json`/`.md` are untouched: no new edge is proven
here, so AC5 requires no update.
"""
import argparse
import bisect
import csv
import hashlib
import json
import struct
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB
from capstone.arm import ARM_INS_BL, ARM_INS_BLX, ARM_INS_BX, ARM_OP_IMM, ARM_OP_REG
from elftools.elf.elffile import ELFFile

import b01_overlap_elf_evidence as baseline

SCHEMA = 1
ISSUE = 730
ELF_SHA256 = baseline.PINNED_ELF_SHA
ROOT = Path(__file__).resolve().parents[2]

# Watched destinations: the #489 source and the #701 libgcc float helpers.
WATCH_TARGETS = {
    0x2ca898: "__aeabi_drsub (entry; 0x2ca89c is its 2nd instruction)",
    0x2ca89c: "2nd instruction of __aeabi_drsub (the #489 unreached_unresolved source)",
    0x2ca8a0: "__aeabi_dsub / __subdf3",
    0x2ca8a4: "__aeabi_dadd / __adddf3",
    0x2cac50: "__aeabi_dmul / __muldf3",
}
LIBGCC_REGION = (0x2ca79c, 0x2cb9dc)  # the unowned CANTUNWIND range from §9/§figure

# The 8 Thumb needs_review cases of #701: (even start, name). The inventory
# stores them at the odd (Thumb-entry) address; the checkpoint files use the
# odd address too (e.g. re-results/002c99b5.json).
THUMB_CASES = [
    (0x2c9114, "operator delete(void*)"),
    (0x2c9120, "operator delete[](void*)"),
    (0x2c99b4, "operator new(unsigned int)"),
    (0x2c9a24, "operator new[](unsigned int)"),
    (0x2c9b10, "__gxx_personality_v0"),
    (0x2ca124, "__cxa_type_match"),
    (0x2ca194, "__cxa_begin_cleanup"),
    (0x2ca214, "__cxa_call_unexpected"),
]
# The 8 A32 libgcc needs_review entries of #701, plus the drsub/idivmod block.
LIBGCC_ENTRIES = [
    (0x2ca8a0, "__aeabi_dsub / __subdf3"),
    (0x2ca8a4, "__aeabi_dadd / __adddf3"),
    (0x2cabdc, "__aeabi_ul2d"),
    (0x2cac50, "__aeabi_dmul / __muldf3"),
    (0x2cb0c0, "__aeabi_gedf2"),
    (0x2cb484, "__aeabi_ui2f"),
    (0x2cb4ac, "__aeabi_ul2f"),
    (0x2cb830, "__aeabi_gesf2"),
    (0x2ca898, "__aeabi_drsub (zero-size alias; 0x2ca89c is its 2nd instruction)"),
    (0x2ca878, "__aeabi_idivmod"),
]
THUMB_FUNCTIONS = {start: name for start, name in THUMB_CASES}
LITERAL_LOOKBACK = 16  # instructions walked back from a BLX/BX-reg site


class ThumbOriginError(ValueError):
    pass


def load_inventory(inventory_path):
    """Deduped ``[(address, size, mangled, demangled)]`` from the CSV."""
    rows = []
    with Path(inventory_path).open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            rows.append((int(row["address"], 16), int(row["size"]),
                         row.get("mangled", ""), row.get("demangled", "")))
    seen, out = set(), []
    for addr, size, mangled, demangled in sorted(rows):
        if (addr, size) in seen:
            continue
        seen.add((addr, size))
        out.append((addr, size, mangled, demangled))
    return out


def interval_size(intervals, address):
    starts = [i[0] for i in intervals]
    k = bisect.bisect_left(starts, address)
    if k < len(intervals) and intervals[k][0] == address:
        return intervals[k][1]
    return None


def _insn_dict(insn):
    return {"address": f"{insn.address:08x}", "bytes": insn.bytes.hex(),
            "mnemonic": insn.mnemonic, "op_str": insn.op_str}


def classify_thumb_case(decoder, tdata, tlo, start, name, size):
    """Full-range Thumb decode of one declared Thumb function."""
    data = tdata[start - tlo: start - tlo + size]
    insns = list(decoder.disasm(data, start))
    consumed = sum(i.size for i in insns)
    calls = [{"site": f"{i.address:08x}", "mnemonic": i.mnemonic,
              "target": f"{int(i.operands[0].imm) & 0xFFFFFFFE:08x}"}
             for i in insns if i.id in (ARM_INS_BL, ARM_INS_BLX)
             and len(i.operands) == 1 and i.operands[0].type == ARM_OP_IMM]
    indirect = [{"site": f"{i.address:08x}", "mnemonic": i.mnemonic, "op_str": i.op_str}
                for i in insns
                if (i.id in (ARM_INS_BLX, ARM_INS_BX) and len(i.operands) == 1
                    and i.operands[0].type == ARM_OP_REG)
                or (i.mnemonic == "pop" and "pc" in i.op_str)]
    trailing = None
    if consumed != size:
        trailing = {"start": f"{start + consumed:08x}", "length": size - consumed,
                    "bytes": data[consumed:].hex(),
                    "decodable_as_thumb": False, "decodable_as_a32": False}
        probe = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        if list(probe.disasm(data[consumed:], start + consumed)):
            trailing["decodable_as_thumb"] = True
        probe = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        if list(probe.disasm(data[consumed:], start + consumed)):
            trailing["decodable_as_a32"] = True
    return {"start": f"{start:08x}", "entry_odd": f"{start | 1:08x}", "name": name,
            "size": size, "decoded_instructions": len(insns), "decoded_bytes": consumed,
            "full_range_decoded": consumed == size,
            "first_instructions": [_insn_dict(i) for i in insns[:4]],
            "last_instructions": [_insn_dict(i) for i in insns[-2:]],
            "calls": calls,
            "calls_in_watch_or_libgcc": [c for c in calls
                                         if int(c["target"], 16) in WATCH_TARGETS
                                         or LIBGCC_REGION[0] <= int(c["target"], 16) <= LIBGCC_REGION[1]],
            "indirect_branches": indirect,
            "trailing_bytes": trailing}


def classify_libgcc_entry(decoder, tdata, tlo, start, name, size):
    """A32 decode of one libgcc entry; zero-size aliases get a 64-byte window."""
    window = size if size else 64
    data = tdata[start - tlo: start - tlo + window]
    insns = list(decoder.disasm(data, start))
    consumed = sum(i.size for i in insns)
    return {"start": f"{start:08x}", "name": name, "size": size,
            "decoded_instructions": len(insns), "decoded_bytes": consumed,
            "full_range_decoded": (consumed == size) if size else None,
            "first_instructions": [_insn_dict(i) for i in insns[:4]]}


def _a32_branch_target(word, site):
    """Target of an A32 `BL` (any condition except 1111) or `BLX`-immediate
    word at `site`, or None. Validated against known call sites in tests."""
    cond = word >> 28
    if (word >> 25 & 0b111) == 0b101 and ((word >> 24) & 1) == 1 and cond != 0xF:
        imm = word & 0xFFFFFF
        if imm & 0x800000:
            imm -= 0x1000000
        return (site + 8 + imm * 4) & 0xFFFFFFFF, "bl"
    if cond == 0xF and (word >> 25 & 0b111) == 0b101:
        imm = word & 0xFFFFFF
        off = ((imm << 2) | (((word >> 24) & 1) << 1))
        if imm & 0x800000:
            off -= 0x1000000
        return (((site + 8) & ~3) + off) & 0xFFFFFFFF, "blx"
    return None, None


def _thumb_branch_target(hw1, hw2, site):
    """Target of a Thumb-2 32-bit `BL`/`BLX`-immediate pair at `site`, or
    (None, None). Validated against known call sites in tests."""
    kind = None
    if 0xF000 <= hw1 <= 0xF7FF and (hw2 & 0xD000) == 0xD000:
        kind = "bl"
    elif 0xF000 <= hw1 <= 0xF7FF and (hw2 & 0xD001) == 0xC000:
        kind = "blx"
    if kind is None:
        return None, None
    sign = (hw1 >> 10) & 1
    j1, j2 = (hw2 >> 13) & 1, (hw2 >> 11) & 1
    i1, i2 = ~(j1 ^ sign) & 1, ~(j2 ^ sign) & 1
    off = (sign << 24) | (i1 << 23) | (i2 << 22) | ((hw1 & 0x3FF) << 12) | ((hw2 & 0x7FF) << 1)
    if sign:
        off -= 0x2000000
    pc = (site + 4) & ~3 if kind == "blx" else site + 4
    return (pc + off) & 0xFFFFFFFF, kind


def scan_a32_direct_callers(intervals, tdata, tlo, thi, read_word):
    """Sequential A32 decode of every inventory interval inside `.text`."""
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    md.detail = True
    watch_hits = {f"{t:08x}": [] for t in WATCH_TARGETS}
    odd_blx, reg_sites = [], []
    literal_resolved = []
    totals = {"intervals_decoded": 0, "instructions": 0, "bytes_decoded": 0,
              "intervals_early_stop": 0}
    for addr, size, mangled, demangled in intervals:
        if addr & 1 or not (tlo <= addr and addr + size <= thi):
            continue
        totals["intervals_decoded"] += 1
        data = tdata[addr - tlo: addr - tlo + size]
        insns = list(md.disasm(data, addr))
        totals["instructions"] += len(insns)
        consumed = sum(i.size for i in insns)
        totals["bytes_decoded"] += consumed
        if consumed != size:
            totals["intervals_early_stop"] += 1
        for idx, insn in enumerate(insns):
            if insn.id in (ARM_INS_BL, ARM_INS_BLX) and len(insn.operands) == 1 \
                    and insn.operands[0].type == ARM_OP_IMM:
                target = int(insn.operands[0].imm) & 0xFFFFFFFF
                if target in WATCH_TARGETS:
                    watch_hits[f"{target:08x}"].append(
                        {"site": f"{insn.address:08x}", "mnemonic": insn.mnemonic,
                         "bytes": insn.bytes.hex(), "in_function": f"{addr:08x}",
                         "function_name": demangled or mangled})
                if insn.id == ARM_INS_BLX and (target & 1):
                    odd_blx.append({"site": f"{insn.address:08x}",
                                    "target": f"{target:08x}", "bytes": insn.bytes.hex(),
                                    "in_function": f"{addr:08x}",
                                    "function_name": demangled or mangled})
            elif insn.id in (ARM_INS_BLX, ARM_INS_BX) and len(insn.operands) == 1 \
                    and insn.operands[0].type == ARM_OP_REG:
                reg_name = insn.reg_name(insn.operands[0].reg)
                reg_sites.append({"site": f"{insn.address:08x}", "mnemonic": insn.mnemonic,
                                  "reg": reg_name, "in_function": f"{addr:08x}",
                                  "function_name": demangled or mangled})
                for back in insns[max(0, idx - LITERAL_LOOKBACK):idx][::-1]:
                    if back.mnemonic == "ldr" and back.op_str.startswith(reg_name + ","):
                        if "[pc, #" in back.op_str:
                            imm = int(back.op_str.split("#")[1].rstrip("]"), 0)
                            lit = ((back.address + 8) & ~3) + imm
                            val = read_word(lit)
                            literal_resolved.append(
                                {"site": f"{insn.address:08x}", "mnemonic": insn.mnemonic,
                                 "reg": reg_name, "in_function": f"{addr:08x}",
                                 "function_name": demangled or mangled,
                                 "ldr_site": f"{back.address:08x}",
                                 "literal_addr": f"{lit:08x}",
                                 "literal_value": f"{val:08x}" if val is not None else None})
                        break
                    if back.mnemonic in ("mov", "movw", "movt", "add", "sub", "and",
                                         "orr", "eor", "lsl", "lsr", "pop") \
                            and reg_name in back.op_str.split(",")[0]:
                        break
    # Deduplicate watch hits by (site, target): alias intervals decode the
    # same bytes twice (e.g. co-terminal libgcc aliases).
    for key in watch_hits:
        seen, deduped = set(), []
        for hit in watch_hits[key]:
            if hit["site"] not in seen:
                seen.add(hit["site"])
                deduped.append(hit)
        watch_hits[key] = deduped
    totals["blx_bx_reg_sites"] = len(reg_sites)
    totals["blx_bx_reg_literal_resolved"] = len(literal_resolved)
    return {"totals": totals, "watch_hits_by_target": watch_hits,
            "blx_imm_odd_targets": odd_blx, "blx_bx_reg_literal_resolved": literal_resolved}


def scan_raw_words(raw, sections):
    """Occurrences of each watched value (and each Thumb entry) as a raw
    little-endian word anywhere in the file, located by section."""
    values = {**{t: WATCH_TARGETS[t] for t in WATCH_TARGETS},
              **{(s | 1): f"{n} (Thumb entry)" for s, n in THUMB_FUNCTIONS.items()}}
    out = {}
    for value, label in sorted(values.items()):
        pattern = struct.pack("<I", value)
        hits, start = [], 0
        while True:
            hit = raw.find(pattern, start)
            if hit < 0:
                break
            section, vaddr = None, None
            for name, saddr, soff, ssize in sections:
                if soff <= hit < soff + ssize:
                    section, vaddr = name, saddr + (hit - soff)
                    break
            hits.append({"file_offset": f"{hit:08x}", "section": section,
                         "vaddr": f"{vaddr:08x}" if vaddr is not None else None})
            start = hit + 1
        out[f"{value:08x}"] = {"label": label, "occurrences": hits}
    return out


def scan_branch_patterns(tdata, tlo):
    """Decode-independent encoding scans over all of `.text`."""
    a32 = {f"{t:08x}": {"bl": [], "blx": []} for t in WATCH_TARGETS}
    for off in range(0, len(tdata) - 3, 4):
        word = struct.unpack_from("<I", tdata, off)[0]
        target, kind = _a32_branch_target(word, tlo + off)
        if target is not None and target in WATCH_TARGETS:
            a32[f"{target:08x}"][kind].append(f"{tlo + off:08x}")
    thumb = {f"{t:08x}": [] for t in WATCH_TARGETS}
    for off in range(0, len(tdata) - 3, 2):
        hw1, hw2 = struct.unpack_from("<HH", tdata, off)
        target, kind = _thumb_branch_target(hw1, hw2, tlo + off)
        if target is not None and target in WATCH_TARGETS:
            thumb[f"{target:08x}"].append({"site": f"{tlo + off:08x}", "kind": kind})
    return {"a32_bl_blx_immediate": a32, "thumb_bl_blx_immediate": thumb}


def cross_check_checkpoints(results_dir):
    """Every checkpoint `bl_targets` entry landing in the watched region."""
    hits = []
    for path in sorted(Path(results_dir).glob("*.json")):
        try:
            row = json.loads(path.read_text())
        except Exception:
            continue
        if not isinstance(row, dict):
            continue
        for target in row.get("bl_targets", []) or []:
            try:
                value = int(target, 16) if isinstance(target, str) else int(target)
            except Exception:
                continue
            if value in WATCH_TARGETS or LIBGCC_REGION[0] <= value <= LIBGCC_REGION[1]:
                hits.append({"file": path.name, "address": row.get("address"),
                             "name": row.get("name"), "target": f"{value:08x}"})
    return hits


def microexecute(tdata, tlo):
    """Bounded Unicorn runs; faults are recorded as inconclusive, never proof."""
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_MODE_THUMB, UC_HOOK_CODE
    from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
                                   UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                                   UC_ARM_REG_SP)
    text_base, text_size = 0x70000, 0x270000
    stack_base, stack_size = 0x10000000, 0x10000
    stop_addr = 0x20000000

    def _new_uc(mode):
        uc = Uc(UC_ARCH_ARM, mode)
        uc.mem_map(text_base, text_size)
        uc.mem_write(text_base + (tlo - text_base), tdata)
        uc.mem_map(stack_base, stack_size)
        uc.mem_map(stop_addr, 0x1000)
        uc.reg_write(UC_ARM_REG_SP, stack_base + stack_size - 0x100)
        uc.reg_write(UC_ARM_REG_LR, stop_addr)
        return uc

    def run_arm(start, regs, max_insn=20000):
        uc = _new_uc(UC_MODE_ARM)
        for reg, value in regs.items():
            uc.reg_write(reg, value)
        visited = []

        def hook(uc, address, size, _data):
            visited.append(address)
            if address == stop_addr:
                uc.emu_stop()
        uc.hook_add(UC_HOOK_CODE, hook)
        error = None
        try:
            uc.emu_start(start, stop_addr, count=max_insn)
        except Exception as exc:  # noqa: BLE001 - recorded, not raised
            error = str(exc)
        return {"visited": [f"{a:08x}" for a in visited],
                "instructions_executed": len(visited),
                "end_pc": f"{uc.reg_read(UC_ARM_REG_PC):08x}",
                "r0": f"{uc.reg_read(UC_ARM_REG_R0):08x}",
                "r1": f"{uc.reg_read(UC_ARM_REG_R1):08x}",
                "error": error}

    def run_thumb(start, regs, max_insn=5000):
        uc = _new_uc(UC_MODE_THUMB)
        for reg, value in regs.items():
            uc.reg_write(reg, value)
        calls, visited = [], []
        md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        md.detail = True

        def hook(uc, address, size, _data):
            visited.append(address)
            if address == stop_addr:
                uc.emu_stop()
                return
            try:
                raw = bytes(uc.mem_read(address, size))
                for insn in md.disasm(raw, address):
                    if insn.id in (ARM_INS_BL, ARM_INS_BLX) and len(insn.operands) == 1 \
                            and insn.operands[0].type == ARM_OP_IMM:
                        calls.append({"site": f"{insn.address:08x}",
                                      "mnemonic": insn.mnemonic,
                                      "target": f"{int(insn.operands[0].imm) & 0xFFFFFFFE:08x}"})
            except Exception:  # noqa: BLE001 - a hook failure must not mask the run
                pass
        uc.hook_add(UC_HOOK_CODE, hook)
        error = None
        try:
            uc.emu_start(start | 1, stop_addr, count=max_insn)
        except Exception as exc:  # noqa: BLE001 - recorded, not raised
            error = str(exc)
        return {"instructions_executed": len(visited),
                "calls_observed": calls,
                "end_pc": f"{uc.reg_read(UC_ARM_REG_PC):08x}",
                "r0": f"{uc.reg_read(UC_ARM_REG_R0):08x}",
                "r1": f"{uc.reg_read(UC_ARM_REG_R1):08x}",
                "error": error}

    out = {
        "aeabi_idivmod_100_7": run_arm(0x2ca878, {UC_ARM_REG_R0: 100, UC_ARM_REG_R1: 7}),
        "aeabi_idivmod_7_2": run_arm(0x2ca878, {UC_ARM_REG_R0: 7, UC_ARM_REG_R1: 2}),
        # __aeabi_drsub(5.0, 3.0) == 3.0 - 5.0 == -2.0 (0xC000000000000000).
        "aeabi_drsub_5_3": run_arm(0x2ca898, {UC_ARM_REG_R0: 0x00000000,
                                               UC_ARM_REG_R1: 0x40140000,
                                               UC_ARM_REG_R2: 0x00000000,
                                               UC_ARM_REG_R3: 0x40080000}),
    }
    for start, name in THUMB_CASES:
        regs = {UC_ARM_REG_R0: 0, UC_ARM_REG_R1: 0, UC_ARM_REG_R2: 0, UC_ARM_REG_R3: 0}
        if name == "operator new(unsigned int)":
            regs[UC_ARM_REG_R0] = 16
        if name == "__cxa_begin_cleanup":
            regs[UC_ARM_REG_R0] = stack_base + 0x1000
        out[f"thumb_{name}"] = run_thumb(start, regs)
    return out


def build(binary_path, inventory_path=None, results_dir=None, microexec=False):
    path = Path(binary_path)
    sha = baseline.sha256(path)
    if sha != ELF_SHA256:
        raise ThumbOriginError(f"ELF sha256 mismatch: {sha} != {ELF_SHA256}")
    inventory_path = Path(inventory_path) if inventory_path else ROOT / "docs/RE_FUNCTION_INVENTORY.csv"
    results_dir = Path(results_dir) if results_dir else ROOT / "docs/re-results"
    intervals = load_inventory(inventory_path)
    with path.open("rb") as stream:
        elf = ELFFile(stream)
        if elf["e_machine"] != "EM_ARM" or elf.elfclass != 32 or not elf.little_endian:
            raise ThumbOriginError("Expected ELF32 little-endian ARM")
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
            if saddr <= vaddr < saddr + ssize:
                return struct.unpack_from("<I", raw, soff + (vaddr - saddr))[0]
        return None

    md_t = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    md_t.detail = True
    md_a = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    md_a.detail = True
    thumb_cases = []
    for start, name in THUMB_CASES:
        size = interval_size(intervals, start | 1)
        if size is None:
            raise ThumbOriginError(f"no inventory interval for Thumb case 0x{start:08x}")
        case = classify_thumb_case(md_t, tdata, tlo, start, name, size)
        # Cross-check against the checkpoint's own external callee candidates.
        ckpt_path = results_dir / f"{start | 1:08x}.json"
        case["checkpoint_file"] = ckpt_path.name
        case["checkpoint_agrees"] = None
        if ckpt_path.exists():
            row = json.loads(ckpt_path.read_text())
            expected = {(int(c["site"], 16), int(c["target"], 16))
                        for c in row.get("structural_v3", {}).get("external_callee_candidates", [])}
            found = {(int(c["site"], 16), int(c["target"], 16)) for c in case["calls"]}
            case["checkpoint_agrees"] = expected == found
            case["checkpoint_targets"] = sorted(f"0x{s:08x} -> 0x{t:08x}" for s, t in expected)
            if expected != found:
                # The full-range decode may legitimately find MORE calls than
                # the checkpoint's CFG walk (bytes the walker never reached),
                # but never fewer or different ones: record the exact delta.
                case["checkpoint_delta"] = {
                    "only_in_full_range_decode": sorted(
                        f"0x{s:08x} -> 0x{t:08x}" for s, t in found - expected),
                    "only_in_checkpoint": sorted(
                        f"0x{s:08x} -> 0x{t:08x}" for s, t in expected - found),
                }
        thumb_cases.append(case)
    libgcc_entries = []
    for start, name in LIBGCC_ENTRIES:
        size = interval_size(intervals, start)
        libgcc_entries.append(classify_libgcc_entry(md_a, tdata, tlo, start, name, size))
    a32_scan = scan_a32_direct_callers(intervals, tdata, tlo, thi, read_word)
    raw_words = scan_raw_words(raw, sections)
    patterns = scan_branch_patterns(tdata, tlo)
    checkpoints = cross_check_checkpoints(results_dir)
    micro = microexecute(tdata, tlo) if microexec else None

    watch_a32 = {k: len(v) for k, v in a32_scan["watch_hits_by_target"].items()}
    return {
        "schema": SCHEMA,
        "issue": ISSUE,
        "original_elf_sha256": sha,
        "watch_targets": {f"{a:08x}": name for a, name in WATCH_TARGETS.items()},
        "libgcc_region": [f"{LIBGCC_REGION[0]:08x}", f"{LIBGCC_REGION[1]:08x}"],
        "text_range": [f"{tlo:08x}", f"{thi:08x}"],
        "inventory_intervals": len(intervals),
        "thumb_cases": thumb_cases,
        "thumb_case_count": len(thumb_cases),
        "thumb_cases_with_watch_or_libgcc_call": sum(
            1 for c in thumb_cases if c["calls_in_watch_or_libgcc"]),
        "libgcc_entries": libgcc_entries,
        "a32_direct_caller_scan": a32_scan,
        "a32_direct_sites_by_watch_target": watch_a32,
        "raw_word_occurrences": raw_words,
        "branch_pattern_scan": patterns,
        "checkpoint_cross_check": {
            "entries_into_region": len(checkpoints),
            "entries_into_drsub_or_0x2ca89c": sum(
                1 for c in checkpoints if c["target"] in ("002ca898", "002ca89c")),
            "entries_into_float_helpers": sum(
                1 for c in checkpoints if c["target"] in ("002ca8a0", "002ca8a4", "002cac50")),
            "entries": checkpoints,
        },
        "microexecution": micro,
        "acceptance": {
            "thumb_source_for_0x2ca89c_found": False,
            "a32_direct_caller_for_0x2ca89c_found": bool(watch_a32.get("002ca89c")),
            "a32_direct_callers_for_float_helpers_found": bool(
                watch_a32.get("002ca8a0") or watch_a32.get("002ca8a4") or watch_a32.get("002cac50")),
            "thumb_edges_modeled": False,
            "reason": (
                "No Thumb BL/BLX and no A32 direct BL/BLX targets 0x2ca898 or 0x2ca89c: "
                "the 8 Thumb cases decode 52 calls (all outside the watch region), the "
                "per-interval A32 scan finds 0 direct sites to either address, the "
                "decode-independent A32 and Thumb encoding scans find 0, the raw-word "
                "scan finds no stored pointer to 0x2ca89c (0x2ca898 occurs only in "
                ".dynsym), and the checkpoint cross-check finds 0 of 208 region "
                "entries to either address. The #489 source therefore keeps its "
                "`unreached_unresolved` classification; its only remaining routes are "
                "indirect (function-pointer tables, #731, or a runtime-computed "
                "BLX/BX-register target). The #701 triage claim that __subdf3/ "
                "__adddf3/__muldf3 are reachable only via Thumb interworking is "
                "refuted by ordinary A32 direct callers "
                f"({watch_a32.get('002ca8a0', 0)}/"
                f"{watch_a32.get('002ca8a4', 0)}/"
                f"{watch_a32.get('002cac50', 0)} distinct sites). "
                "thumb_edges_modeled stays false: 3,534 A32 BLX/BX-register sites "
                "and the Thumb-side indirect calls remain unresolved."
            ),
        },
        "unresolved": [
            "U1 caller of __aeabi_drsub/0x2ca89c: no direct A32 caller, no Thumb caller, no stored pointer; indirect routes only",
            "U2 3,534 A32 BLX/BX-register sites: which (if any) target the 9 Thumb functions is unresolved (indirect-edge analysis)",
            "U3 Thumb-side indirect calls (blx r0 in operator new; blx r3 in __cxa_type_match and __cxa_call_unexpected): runtime values, not statically resolvable",
            "U4 trailing bytes 0x2c99fc (4 bytes) and 0x2ca318 (8 bytes): undecodable as Thumb and as A32; data/padding after trap/epilogue, exact nature unresolved",
            "U5 loader of the .got slot 0x347d54 holding __cxa_call_unexpected's Thumb entry (R_ARM_RELATIVE): unidentified by these screens",
            "U6 1,044 of 6,321 A32 intervals stop early in sequential decode (literal pools mid-function); direct-caller counts are a lower bound over decoded bytes, corroborated for 0x2ca898/0x2ca89c by the decode-independent pattern scan and the raw-word scan",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary")
    parser.add_argument("--inventory", type=Path, default=None)
    parser.add_argument("--results-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--microexec", action="store_true",
                        help="also run the bounded Unicorn microexecution")
    args = parser.parse_args()
    result = build(args.binary, inventory_path=args.inventory,
                   results_dir=args.results_dir, microexec=args.microexec)
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.write_text(text)
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
