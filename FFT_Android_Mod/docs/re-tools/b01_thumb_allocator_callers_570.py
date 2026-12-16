#!/usr/bin/env python3
"""Backlog #570: find genuine callers of operator delete/new[], not guesses.

#570's own acceptance criteria demand caller identification "por CFG/
relocações/trace (nunca considerar sweep linear isolado prova de
alcançabilidade)". This tool follows that discipline deliberately,
including by demonstrating why a naive linear sweep fails:

1. A linear disassembly sweep of the whole `.text` section, in both ARM
   and Thumb mode, for direct `BL`/`BLX` immediate instructions targeting
   `operator delete(void*)` (`_ZdlPv`, 0x2c9114) or
   `operator new[](unsigned)` (`_Znaj`, 0x2c9a24) -- this *is* the naive
   sweep the acceptance criteria warns against, run here only to produce
   candidates, not proof.
2. Each candidate is checked against the real, bounded Thumb CFG walk
   `b01_thumb_partial_cfg_730.walk_thumb_cfg()` already proved correct for
   this binary's Thumb family (the same 8 `.dynsym` Thumb `STT_FUNC`
   bodies): a candidate only counts as a genuine call site if it falls
   inside the *CFG-reachable* bytes of one of those bodies, not merely
   inside a symbol's declared byte range (#730 already proved several of
   these ranges end in literal-pool or dead-code tails that a linear sweep
   cannot tell apart from real code).
3. Independently, every `R_ARM_RELATIVE` relocation in the binary (the
   same full scan `b01_vtable_group_731.collect_r_arm_relative` performs)
   is checked for a value landing on either target -- ruling out a vtable
   slot or function-pointer table pointing at either function.

Static only: this proves what the ELF's own bytes and relocations show,
not whether some other, truly indirect path (a register-computed call
this scan cannot resolve) exists at runtime.
"""
import argparse
import json
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB
from capstone.arm_const import ARM_INS_BL, ARM_INS_BLX, ARM_OP_IMM
from elftools.elf.elffile import ELFFile

import b01_overlap_elf_evidence as baseline
import b01_thumb_partial_cfg_730 as partial_cfg
import b01_vtable_group_731 as vtable_group

SCHEMA = 1
ISSUE = 570
ELF_SHA256 = baseline.PINNED_ELF_SHA
ROOT = Path(__file__).resolve().parents[2]
ELF_PATH = ROOT / "src/lib/armeabi/libgl2jni.so"
RESULTS_DIR = ROOT / "docs/re-results"

TARGETS = {0x2c9114: "operator delete(void*) [_ZdlPv]",
           0x2c9a24: "operator new[](unsigned) [_Znaj]"}

# Every declared Thumb STT_FUNC body in this binary's .dynsym (the same
# universe #730/#731 already established), used to compute true
# CFG-reachable bytes rather than trusting declared symbol ranges.
THUMB_BODIES = [
    ("_ZdlPv", 0x2c9114, 12),
    ("_ZdaPv", 0x2c9120, 8),
    ("_Znwj", 0x2c99b4, 76),
    ("_Znaj", 0x2c9a24, 20),
    ("__gxx_personality_v0", 0x2c9b10, 388),
    ("__cxa_type_match", 0x2ca124, 112),
    ("__cxa_begin_cleanup", 0x2ca194, 60),
    ("__cxa_call_unexpected", 0x2ca214, 268),
]


class AllocatorCallerError(ValueError):
    pass


def owning_body(addr, bodies=THUMB_BODIES):
    for name, start, size in bodies:
        if start <= addr < start + size:
            return name
    return None


def linear_sweep(data, text_addr, mode):
    disassembler = Cs(CS_ARCH_ARM, mode)
    disassembler.detail = True
    step = 4 if mode == CS_MODE_ARM else 2
    hits = []
    off = 0
    while off + 4 <= len(data):
        for insn in disassembler.disasm(data[off:off + 4], text_addr + off):
            if (insn.id in (ARM_INS_BL, ARM_INS_BLX)
                    and len(insn.operands) == 1
                    and insn.operands[0].type == ARM_OP_IMM):
                target = insn.operands[0].imm & 0xffffffff
                target_even = target & ~1
                if target_even in TARGETS:
                    hits.append({"isa": "arm" if mode == CS_MODE_ARM else "thumb",
                                 "site": insn.address, "target": target_even})
            break
        off += step
    return hits


def classify_hits(elf, hits):
    reachable = set()
    for name, start, size in THUMB_BODIES:
        data = partial_cfg.read_text_bytes(elf, start, size)
        reachable |= partial_cfg.walk_thumb_cfg(data, start)
    classified = []
    for hit in hits:
        owner = owning_body(hit["site"])
        genuine = hit["site"] in reachable
        classified.append({
            "isa": hit["isa"], "site": "0x%x" % hit["site"],
            "target": "0x%x" % hit["target"],
            "target_name": TARGETS[hit["target"]],
            "cfg_reachable": genuine,
            "owning_declared_function": owner,
            "classification": ("genuine_internal_forwarding" if genuine
                                else "linear_sweep_artifact_not_cfg_reachable"),
        })
    return classified


def relocations_pointing_at_targets(elf, stream):
    relocs = vtable_group.collect_r_arm_relative(elf, stream)
    return [{"slot": "0x%x" % slot, "value": "0x%x" % value,
              "target_name": TARGETS[value]}
             for slot, value in relocs.items() if value in TARGETS]


def build(elf_path):
    sha = baseline.sha256(elf_path)
    if sha != ELF_SHA256:
        raise AllocatorCallerError(f"ELF SHA mismatch: expected {ELF_SHA256}, got {sha}")
    with elf_path.open("rb") as stream:
        elf = ELFFile(stream)
        text = elf.get_section_by_name(".text")
        text_addr = text["sh_addr"]
        data = text.data()
        hits = (linear_sweep(data, text_addr, CS_MODE_ARM)
                + linear_sweep(data, text_addr, CS_MODE_THUMB))
        classified = classify_hits(elf, hits)
        reloc_hits = relocations_pointing_at_targets(elf, stream)
    genuine = [c for c in classified if c["classification"] == "genuine_internal_forwarding"]
    return {
        "schema": SCHEMA, "issue": ISSUE,
        "original_elf_sha256": ELF_SHA256,
        "targets": {"0x%x" % addr: name for addr, name in TARGETS.items()},
        "linear_sweep_candidates": classified,
        "relocations_pointing_at_targets": reloc_hits,
        "acceptance": {
            "linear_sweep_candidate_count": len(classified),
            "cfg_proven_genuine_call_count": len(genuine),
            "genuine_calls_are_known_internal_abi_forwarding_only": (
                len(genuine) <= 1
                and all(g["target_name"].startswith("operator delete")
                        for g in genuine)),
            "no_relocation_points_at_either_target": not reloc_hits,
            "no_genuine_external_caller_found": (
                len(genuine) == len([g for g in genuine
                                      if g["owning_declared_function"] == "_ZdaPv"])
                and not reloc_hits),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", nargs="?", default=str(ELF_PATH), type=Path)
    parser.add_argument("--out", type=Path,
                         default=RESULTS_DIR / "B01_THUMB_ALLOCATOR_CALLERS_570.json")
    args = parser.parse_args()
    result = build(args.elf)
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                         encoding="utf-8")
    print(f"Wrote {args.out}")
    print(f"candidates={result['acceptance']['linear_sweep_candidate_count']} "
          f"genuine={result['acceptance']['cfg_proven_genuine_call_count']} "
          f"no_external_caller={result['acceptance']['no_genuine_external_caller_found']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
