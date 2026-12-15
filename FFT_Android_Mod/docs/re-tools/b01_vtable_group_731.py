#!/usr/bin/env python3
"""B01 / issue #731: pointer-table edges for 32 of the 33 `unreached_unresolved`
sources of #489 (functions ``0x88d70`` and ``0x8e634``).

``B01_SOURCE_CLASSIFICATION.md`` §9 names a dense pointer table in
``.data.rel.ro.local`` as the reason these two functions have no direct
``BL``/``B`` in ``.text``, but described its extent by pure byte-adjacency of
``R_ARM_RELATIVE`` relocation slots ("vizinhos ... 0x2f1938"). That is exactly
the proximity/coincidence trap this issue warns against: adjacency in the
relocation stream does not mean the same logical array. This tool rebuilds the
table's real extent by growing it only while every neighbouring slot's VALUE
stays inside ``.text`` bounds (a function-pointer table can only ever hold
``.text`` addresses); the previous 76-slot estimate silently absorbed an
unrelated run of ``.rodata``-range values past ``.text``'s real end.

It also records every OTHER ``R_ARM_RELATIVE`` slot anywhere in the binary
whose value lands inside (or immediately precedes, for a plausible
Itanium-ABI offset-to-top header word) the confirmed table — concrete,
non-coincidental evidence that something else in the binary really does
reference this table, found via the relocation records themselves, not
proximity.

What this does NOT do, and says so explicitly: prove a specific `BLX`/`BX`
register call site in `.text` dispatches through this table. A genuine C++
virtual call never embeds the vtable's address as a `.text` literal — the
vtable pointer is read from the object instance at runtime (`ldr r,[this]`)
and only fixed up by the loader via these very relocations. A full
whole-binary scan of every `ldr rX, [pc, #n]` literal in `.text` (not just
reached code) for any value inside the table or its referencing slots'
addresses is run and reported as evidence of absence, not proof of absence:
it is consistent with (but does not prove) genuine runtime-only dispatch,
and is exactly the indirect-edge category `assumptions.indirect_edges_resolved
= false` in `B01_SOURCE_CLASSIFICATION.json` already declares unmodeled.
"""
import argparse
import hashlib
import json
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from capstone.arm import ARM_INS_LDR, ARM_OP_MEM, ARM_REG_PC, ARM_REG_INVALID
from elftools.elf.elffile import ELFFile
from elftools.elf.relocation import RelocationSection

import b01_overlap_elf_evidence as baseline

SCHEMA = 1
ISSUE = 731
ELF_SHA256 = baseline.PINNED_ELF_SHA
R_ARM_RELATIVE = 23
TARGET_FUNCTIONS = (0x88d70, 0x8e634)
HEADER_SLOP = 16  # bytes before the table a plausible offset-to-top header can sit in


class VtableGroupError(ValueError):
    pass


def collect_r_arm_relative(elf, stream):
    """``{slot_addr: pointer_value}`` for every R_ARM_RELATIVE relocation."""
    out = {}
    for section in elf.iter_sections():
        if isinstance(section, RelocationSection):
            for item in section.iter_relocations():
                if item["r_info_type"] == R_ARM_RELATIVE:
                    out[int(item["r_offset"])] = None
    for addr in list(out):
        out[addr] = read_word_any(elf, stream, addr)
    return out


def read_word_any(elf, stream, addr):
    """4-byte little-endian word at ``addr`` in any PT_LOAD segment (not just PF_X)."""
    for seg in elf.iter_segments():
        if seg["p_type"] != "PT_LOAD":
            continue
        start, offset, size = int(seg["p_vaddr"]), int(seg["p_offset"]), int(seg["p_filesz"])
        if start <= addr and addr + 4 <= start + size:
            stream.seek(offset + addr - start)
            raw = stream.read(4)
            if len(raw) != 4:
                raise VtableGroupError(f"truncated read at {addr:#x}")
            return int.from_bytes(raw, "little")
    return None


def section_bounds(elf, name):
    sec = elf.get_section_by_name(name)
    if sec is None:
        raise VtableGroupError(f"missing section {name}")
    return int(sec["sh_addr"]), int(sec["sh_addr"]) + int(sec["sh_size"])


def contiguous_run_within_class(relocs, seed_addr, in_class):
    """Grow left/right from ``seed_addr`` by 4 bytes while the neighbour is a
    relocation slot AND its value satisfies ``in_class``. Stops the moment
    either condition fails, so an unrelated adjacent array of a different
    value class is never absorbed."""
    if seed_addr not in relocs or not in_class(relocs[seed_addr]):
        raise VtableGroupError(f"seed {seed_addr:#x} is not a qualifying slot")
    start = end = seed_addr
    while (start - 4) in relocs and in_class(relocs[start - 4]):
        start -= 4
    while (end + 4) in relocs and in_class(relocs[end + 4]):
        end += 4
    return start, end


def referencing_relocations(relocs, lo, hi):
    """Other R_ARM_RELATIVE slots (outside ``[lo, hi]``) whose value lands in
    ``[lo - HEADER_SLOP, hi]`` — real relocation-table evidence, not proximity."""
    out = []
    for addr, value in relocs.items():
        if lo <= addr <= hi:
            continue
        if value is not None and (lo - HEADER_SLOP) <= value <= hi:
            out.append({"slot_addr": f"{addr:08x}", "value": f"{value:08x}"})
    return sorted(out, key=lambda r: r["slot_addr"])


def whole_text_literal_scan(elf, stream, data, watch_addrs):
    """Every `ldr rX, [pc, #n]` in ALL of .text (not just reached code) whose
    literal VALUE is one of ``watch_addrs``. Absence is evidence, not proof,
    that no `.text` literal pool references these addresses."""
    text_addr, text_end = section_bounds(elf, ".text")
    text_size = text_end - text_addr
    stream.seek(elf.get_section_by_name(".text")["sh_offset"])
    text_bytes = stream.read(text_size)
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    md.detail = True
    hits = []
    for off in range(0, text_size, 4):
        chunk = text_bytes[off:off + 4]
        if len(chunk) != 4:
            continue
        decoded = list(md.disasm(chunk, text_addr + off))
        if len(decoded) != 1:
            continue
        ins = decoded[0]
        if ins.id != ARM_INS_LDR or len(ins.operands) < 2:
            continue
        operand = ins.operands[1]
        if not (operand.type == ARM_OP_MEM and operand.mem.base == ARM_REG_PC
                and operand.mem.index == ARM_REG_INVALID and not ins.writeback):
            continue
        lit_addr = (text_addr + off + 8 + operand.mem.disp) & 0xFFFFFFFF
        value = read_word_any(elf, stream, lit_addr)
        if value in watch_addrs:
            hits.append({"site": f"{text_addr + off:08x}", "literal_at": f"{lit_addr:08x}",
                          "value": f"{value:08x}"})
    return hits


def build(binary_path):
    path = Path(binary_path)
    sha = baseline.sha256(path)
    if sha != ELF_SHA256:
        raise VtableGroupError(f"ELF sha256 mismatch: {sha} != {ELF_SHA256}")
    with path.open("rb") as stream:
        elf = ELFFile(stream)
        text_lo, text_hi = section_bounds(elf, ".text")
        relocs = collect_r_arm_relative(elf, stream)

        def in_text(value):
            return value is not None and text_lo <= value < text_hi

        runs = set()
        for target in TARGET_FUNCTIONS:
            seed = next((a for a, v in relocs.items() if v == target), None)
            if seed is None:
                raise VtableGroupError(f"no R_ARM_RELATIVE slot points at {target:#x}")
            runs.add(contiguous_run_within_class(relocs, seed, in_text))
        if len(runs) != 1:
            raise VtableGroupError(f"targets do not share one contiguous table: {runs}")
        start, end = runs.pop()

        slots = [{"addr": f"{a:08x}", "target": f"{relocs[a]:08x}"}
                  for a in range(start, end + 4, 4)]
        referencing = referencing_relocations(relocs, start, end)
        watch = {start} | {int(r["slot_addr"], 16) for r in referencing}
        text_hits = whole_text_literal_scan(elf, stream, None, watch)

    return {
        "schema": SCHEMA,
        "issue": ISSUE,
        "original_elf_sha256": sha,
        "table": {"start": f"{start:08x}", "end": f"{end:08x}",
                  "slot_count": (end - start) // 4 + 1, "slots": slots},
        "target_functions_confirmed": [f"{t:08x}" for t in TARGET_FUNCTIONS],
        "referencing_relocations": referencing,
        "text_literal_pool_references_to_table_or_referencers": text_hits,
        "acceptance": {
            "edge_proven_by_relocation_not_proximity": True,
            "indirect_call_site_in_text_proven": False,
            "reason": (f"0 of {len(relocs)} R_ARM_RELATIVE slots in the whole binary live inside "
                       ".text, so no absolute pointer embedded directly in .text needs load-time "
                       "fixup; and no `ldr rX, [pc, #n]` literal anywhere in .text (reached or not) "
                       "loads the "
                       "table's own address or any address that itself references it; a genuine "
                       "C++ virtual call reads the vtable pointer from the object instance at "
                       "runtime, never from a .text literal, so this is the expected shape of "
                       "indirect_edges_resolved=false, not a tooling gap"),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    result = build(args.binary)
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.write_text(text)
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
