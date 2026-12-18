#!/usr/bin/env python3
"""Bounded direct-branch screen for the remaining #730 targets.

Check both alignments in executable ELF sections, not only declared functions.
An encoding hit is not a reachable edge: only the known local A32 branch is
independently checked as existing code. Register-derived targets are out of scope.
"""
import argparse
import json
import struct
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB
from capstone.arm import ARM_INS_B, ARM_INS_BL, ARM_INS_BLX, ARM_INS_BX, ARM_OP_IMM
from elftools.elf.elffile import ELFFile

import b01_thumb_origin_classification_730 as origin

SHF_EXECINSTR = 4
SHF_ALLOC = 2
DRSUB = 0x2ca898
SOURCE = 0x2ca89c
DADD = 0x2ca8a4
INSN = {"b": ARM_INS_B, "bl": ARM_INS_BL, "blx": ARM_INS_BLX}


def arm_imm(word, site):
    if word >> 28 != 15 and (word >> 24) & 15 == 10:
        distance = word & 0xffffff
        if distance & 0x800000:
            distance -= 0x1000000
        return (site + 8 + distance * 4) & 0xffffffff, "b"
    return origin._a32_branch_target(word, site)


def decoder(mode):
    md = Cs(CS_ARCH_ARM, mode)
    md.detail = True
    return md


def check_expected(md, data, site, kind, target):
    insn = next(md.disasm(data, site, count=1), None)
    if (insn is None or insn.size != 4 or insn.id != INSN[kind]
            or len(insn.operands) != 1 or insn.operands[0].type != ARM_OP_IMM
            or (insn.operands[0].imm & 0xffffffff) != target):
        raise ValueError(f"Independent decoder mismatch at {site:#x} for {kind}")


def scan(data, base, watched, arm=None, thumb=None):
    arm = decoder(CS_MODE_ARM) if arm is None else arm
    thumb = decoder(CS_MODE_THUMB) if thumb is None else thumb
    counts = {"a32_words": 0, "thumb_pairs": 0}
    results = {f"{t:08x}": [] for t in sorted(watched)}
    for align, mode, md in ((4, "A32", arm), (2, "Thumb", thumb)):
        for off in range((-base) % align, len(data) - 3, align):
            site = base + off
            if align == 4:
                counts["a32_words"] += 1
                target, kind = arm_imm(struct.unpack_from("<I", data, off)[0], site)
            else:
                counts["thumb_pairs"] += 1
                hw1, hw2 = struct.unpack_from("<HH", data, off)
                target, kind = origin._thumb_branch_target(hw1, hw2, site)
            if target in watched:
                check_expected(md, data[off:off + 4], site, kind, target)
                results[f"{target:08x}"].append({
                    "site": f"{site:08x}", "isa": mode, "kind": kind,
                })
    return counts, results


def build(binary):
    binary = Path(binary)
    if origin.baseline.sha256(binary) != origin.ELF_SHA256:
        raise ValueError("Original ELF SHA-256 mismatch")
    arm, thumb = decoder(CS_MODE_ARM), decoder(CS_MODE_THUMB)
    sections = []
    with binary.open("rb") as f:
        elf = ELFFile(f)
        if elf.elfclass != 32 or not elf.little_endian or elf["e_machine"] != "EM_ARM":
            raise ValueError("Expected little-endian ARM ELF32")
        for sec in elf.iter_sections():
            flags = sec["sh_flags"]
            if flags & (SHF_EXECINSTR | SHF_ALLOC) != SHF_EXECINSTR | SHF_ALLOC:
                continue
            if sec["sh_type"] == "SHT_NOBITS":
                raise ValueError("Executable section has no file bytes")
            data, base = sec.data(), sec["sh_addr"]
            counts, hits = scan(data, base, origin.WATCH_TARGETS, arm, thumb)
            sections.append({
                "name": sec.name, "start": f"{base:08x}", "bytes": len(data),
                "positions": counts, "encoding_candidates": hits,
            })
        text = elf.get_section_by_name(".text")
        data, base = text.data(), text["sh_addr"]
    prev = next(arm.disasm(data[DRSUB - 4 - base:DRSUB - base], DRSUB - 4, count=1), None)
    if prev is None or prev.id != ARM_INS_BX or prev.op_str != "lr":
        raise ValueError("Expected preceding A32 return")
    check_expected(arm, data[SOURCE - base:SOURCE + 4 - base], SOURCE, "b", DADD)
    return {
        "schema": 1, "issue": 730, "original_elf_sha256": origin.ELF_SHA256,
        "scope": "allocated executable ELF sections; A32 B/BL/BLX and Thumb BL/BLX immediate",
        "sections": sections,
        "local_a32_boundary": {"prior_return": f"{DRSUB - 4:08x}",
                               "branch_site": f"{SOURCE:08x}", "target": f"{DADD:08x}"},
        "unresolved_source": f"{SOURCE:08x}",
        "thumb_edges_modeled": False, "b01_done": False,
        "runtime_proven": False, "new_semantic_certificates": 0,
    }


def render(report):
    return json.dumps(report, indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = render(build(args.binary))
    if args.out:
        args.out.write_text(result, encoding="utf-8")
    else:
        print(result, end="")
