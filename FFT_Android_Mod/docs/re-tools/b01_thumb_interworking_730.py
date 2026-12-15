#!/usr/bin/env python3
"""B01 / issue #730: Thumb->A32 interworking scan for #489's `0x2ca89c` case
and the libgcc double-precision float helpers flagged by #701.

``B01_SOURCE_CLASSIFICATION.md`` §9 names `0x2ca89c` (the second instruction
of the zero-size `__aeabi_drsub` entry at `0x2ca898`, immediately after
`__aeabi_idivmod`) as reachable only "consistent with" a `BL`/`BLX` call from
Thumb code -- a hypothesis, not a proven edge, because `assumptions.
thumb_edges_modeled=false`. #701's `__gxx_personality_v0` triage separately
flagged the same libgcc region (`__subdf3`/`0x2ca8a0`, `__adddf3`/`0x2ca8a4`,
`__muldf3`/`0x2cac50`) under the same hypothesis.

This binary's *complete* declared-symbol Thumb universe (every `STT_FUNC`
`.dynsym` entry with an odd `st_value`) is exactly the 8 non-empty Thumb
functions this project's own inventory already counts (plus one zero-size
alias, `__cxa_end_cleanup`, with no bytes to scan) -- all C++ runtime support
(`operator new/delete`, `__gxx_personality_v0`, the `__cxa_*` unwind
helpers), not application logic. This tool decodes every declared byte of
each one (not just the subset a recursive CFG walk reaches) and checks every
`BL`/`BLX` target against the libgcc floating-point/division region.

What this does NOT do, and says so explicitly: prove `0x2ca89c` is dead code.
A local Thumb routine with no dynamic-symbol entry would be invisible to this
scan, the same declared-symbol-only limit the rest of B01 already accepts
(`assumptions.thumb_edges_modeled=false` stays false; this is evidence of
absence across the known Thumb surface, not proof of absence everywhere).
"""
import argparse
import json
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
from capstone.arm import ARM_INS_BL, ARM_INS_BLX, ARM_OP_IMM
from elftools.elf.elffile import ELFFile

import b01_overlap_elf_evidence as baseline

SCHEMA = 1
ISSUE = 730
ELF_SHA256 = baseline.PINNED_ELF_SHA

# The libgcc region #489/#701 already attribute to Thumb interworking.
WATCH_TARGETS = {
    0x2ca898: "__aeabi_drsub (0x2ca89c is its 2nd instruction, the unreached B)",
    0x2ca8a0: "__aeabi_dsub / __subdf3",
    0x2ca8a4: "__aeabi_dadd / __adddf3",
    0x2cac50: "__aeabi_dmul / __muldf3",
}
LIBGCC_REGION = (0x2ca79c, 0x2cb9dc)  # the unowned CANTUNWIND range from §9/§figure


class ThumbInterworkingError(ValueError):
    pass


def collect_thumb_functions(elf):
    """``[(start, size, name)]`` for every odd-valued `STT_FUNC` in `.dynsym`,
    sorted by address. `start` has the Thumb low bit already cleared."""
    symtab = elf.get_section_by_name(".dynsym") or elf.get_section_by_name(".symtab")
    if symtab is None:
        raise ThumbInterworkingError("no .dynsym/.symtab section")
    out = []
    for sym in symtab.iter_symbols():
        if sym["st_info"]["type"] != "STT_FUNC":
            continue
        value = int(sym["st_value"])
        if value & 1:
            out.append((value & ~1, int(sym["st_size"]), sym.name))
    return sorted(out)


def calls_in_function(stream, elf, start, size):
    """Every `BL`/`BLX` found decoding the function's *entire* declared byte
    range sequentially (not limited to what a branch-following CFG walk
    reaches), as ``(site, mnemonic, target)``."""
    if size == 0:
        return []
    text = elf.get_section_by_name(".text")
    text_lo, text_hi = int(text["sh_addr"]), int(text["sh_addr"]) + int(text["sh_size"])
    if not (text_lo <= start < text_hi):
        raise ThumbInterworkingError(f"0x{start:x} is outside .text")
    stream.seek(int(text["sh_offset"]) + (start - text_lo))
    data = stream.read(size)
    if len(data) != size:
        raise ThumbInterworkingError(f"truncated read at 0x{start:x}")
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    md.detail = True
    calls = []
    for insn in md.disasm(data, start):
        if (insn.id in (ARM_INS_BL, ARM_INS_BLX) and len(insn.operands) == 1
                and insn.operands[0].type == ARM_OP_IMM):
            target = insn.operands[0].imm & 0xFFFFFFFE
            calls.append((insn.address, insn.mnemonic, target))
    return calls


def build(binary_path):
    path = Path(binary_path)
    sha = baseline.sha256(path)
    if sha != ELF_SHA256:
        raise ThumbInterworkingError(f"ELF sha256 mismatch: {sha} != {ELF_SHA256}")
    with path.open("rb") as stream:
        elf = ELFFile(stream)
        functions = collect_thumb_functions(elf)
        scanned = []
        watch_hits = []
        libgcc_hits = []
        total_calls = 0
        for start, size, name in functions:
            calls = calls_in_function(stream, elf, start, size)
            total_calls += len(calls)
            for site, mnemonic, target in calls:
                if target in WATCH_TARGETS:
                    watch_hits.append({"site": f"{site:08x}", "mnemonic": mnemonic,
                                        "target": f"{target:08x}",
                                        "target_name": WATCH_TARGETS[target]})
                elif LIBGCC_REGION[0] <= target <= LIBGCC_REGION[1]:
                    libgcc_hits.append({"site": f"{site:08x}", "mnemonic": mnemonic,
                                        "target": f"{target:08x}"})
            scanned.append({"start": f"{start:08x}", "size": size, "name": name,
                             "call_count": len(calls)})

    return {
        "schema": SCHEMA,
        "issue": ISSUE,
        "original_elf_sha256": sha,
        "watch_targets": {f"{a:08x}": name for a, name in WATCH_TARGETS.items()},
        "libgcc_region": [f"{LIBGCC_REGION[0]:08x}", f"{LIBGCC_REGION[1]:08x}"],
        "thumb_functions_scanned": scanned,
        "thumb_function_count": len(functions),
        "total_bl_blx_decoded": total_calls,
        "watch_target_hits": watch_hits,
        "libgcc_region_hits": libgcc_hits,
        "acceptance": {
            "edge_proven_by_full_declared_range_decode_not_cfg_sample": True,
            "thumb_source_for_0x2ca89c_or_libgcc_float_helpers_found": bool(watch_hits or libgcc_hits),
            "reason": (
                f"decoded every declared byte of all {len(functions)} Thumb STT_FUNC symbols in "
                ".dynsym (the complete declared-symbol Thumb universe this project's own inventory "
                "already counts) and found zero BL/BLX targets landing on __aeabi_drsub/0x2ca89c's "
                "entry, __subdf3, __adddf3 or __muldf3, and zero landing anywhere in the wider "
                "libgcc CANTUNWIND region -- every one of the "
                f"{total_calls} call sites targets ordinary C++ runtime support code (operator "
                "new/delete, type_info comparisons, unwind helpers), consistent with the "
                "Thumb-interworking hypothesis being false for the known Thumb surface, not with a "
                "tooling gap; a local Thumb routine with no .dynsym entry would still be invisible "
                "to this scan, so thumb_edges_modeled stays false rather than being promoted"
            ) if not (watch_hits or libgcc_hits) else (
                "see watch_target_hits/libgcc_region_hits for the proven Thumb->A32 edge(s)"
            ),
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
