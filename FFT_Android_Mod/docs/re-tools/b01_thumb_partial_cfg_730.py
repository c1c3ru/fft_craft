#!/usr/bin/env python3
"""Backlog #730: classify the 6 `thumb_trailing_bytes_or_partial_cfg` tails.

#701 left 8 Thumb `needs_review` checkpoints. Two (`_ZdlPv`, `_ZdaPv`) are
`thumb_requires_call_and_return_review`: `structural_v3.inspect_thumb()`
already walks 100% of their declared bytes, and is simply never allowed to
auto-approve Thumb -- that is a policy choice, not a coverage gap, so they
are out of this tool's scope.

The other 6 (`_Znwj`, `_Znaj`, `__gxx_personality_v0`, `__cxa_type_match`,
`__cxa_begin_cleanup`, `__cxa_call_unexpected`) are
`thumb_trailing_bytes_or_partial_cfg`: `inspect_thumb()`'s bounded CFG walk
does not visit every declared byte. #730's own prior comment named the
untested hypothesis for *why*: "provavelmente tamanho de símbolo
superestimado incluindo padding/wrapper adjacente, não código escondido --
mas isso não foi verificado caso a caso."

This tool verifies it, address by address, for each of the 6:

1. Re-walks the same bounded CFG `inspect_thumb()` uses (mirrored here
   because that function only returns a byte *count*, not the visited
   address set) to get the exact unvisited ("gap") byte range.
2. Independently resolves every PC-relative `ldr rX, [pc, #n]` literal
   inside the function's own declared bytes to its absolute word address
   (Thumb PC base = `(insn_addr + 4) & ~3`), with no reference to the gap.
3. Classifies the gap:
   - `literal_pool_tail`: the gap is [an optional <=2-byte alignment pad]
     followed by exactly the literal-pool words from step 2, with nothing
     left over. This is ordinary PIC codegen (GOT-relative constants for
     the `add rX, pc` idiom seen in each of these functions), not hidden
     logic and not an oversized symbol.
   - `decodable_code_no_entry_edge`: the gap decodes cleanly as Thumb
     instructions end-to-end, overlaps no literal-pool word, but has no
     CFG edge into it from the function's own reachable code. Reported as
     dead/unreached code, not promoted, not explained away.
   - `unclassified`: neither holds; reported, not guessed at.
4. Separately and unconditionally, confirms no other `.dynsym` `STT_FUNC`/
   `STT_OBJECT` symbol starts inside `(start, start+size)` for any of the
   6 -- ruling out "the declared size actually wraps the next symbol" as
   the explanation for every one of them, not just the ones classified
   `literal_pool_tail`.

Static only: proves what the declared bytes contain and whether the
gap has a CFG entry edge from inside the function. It does not promote
any checkpoint's status (`structural_v3` intentionally never
auto-approves Thumb) and does not claim `decodable_code_no_entry_edge`
bytes are provably unreachable from some other, indirect caller.
"""
import argparse
import json
import re
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
from capstone.arm_const import (
    ARM_INS_B, ARM_INS_BL, ARM_INS_BX, ARM_INS_POP,
    ARM_CC_AL, ARM_CC_INVALID, ARM_OP_IMM,
)
from elftools.elf.elffile import ELFFile

import b01_overlap_elf_evidence as baseline

SCHEMA = 1
ISSUE = 730
ELF_SHA256 = baseline.PINNED_ELF_SHA
ROOT = Path(__file__).resolve().parents[2]
ELF_PATH = ROOT / "src/lib/armeabi/libgl2jni.so"
RESULTS_DIR = ROOT / "docs/re-results"

# The 6 #701 `thumb_trailing_bytes_or_partial_cfg` checkpoints, by their
# physical (even) entry address. Checkpoint filenames use the Thumb-bit-set
# marked address (start | 1).
TARGET_FUNCTIONS = [
    ("_Znwj", 0x2c99b4, 76),
    ("_Znaj", 0x2c9a24, 20),
    ("__gxx_personality_v0", 0x2c9b10, 388),
    ("__cxa_type_match", 0x2ca124, 112),
    ("__cxa_begin_cleanup", 0x2ca194, 60),
    ("__cxa_call_unexpected", 0x2ca214, 268),
]

_PC_LITERAL_RE = re.compile(r"\[pc,\s*#(0x[0-9a-f]+|\d+)\]", re.IGNORECASE)


class PartialCfgError(ValueError):
    pass


def read_text_bytes(elf, start, size):
    text = elf.get_section_by_name(".text")
    off = start - text["sh_addr"]
    data = text.data()[off:off + size]
    if len(data) != size:
        raise PartialCfgError(f"range 0x{start:x}+{size} is outside .text")
    return data


def walk_thumb_cfg(data, start):
    """Mirror structural_v3.inspect_thumb()'s bounded walk, but return the
    set of addresses it actually visits instead of only a byte count."""
    end = start + len(data)
    disassembler = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    disassembler.detail = True
    work = [start]
    visited = {}
    while work and len(visited) < 512:
        here = work.pop()
        if here in visited or here < start or here >= end:
            continue
        for insn in disassembler.disasm(data[here - start:], here):
            if insn.address in visited:
                break
            if insn.address + insn.size > end:
                break
            visited[insn.address] = insn
            nxt = insn.address + insn.size
            if insn.id in (ARM_INS_B, ARM_INS_BL):
                target = (int(insn.operands[0].imm) & 0xffffffff
                          if len(insn.operands) == 1
                          and insn.operands[0].type == ARM_OP_IMM else None)
                if insn.id == ARM_INS_BL:
                    continue  # Callee effects unknown; assumed returning.
                if target is not None and start <= target < end and target % 2 == 0:
                    work.append(target)
                if insn.cc in (ARM_CC_AL, ARM_CC_INVALID):
                    break
                continue
            if (insn.id == ARM_INS_POP and "pc" in insn.op_str
                    or insn.id == ARM_INS_BX and insn.op_str.strip() == "lr"):
                break
            if insn.id == ARM_INS_BX or (
                    "pc" in insn.op_str.split(",", 1)[0] and
                    insn.mnemonic in ("mov", "ldr", "add")):
                break
            if nxt >= end:
                break
    code_bytes = set()
    for addr, insn in visited.items():
        code_bytes.update(range(addr, addr + insn.size))
    return code_bytes


def literal_pool_words(data, start):
    """Every PC-relative `ldr rX, [pc, #n]` inside [start, start+len(data))
    resolved to its absolute literal word address."""
    end = start + len(data)
    disassembler = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    words = set()
    for insn in disassembler.disasm(data, start):
        if insn.address >= end:
            break
        if insn.mnemonic == "ldr":
            m = _PC_LITERAL_RE.search(insn.op_str)
            if m:
                imm = int(m.group(1), 0)
                pc_base = (insn.address + 4) & ~3
                words.add(pc_base + imm)
    return words


def classify_gap(data, start, gap, pool_words):
    end = start + len(data)
    pool_bytes = set()
    for w in pool_words:
        if start <= w < end and w + 4 <= end:
            pool_bytes.update(range(w, w + 4))
    if not gap:
        return "no_gap", {}
    gap_start, gap_end = min(gap), max(gap) + 1
    if gap_end - gap_start != len(gap):
        return "unclassified", {"reason": "gap is not contiguous"}
    pad = 0
    cursor = gap_start
    while cursor not in pool_bytes and cursor < gap_end and pad < 2:
        cursor += 1
        pad += 1
    if (pool_bytes and cursor in pool_bytes
            and set(range(cursor, gap_end)) == (pool_bytes & set(range(gap_start, gap_end)))
            and set(range(gap_start, cursor)).isdisjoint(pool_bytes)):
        return "literal_pool_tail", {
            "alignment_pad_bytes": pad,
            "pool_words": sorted("0x%x" % w for w in pool_words if w in pool_bytes
                                  and gap_start <= w < gap_end),
        }
    if pool_bytes & set(gap):
        return "unclassified", {"reason": "gap partially overlaps a literal pool word"}
    disassembler = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    decoded_bytes = 0
    for insn in disassembler.disasm(data[gap_start - start:gap_end - start], gap_start):
        decoded_bytes += insn.size
    if decoded_bytes == len(gap):
        return "decodable_code_no_entry_edge", {}
    return "unclassified", {"reason": "gap does not decode cleanly as Thumb"}


def other_symbol_starts_inside(elf, start, end):
    dynsym = elf.get_section_by_name(".dynsym")
    if dynsym is None:
        return []
    hits = []
    for sym in dynsym.iter_symbols():
        value = sym["st_value"] & ~1
        if value and start < value < end:
            hits.append({"name": sym.name, "address": "0x%x" % value})
    return sorted(hits, key=lambda h: h["address"])


def classify_function(elf, name, start, size):
    data = read_text_bytes(elf, start, size)
    end = start + size
    code_bytes = walk_thumb_cfg(data, start)
    gap = sorted(set(range(start, end)) - code_bytes)
    pool_words = literal_pool_words(data, start)
    classification, detail = classify_gap(data, start, gap, pool_words)
    overlapping = other_symbol_starts_inside(elf, start, end)
    return {
        "name": name, "start": "0x%x" % start, "size": size,
        "declared_bytes": size, "cfg_reached_bytes": len(code_bytes),
        "gap_bytes": len(gap),
        "gap_range": (["0x%x-0x%x" % (min(gap), max(gap) + 1)] if gap else []),
        "classification": classification,
        "classification_detail": detail,
        "other_symbol_starts_inside_range": overlapping,
    }


def build(elf_path):
    sha = baseline.sha256(elf_path)
    if sha != ELF_SHA256:
        raise PartialCfgError(f"ELF SHA mismatch: expected {ELF_SHA256}, got {sha}")
    with elf_path.open("rb") as stream:
        elf = ELFFile(stream)
        functions = [classify_function(elf, name, start, size)
                     for name, start, size in TARGET_FUNCTIONS]
    accounted = all(
        f["classification"] in ("literal_pool_tail", "decodable_code_no_entry_edge", "no_gap")
        and not f["other_symbol_starts_inside_range"]
        for f in functions
    )
    return {
        "schema": SCHEMA, "issue": ISSUE,
        "original_elf_sha256": ELF_SHA256,
        "functions": functions,
        "acceptance": {
            "every_gap_classified_not_unclassified": accounted,
            "no_target_function_has_an_overlapping_symbol": all(
                not f["other_symbol_starts_inside_range"] for f in functions),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", nargs="?", default=str(ELF_PATH), type=Path)
    parser.add_argument("--out", type=Path,
                         default=RESULTS_DIR / "B01_THUMB_PARTIAL_CFG_730.json")
    args = parser.parse_args()
    result = build(args.elf)
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                         encoding="utf-8")
    print(f"Wrote {args.out}")
    for f in result["functions"]:
        print(f"{f['name']:24s} {f['classification']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
