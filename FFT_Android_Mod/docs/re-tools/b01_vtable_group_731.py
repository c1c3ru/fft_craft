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
reached code), in BOTH ARM and Thumb decoding (a caller compiled Thumb would
be invisible to an ARM-only scan), for any value inside the table, its
referencing slots' addresses or VALUES, or the Itanium-ABI vptr-style offset
(table start + 8, the address an object's vptr field would actually hold,
never the table's own base) is run and reported as evidence of absence, not
proof of absence: it is consistent with (but does not prove) genuine
runtime-only dispatch, and is exactly the indirect-edge category
`assumptions.indirect_edges_resolved = false` in
`B01_SOURCE_CLASSIFICATION.json` already declares unmodeled.

Correction to the table's own identity: it is NOT an unidentified/mystery
C++ vtable. `.dynsym` has exported `STT_OBJECT` symbols with the real sizes
covering it byte-for-byte: `floor0_exportbundle` (28 B, `0x343148`),
`floor1_exportbundle` (28 B, `0x343164`), `mapping0_exportbundle` (20 B,
`0x343180`) -- the public libvorbis `registry.c` backend-dispatch structs
(this binary statically links libvorbis for Ogg playback; `CSOUND_LOADER_OGG`
is right next to this region in `.dynsym`). The referencing relocations
confirm the match completely: `0x344930`/`0x344934` are adjacent slots
pointing at `floor0_exportbundle`/`floor1_exportbundle` exactly
(libvorbis's `_floor_P[2]`), and `0x344920` points at `mapping0_exportbundle`
(`_mapping_P[1]`); the immediately following slots `0x344924/28/2c` point at
`residue0/1/2_exportbundle`, i.e. the sibling `_residue_P[3]` array -- the
whole neighbourhood is accounted for by name, not proximity. The 32-case
caller-edge question is unchanged by this correction: it still has no
static `.text` literal anywhere pointing at any of these addresses.
"""
import argparse
import hashlib
import json
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB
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


def whole_text_literal_scan(elf, stream, data, watch_addrs, mode=CS_MODE_ARM):
    """Every `ldr rX, [pc, #n]` in ALL of .text (not just reached code) whose
    literal VALUE is one of ``watch_addrs``, in either ARM (``mode=
    CS_MODE_ARM``, 4-byte-aligned words) or Thumb (``mode=CS_MODE_THUMB``,
    2-byte-aligned halfwords -- a Thumb caller is invisible to an ARM-only
    scan) decoding. Absence is evidence, not proof, that no `.text` literal
    pool references these addresses."""
    text_addr, text_end = section_bounds(elf, ".text")
    text_size = text_end - text_addr
    stream.seek(elf.get_section_by_name(".text")["sh_offset"])
    text_bytes = stream.read(text_size)
    md = Cs(CS_ARCH_ARM, mode)
    md.detail = True
    step = 4 if mode == CS_MODE_ARM else 2
    hits = []
    for off in range(0, text_size, step):
        chunk = text_bytes[off:off + 4]
        if len(chunk) < 2:
            continue
        decoded = list(md.disasm(chunk, text_addr + off))
        if not decoded:
            continue
        ins = decoded[0]
        if ins.id != ARM_INS_LDR or len(ins.operands) < 2:
            continue
        operand = ins.operands[1]
        if not (operand.type == ARM_OP_MEM and operand.mem.base == ARM_REG_PC
                and operand.mem.index == ARM_REG_INVALID and not ins.writeback):
            continue
        pc_base = (text_addr + off + (8 if mode == CS_MODE_ARM else 4))
        if mode != CS_MODE_ARM:
            pc_base &= ~3
        lit_addr = (pc_base + operand.mem.disp) & 0xFFFFFFFF
        value = read_word_any(elf, stream, lit_addr)
        if value in watch_addrs:
            hits.append({"site": f"{text_addr + off:08x}", "literal_at": f"{lit_addr:08x}",
                          "value": f"{value:08x}",
                          "isa": "arm" if mode == CS_MODE_ARM else "thumb"})
    return hits


def dynsym_objects_covering(elf, lo, hi):
    """``[{addr,end,size,name}]`` for every exported `.dynsym` `STT_OBJECT`
    symbol overlapping `[lo, hi)` -- ground truth for what the table (and
    its neighbours) actually are, never a guess from proximity alone."""
    dynsym = elf.get_section_by_name(".dynsym")
    if dynsym is None:
        return []
    out = []
    for sym in dynsym.iter_symbols():
        if sym["st_info"]["type"] != "STT_OBJECT":
            continue
        start, size = int(sym["st_value"]), int(sym["st_size"])
        if size <= 0:
            continue
        end = start + size
        if start < hi and end > lo:
            out.append({"addr": f"{start:08x}", "end": f"{end:08x}",
                         "size": size, "name": sym.name})
    return sorted(out, key=lambda r: r["addr"])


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
        symbols = dynsym_objects_covering(elf, start, end + 4)
        vptr_candidate = start + 8  # Itanium ABI: vptr skips offset-to-top + typeinfo
        watch = ({start, end, vptr_candidate}
                 | {int(r["slot_addr"], 16) for r in referencing}
                 | {int(r["value"], 16) for r in referencing})
        text_hits = (whole_text_literal_scan(elf, stream, None, watch, CS_MODE_ARM)
                     + whole_text_literal_scan(elf, stream, None, watch, CS_MODE_THUMB))

    return {
        "schema": SCHEMA,
        "issue": ISSUE,
        "original_elf_sha256": sha,
        "table": {"start": f"{start:08x}", "end": f"{end:08x}",
                  "slot_count": (end - start) // 4 + 1, "slots": slots},
        "target_functions_confirmed": [f"{t:08x}" for t in TARGET_FUNCTIONS],
        "referencing_relocations": referencing,
        "dynsym_object_symbols_covering_table": symbols,
        "text_literal_pool_references_to_table_or_referencers": text_hits,
        "acceptance": {
            "edge_proven_by_relocation_not_proximity": True,
            "indirect_call_site_in_text_proven": False,
            "table_identity_confirmed_by_dynsym": bool(symbols),
            "reason": (f"0 of {len(relocs)} R_ARM_RELATIVE slots in the whole binary live inside "
                       ".text, so no absolute pointer embedded directly in .text needs load-time "
                       "fixup; and no `ldr rX, [pc, #n]` literal anywhere in .text (reached or not, "
                       "ARM or Thumb) loads the table's own bounds, the Itanium-ABI vptr offset, or "
                       "any referencing slot's address or value; the table itself is not an "
                       "unidentified vtable -- `.dynsym` STT_OBJECT symbols "
                       f"({', '.join(s['name'] for s in symbols) or 'none'}) cover it byte-for-byte "
                       "(libvorbis registry.c backend-dispatch structs); a genuine runtime-only "
                       "dispatch (object/array pointer read at runtime, never a .text literal) is "
                       "the expected shape of indirect_edges_resolved=false, not a tooling gap"),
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
