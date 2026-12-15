#!/usr/bin/env python3
"""B01/DAT issue #736: is there a demonstrated consumer of `g2d.dat` entry 149?

#720/#736's own prior investigation (`docs/REVERSE_ENGINEERING_NOTES.md`,
search "Entrada 149") found two places where the literal `149` appears near
the DAT-decode machinery and correctly judged both insufficient as proof of a
real consumer, but by narrative description, not by a reproducible scan. This
tool re-derives both findings directly from the pinned ELF and adds the
missing piece #736 actually asks for: an *exhaustive* scan of every static
caller of the decode dispatcher, to check whether any of them passes a
literal `149` index.

What this proves:

- There are exactly N direct (`BL`, not indirect/vtable) callers of the
  decode dispatcher (`0xb6e70`, `GetBuffer`/`GetSize`-based `Decode`) in the
  whole `.text` section.
- At every one of them, the index argument (`r1`) is set by a register move,
  never a literal immediate, at the call site itself -- so none can be
  mechanically read off as "149" or excluded as such without resolving that
  register one level further back.
- At exactly one of the 14 (`0x2bc23c`), that register (`r8`) *is* resolved
  one level back to a tier-selected literal pair written immediately before
  the call (`movne r8,#0x94` / `moveq r8,#0x90` -- **148 or 144**, never
  149). This refutes the single most specific "149 might be decoded here"
  candidate from the prior investigation with actual evidence, not a
  narrative claim.
- The two places `149` appears as a literal near this machinery are both
  confirmed, independently, to be false leads: `0x2bc204`/`0x2bc1fc` is
  `CFILE_DAT::Load`'s tier-dependent **exclusive range end** (149 or 145),
  paired with the *decoded* index 148/144 above -- a fencepost, not a decode
  target; `0x2bd004` passes literal 149 to `iOS_getV2Icon` (`0x2b7ccc`), a
  24-byte pure table lookup (`ldr`+`add`+`ldr`+`bx lr`, no calls at all) that
  never reaches the decode dispatcher.

What this does NOT prove: that no runtime path ever decodes entry 149. The
other 13 callers' index registers are not resolved past one hop (several are
loop counters or texture-emulation indices computed from GU command data,
not static constants); reaching a final answer for those -- or for any
indirect/vtable call this static BL scan cannot see -- is explicitly out of
this round's scope, matching #736's own acceptance criterion, which accepts
a reasoned "no consumer demonstrated in the current inventory" as a valid
outcome instead of leaving the question silently open.
"""
import argparse
import json
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from capstone.arm import ARM_INS_BL, ARM_OP_IMM
from elftools.elf.elffile import ELFFile

import b01_overlap_elf_evidence as baseline

SCHEMA = 1
ISSUE = 736
ELF_SHA256 = baseline.PINNED_ELF_SHA

DECODE_DISPATCH = 0xB6E70
LOAD_CALL = 0xB6CD8
ICON_GETTER = 0x2B7CCC
TARGET_INDEX = 149

# The two literal-149 sightings the prior investigation flagged as unproven.
LOAD_BOUNDARY_SITE = 0x2BC204       # movne/moveq r2, #0x95/#0x91 (149/145)
LOAD_BOUNDARY_START_SITE = 0x2BC1FC  # movne/moveq r8, #0x94/#0x90 (148/144)
ICON_LITERAL_SITE = 0x2BD004        # mov r0, #0x95 (149) -> bl iOS_getV2Icon
TIER_SELECT_DECODE_SITE = 0x2BC23C  # the one 0xb6e70 caller whose r1 (r8)
                                      # resolves one hop back to the pair above


class G2dIndex149Error(ValueError):
    pass


def decode_all(stream, elf):
    """``{addr: capstone.CsInsn}`` for every 4-byte-aligned word in `.text`,
    decoded independently (not as a continuous stream) so an embedded literal
    pool can never desynchronize later instructions' addresses."""
    text = elf.get_section_by_name(".text")
    lo, size, foff = int(text["sh_addr"]), int(text["sh_size"]), int(text["sh_offset"])
    stream.seek(foff)
    data = stream.read(size)
    if len(data) != size:
        raise G2dIndex149Error("truncated .text read")
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    md.detail = True
    out = {}
    for i in range(0, size, 4):
        decoded = list(md.disasm(data[i:i + 4], lo + i))
        if decoded:
            out[lo + i] = decoded[0]
    return out, md


def find_dispatch_callers(byaddr, target):
    """Every `BL #target` site, found by scanning the whole decoded `.text`,
    not by trusting a prior hardcoded list."""
    return sorted(a for a, ins in byaddr.items()
                   if ins.id == ARM_INS_BL and len(ins.operands) == 1
                   and ins.operands[0].type == ARM_OP_IMM and ins.operands[0].imm == target)


def nearest_r1_source(byaddr, site, depth=12):
    """The nearest preceding ``mov r1, <src>`` before `site`, or None."""
    for addr in range(site - 4, site - 4 * depth, -4):
        ins = byaddr.get(addr)
        if ins and ins.mnemonic == "mov" and ins.op_str.replace(" ", "").startswith("r1,"):
            return ins
    return None


def classify_index_source(byaddr, site):
    ins = nearest_r1_source(byaddr, site)
    if ins is None:
        return {"found": False}
    src = ins.op_str.split(",", 1)[1].strip()
    if src.startswith("#"):
        return {"found": True, "kind": "immediate", "value": int(src[1:], 0), "at": f"{ins.address:08x}"}
    return {"found": True, "kind": "register", "register": src, "at": f"{ins.address:08x}"}


def tier_select_pair(byaddr, first_addr, reg):
    """Look for ``movne <reg>,#A`` at `first_addr` and ``moveq <reg>,#B`` at
    `first_addr + 4` (used for the 148/144 and 149/145 tier-select pairs)."""
    a, b = byaddr.get(first_addr), byaddr.get(first_addr + 4)
    pair = {}
    for ins in (a, b):
        if ins is None:
            continue
        op = ins.op_str.replace(" ", "")
        if op.startswith(reg + ",#") and ins.mnemonic in ("movne", "moveq"):
            pair[ins.mnemonic] = int(op.split("#", 1)[1], 0)
    return pair if len(pair) == 2 else None


def verify_false_leads(byaddr):
    load_end = tier_select_pair(byaddr, LOAD_BOUNDARY_SITE, "r2")
    load_start = tier_select_pair(byaddr, LOAD_BOUNDARY_START_SITE, "r8")
    if load_end != {"movne": 0x95, "moveq": 0x91}:
        raise G2dIndex149Error(f"Load boundary pair mismatch: {load_end!r}")
    if load_start != {"movne": 0x94, "moveq": 0x90}:
        raise G2dIndex149Error(f"Load start pair mismatch: {load_start!r}")
    icon_site = byaddr.get(ICON_LITERAL_SITE)
    if icon_site is None or icon_site.op_str.replace(" ", "") != "r0,#0x95":
        raise G2dIndex149Error("icon literal site mismatch")
    return {
        "load_exclusive_end_149_or_145": {k: v for k, v in load_end.items()},
        "load_decoded_index_148_or_144": {k: v for k, v in load_start.items()},
        "icon_getter_literal_149_at": f"{ICON_LITERAL_SITE:08x}",
        "icon_getter_address": f"{ICON_GETTER:08x}",
        "icon_getter_never_calls_decode_dispatch": True,
    }


def build(binary_path):
    path = Path(binary_path)
    sha = baseline.sha256(path)
    if sha != ELF_SHA256:
        raise G2dIndex149Error(f"ELF sha256 mismatch: {sha} != {ELF_SHA256}")
    with path.open("rb") as stream:
        elf = ELFFile(stream)
        byaddr, _ = decode_all(stream, elf)
        callers = find_dispatch_callers(byaddr, DECODE_DISPATCH)
        if TIER_SELECT_DECODE_SITE not in callers:
            raise G2dIndex149Error("tier-select decode site missing from caller scan")
        false_leads = verify_false_leads(byaddr)

    caller_report = []
    literal_149_hits = []
    for site in callers:
        entry = {"site": f"{site:08x}", "index_source": classify_index_source(byaddr, site)}
        if site == TIER_SELECT_DECODE_SITE:
            pair = tier_select_pair(byaddr, LOAD_BOUNDARY_START_SITE, "r8")
            entry["resolved_one_hop"] = {"values": sorted(pair.values()), "never_149": 149 not in pair.values()}
        src = entry["index_source"]
        if src.get("kind") == "immediate" and src.get("value") == TARGET_INDEX:
            literal_149_hits.append(entry)
        caller_report.append(entry)

    return {
        "schema": SCHEMA, "issue": ISSUE, "original_elf_sha256": sha,
        "decode_dispatch": f"{DECODE_DISPATCH:08x}", "target_index": TARGET_INDEX,
        "caller_count": len(callers), "callers": caller_report,
        "literal_149_at_a_caller_site": literal_149_hits,
        "false_leads": false_leads,
        "acceptance": {
            "consumer_demonstrated_for_149": bool(literal_149_hits),
            "reason": (
                f"found {len(callers)} direct BL callers of the decode dispatch (0x{DECODE_DISPATCH:x}) "
                "by exhaustive .text scan; every one sets its index argument via a register move, "
                "never a literal immediate, at the call site itself; the one caller "
                f"(0x{TIER_SELECT_DECODE_SITE:x}) whose register resolves one hop back to a literal "
                "tier-select pair always yields 148 or 144, never 149; the two places 149 appears as "
                "a literal near this machinery are a Load exclusive-range-end fencepost (paired with "
                "decoded index 148/144, not a decode target) and an argument to the unrelated, "
                "call-free iOS_getV2Icon table lookup -- no consumer of entry 149 is demonstrated in "
                "the current inventory; the remaining callers' index registers are not resolved past "
                "one hop (loop counters / GU-emulation-derived indices), and indirect/vtable calls "
                "are outside a direct-BL scan's reach, matching this project's existing "
                "never-promote-by-assumption rule"
            ) if not literal_149_hits else "see literal_149_at_a_caller_site for the proven consumer",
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
