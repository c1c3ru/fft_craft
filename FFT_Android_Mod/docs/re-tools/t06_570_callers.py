#!/usr/bin/env python3
"""T06.570: genuine-caller audit for the Thumb C++ wrappers _ZdlPv/_Znaj.

Targets (issue #570, spec T06-T12-570-560.md):
  operator delete  entry Thumb 0x002c9115 (symbol _ZdlPv, 0x2c9114, 12 bytes)
  operator new[]   entry Thumb 0x002c9a25 (symbol _Znaj,  0x2c9a24, 20 bytes)

Method (never a linear sweep alone as reachability proof):
  A. Per-function decode: every .dynsym FUNC range is disassembled in its
     own ISA mode (Thumb iff st_value is odd). Direct BL/BLX/B immediates
     whose normalized target is 0x2c9114 or 0x2c9a24 are candidate sites.
  B. CFG validation: the candidate site must be reachable from the
     containing function's entry in its intra-procedural CFG
     (semantic_cfg.build_cfg / entry_reachable; calls model as fall-through).
     A site that fails this is reported as a candidate, never as a caller.
  C. Containing-function reachability: each validated caller is classified
     by whether its own entry is targeted by any direct call found in the
     same scan, is an exported dynamic symbol, a JNI entry, or appears in
     .init_array/.fini_array. An exported symbol is reachable from any
     dynamically linked caller; that is stated as a caveat, not as a
     whole-program proof.
  D. Relocations: .rel.plt/.rel.dyn entries naming the four wrapper symbols
     (PLT/GOT callers) and R_ARM_RELATIVE entries whose stored value is a
     wrapper address (pointer-table callers).
  E. Pointer scan: raw 4-byte little-endian values equal to a wrapper
     address (even or Thumb-bit set) in .rodata/.data.rel.ro(.local)/
     .data/.got/.init_array/.fini_array, cross-checked against relocations.
  F. Gap ranges (bytes of .text covered by no .dynsym FUNC): decoded in
     both modes from the gap start; hits are gap candidates, validated in
     F2 against the enclosing packed Thumb sub-function (nearest preceding
     PUSH before any return inside the .ARM.exidx range) with CFG
     reachability from the sub-function entry and a direct incoming call
     (or dynamic export) for the sub-function itself.

A target with no validated caller is reported `unresolved`, never as
proven absent. Indirect callers (BLX register, GOT-loaded, vtable) are
`unresolved` unless a relocation or pointer entry proves the reference.

Reads only the pinned ELF; writes only the JSON report.
"""
import argparse
import hashlib
import json
import struct
from collections import deque
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB
from capstone.arm import ARM_INS_B, ARM_INS_BL, ARM_INS_BLX, ARM_OP_IMM
from elftools.elf.elffile import ELFFile

import b01_overlap_elf_evidence as original
from semantic_cfg import build_cfg, entry_reachable

PINNED_ELF_SHA = original.PINNED_ELF_SHA
TARGETS = {
    0x002C9114: {"entry": "0x002c9115", "symbol": "_ZdlPv",
                 "label": "operator delete"},
    0x002C9A24: {"entry": "0x002c9a25", "symbol": "_Znaj",
                 "label": "operator new[]"},
}
WRAPPER_VALUES = (0x002C9114, 0x002C9115, 0x002C9A24, 0x002C9A25)
POINTER_SECTIONS = (".rodata", ".data.rel.ro.local", ".data.rel.ro",
                    ".data", ".got", ".init_array", ".fini_array")
MAX_SCAN_BYTES = 64 * 1024 * 1024


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fmt(value):
    return "0x%08x" % value


def direct_target(insn):
    if (insn.id in (ARM_INS_B, ARM_INS_BL, ARM_INS_BLX)
            and len(insn.operands) == 1
            and insn.operands[0].type == ARM_OP_IMM):
        return int(insn.operands[0].imm) & 0xFFFFFFFF
    return None


def decode_range(md, code, base, mode_step):
    """Bulk-decode a range; on undecodable bytes record the gap and skip."""
    instructions = {}
    gaps = []
    offset = 0
    while offset < len(code):
        chunk = list(md.disasm(code[offset:], base + offset))
        if not chunk:
            gaps.append(base + offset)
            offset += mode_step
            continue
        for insn in chunk:
            instructions[insn.address] = insn
        offset = chunk[-1].address + chunk[-1].size - base
        if offset < len(code) and chunk[-1].address + chunk[-1].size < base + len(code):
            # disasm stopped early: the next bytes did not decode.
            nxt = chunk[-1].address + chunk[-1].size
            if nxt not in instructions:
                gaps.append(nxt)
                offset = nxt - base + mode_step
    return instructions, sorted(set(gaps))


def enclosing_subfunction(instructions, site):
    """Nearest preceding PUSH before any return, walking back from site.

    The packed Thumb thunk runs in this area separate small functions by
    POP+padding; the enclosing sub-function entry is the PUSH that starts
    the straight-line run containing the site. Returns None when a return
    instruction is crossed first, or when the site is not decoded.
    """
    ordered = sorted(instructions)
    if site not in instructions:
        return None
    idx = ordered.index(site)
    for addr in reversed(ordered[:idx + 1]):
        insn = instructions[addr]
        if insn.mnemonic == "push":
            return addr
        if (insn.mnemonic == "pop" and "pc" in insn.op_str) \
                or insn.mnemonic == "bx":
            return None
    return None


def cfg_reachable_from_entry(instructions, entry):
    if entry not in instructions:
        return set(), ["entry_not_decoded"]
    successors, unknown = build_cfg(instructions)
    reached = entry_reachable(successors, entry)
    return reached, unknown


def load_functions(elf):
    dynsym = elf.get_section_by_name(".dynsym")
    funcs = []
    for sym in dynsym.iter_symbols():
        if sym["st_info"]["type"] != "STT_FUNC":
            continue
        value = sym["st_value"]
        size = sym["st_size"]
        if not value or not size:
            continue
        funcs.append({
            "name": sym.name,
            "start": value & ~1,
            "entry": value,
            "size": size,
            "end": (value & ~1) + size,
            "thumb": bool(value & 1),
            "bind": sym["st_info"]["bind"],
        })
    funcs.sort(key=lambda row: row["start"])
    return funcs


def merge_functions(funcs):
    """One row per start; exported if ANY duplicate is STB_GLOBAL/STB_WEAK."""
    merged = {}
    for row in funcs:
        key = row["start"]
        if key not in merged:
            merged[key] = dict(row)
            merged[key]["exported"] = row["bind"] in ("STB_GLOBAL", "STB_WEAK")
            merged[key]["aliases"] = [row["name"]]
        else:
            merged[key]["exported"] = merged[key]["exported"] or \
                row["bind"] in ("STB_GLOBAL", "STB_WEAK")
            if row["name"] not in merged[key]["aliases"]:
                merged[key]["aliases"].append(row["name"])
    return merged


def exidx_starts(elf):
    section = elf.get_section_by_name(".ARM.exidx")
    if section is None:
        return []
    data = section.data()
    base = section["sh_addr"]

    def prel31(place, word):
        return place + ((word & 0x3FFFFFFF) - (word & 0x40000000))

    starts = []
    for i in range(0, len(data) - 7, 8):
        func, _ = struct.unpack_from("<II", data, i)
        starts.append(prel31(base + i, func) & ~1)
    return sorted(set(starts))


def audit(binary):
    if sha256(binary) != PINNED_ELF_SHA:
        raise ValueError("ELF provenance mismatch")
    with binary.open("rb") as stream:
        elf = ELFFile(stream)
        if elf.elfclass != 32 or elf["e_machine"] != "EM_ARM" or not elf.little_endian:
            raise ValueError("Expected original little-endian ARM ELF32")
        text = elf.get_section_by_name(".text")
        text_start = text["sh_addr"]
        text_end = text_start + text["sh_size"]
        funcs = load_functions(elf)
        func_by_start = merge_functions(funcs)
        exidx = exidx_starts(elf)

        thumb_md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        thumb_md.detail = True
        arm_md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        arm_md.detail = True

        # ---- Phase A+B: per-function decode + CFG validation ----
        candidates = []          # every direct hit, with validation verdict
        entry_incoming = {}      # function start -> list of direct call sites
        undecodable = {}         # function start -> gap addresses
        scanned_funcs = 0
        scanned_bytes = 0
        for row in funcs:
            if row["start"] < text_start or row["end"] > text_end:
                continue
            code, _ = original.read_executable(elf, stream, row["start"], row["size"])
            if code is None:
                continue
            scanned_funcs += 1
            scanned_bytes += len(code)
            md = thumb_md if row["thumb"] else arm_md
            instructions, gaps = decode_range(
                md, code, row["start"], 2 if row["thumb"] else 4)
            if gaps:
                undecodable[fmt(row["start"])] = [fmt(g) for g in gaps]
            reached, _unknown = cfg_reachable_from_entry(instructions, row["start"])
            for addr, insn in sorted(instructions.items()):
                target = direct_target(insn)
                if target is None:
                    continue
                norm = target & ~1
                if text_start <= norm < text_end:
                    entry_incoming.setdefault(norm, []).append(addr)
                if norm not in TARGETS:
                    continue
                candidates.append({
                    "site": fmt(addr),
                    "instruction": "%s %s" % (insn.mnemonic, insn.op_str),
                    "instruction_hex": insn.bytes.hex(),
                    "kind": ("direct_bl" if insn.id == ARM_INS_BL else
                             "direct_blx_immediate" if insn.id == ARM_INS_BLX
                             else "tail_branch_b"),
                    "mode": "thumb" if row["thumb"] else "a32",
                    "target": fmt(norm),
                    "target_symbol": TARGETS[norm]["symbol"],
                    "containing_function": row["name"] or "(unnamed)",
                    "containing_start": fmt(row["start"]),
                    "containing_entry": fmt(row["entry"]),
                    "containing_thumb": row["thumb"],
                    "containing_size": row["size"],
                    "cfg_reachable_from_entry": addr in reached,
                    "cfg_reachable_count": len(reached),
                    "cfg_total_instructions": len(instructions),
                })

        # ---- Phase C: containing-function reachability ----
        init_fini = set()
        for name in (".init_array", ".fini_array"):
            section = elf.get_section_by_name(name)
            if section is None:
                continue
            for (word,) in struct.iter_unpack("<I", section.data()):
                init_fini.add(word & ~1)
        validated = []
        for cand in candidates:
            start = int(cand["containing_start"], 16)
            incoming = entry_incoming.get(start, [])
            incoming = [s for s in incoming if s != int(cand["site"], 16)]
            func = func_by_start.get(start, {})
            exported = bool(func.get("exported"))
            jni = (cand["containing_function"] or "").startswith("Java_")
            cand["containing_incoming_direct_calls"] = [fmt(s) for s in sorted(incoming)]
            cand["containing_exported_dynamic_symbol"] = exported
            cand["containing_is_jni_entry"] = jni
            cand["containing_in_init_fini_array"] = start in init_fini
            cand["genuine_caller"] = bool(
                cand["cfg_reachable_from_entry"]
                and (incoming or exported or jni or start in init_fini))
            cand["reachability_basis"] = (
                "direct_incoming_call" if incoming else
                "exported_dynamic_symbol" if exported else
                "jni_entry" if jni else
                "init_fini_array" if start in init_fini else
                "none")
            validated.append(cand)

        # ---- Phase D: relocations naming the wrappers ----
        dynsym = elf.get_section_by_name(".dynsym")
        reloc_hits = []
        rel_relative_values = []
        for section_name in (".rel.plt", ".rel.dyn"):
            section = elf.get_section_by_name(section_name)
            if section is None:
                continue
            for rel in section.iter_relocations():
                sym_idx = rel["r_info_sym"]
                name = dynsym.get_symbol(sym_idx).name if sym_idx else ""
                rtype = rel["r_info_type"]
                if name in ("_ZdlPv", "_ZdaPv", "_Znaj", "_Znwj"):
                    reloc_hits.append({
                        "section": section_name, "offset": fmt(rel["r_offset"]),
                        "type": rtype, "symbol": name})
                if rtype == 23:  # R_ARM_RELATIVE
                    stored, _ = original.read_executable(
                        elf, stream, rel["r_offset"], 4)
                    if stored is not None:
                        value = struct.unpack("<I", stored)[0]
                        if value in WRAPPER_VALUES:
                            rel_relative_values.append({
                                "section": section_name,
                                "offset": fmt(rel["r_offset"]),
                                "stored_value": fmt(value)})

        # ---- Phase E: raw pointer scan of data sections ----
        pointer_hits = []
        reloc_offsets = {}
        for section_name in (".rel.plt", ".rel.dyn"):
            section = elf.get_section_by_name(section_name)
            if section is None:
                continue
            for rel in section.iter_relocations():
                reloc_offsets.setdefault(rel["r_offset"], []).append({
                    "section": section_name, "type": rel["r_info_type"],
                    "symbol": (dynsym.get_symbol(rel["r_info_sym"]).name
                               if rel["r_info_sym"] else "")})
        for section_name in POINTER_SECTIONS:
            section = elf.get_section_by_name(section_name)
            if section is None:
                continue
            data = section.data()
            base = section["sh_addr"]
            for off in range(0, len(data) - 3, 4):
                value = struct.unpack_from("<I", data, off)[0]
                if value in WRAPPER_VALUES:
                    addr = base + off
                    pointer_hits.append({
                        "section": section_name, "address": fmt(addr),
                        "value": fmt(value),
                        "relocations_at_address": reloc_offsets.get(addr, [])})

        # ---- Phase F: gap ranges (no .dynsym FUNC covers them) ----
        covered = sorted((row["start"], row["end"]) for row in funcs
                         if text_start <= row["start"] < text_end)
        gaps_text = []
        cursor = text_start
        for start, end in covered:
            if start > cursor:
                gaps_text.append((cursor, start))
            cursor = max(cursor, end)
        if cursor < text_end:
            gaps_text.append((cursor, text_end))
        gap_candidates = []
        gap_bytes_scanned = 0
        for gstart, gend in gaps_text:
            if gend - gstart < 2:
                continue
            code, _ = original.read_executable(elf, stream, gstart, gend - gstart)
            if code is None:
                continue
            gap_bytes_scanned += len(code)
            for label, md, step in (("thumb", thumb_md, 2), ("a32", arm_md, 4)):
                instructions, _ = decode_range(md, code, gstart, step)
                # linear reachability from the gap start without crossing a
                # control transfer (bx/pop/b/bl to outside): fall-through only.
                linear = set()
                addr = gstart
                while addr in instructions:
                    linear.add(addr)
                    insn = instructions[addr]
                    if insn.id in (ARM_INS_B, ARM_INS_BL, ARM_INS_BLX):
                        break
                    if insn.mnemonic in ("pop", "bx") and "pc" in insn.op_str:
                        break
                    if insn.mnemonic == "bx":
                        break
                    addr += insn.size
                for addr, insn in sorted(instructions.items()):
                    target = direct_target(insn)
                    if target is None or (target & ~1) not in TARGETS:
                        continue
                    gap_candidates.append({
                        "site": fmt(addr), "gap_start": fmt(gstart),
                        "gap_end": fmt(gend), "decode_mode": label,
                        "instruction": "%s %s" % (insn.mnemonic, insn.op_str),
                        "instruction_hex": insn.bytes.hex(),
                        "target": fmt(target & ~1),
                        "linearly_reached_from_gap_start": addr in linear,
                        "verdict": "gap_candidate_only",
                    })

        # ---- Phase F2: sub-function-bounded CFG validation of gap candidates ----
        # The .ARM.exidx ranges in this area pack MANY small Thumb thunks
        # (exception-type constructors/destructors) separated by POP+padding,
        # so the exidx start is the wrong entry for all but the first thunk.
        # The enclosing sub-function of a site is the nearest preceding PUSH
        # before any return instruction; the site must be CFG-reachable from
        # THAT entry, and the sub-function itself must have a direct incoming
        # call or be an exported dynamic symbol. Otherwise the candidate
        # stays a gap candidate, never a genuine caller.
        import bisect

        for cand in gap_candidates:
            site = int(cand["site"], 16)
            idx = bisect.bisect_right(exidx, site) - 1
            if idx < 0:
                cand["exidx_function"] = None
                cand["exidx_validation"] = "no_exidx_start_below_site"
                continue
            fstart = exidx[idx]
            fend = exidx[idx + 1] if idx + 1 < len(exidx) else text_end
            cand["exidx_function"] = fmt(fstart)
            cand["exidx_function_end"] = fmt(fend)
            fcode, _ = original.read_executable(elf, stream, fstart, fend - fstart)
            if fcode is None:
                cand["exidx_validation"] = "function_not_file_backed"
                continue
            finsns, fgaps = decode_range(thumb_md, fcode, fstart, 2)
            cand["exidx_thumb_instructions"] = len(finsns)
            cand["exidx_thumb_undecodable"] = [fmt(g) for g in fgaps]
            sub = enclosing_subfunction(finsns, site)
            cand["subfunction_entry"] = fmt(sub) if sub is not None else None
            if sub is None:
                cand["exidx_validation"] = "no_enclosing_push_before_return"
                continue
            freached, _ = cfg_reachable_from_entry(finsns, sub)
            cand["subfunction_site_cfg_reachable"] = site in freached
            incoming = entry_incoming.get(sub, [])
            cand["subfunction_incoming_direct_calls"] = [
                fmt(s) for s in sorted(incoming)]
            host = func_by_start.get(sub, {})
            cand["subfunction_exported"] = bool(host.get("exported"))
            cand["subfunction_symbol"] = host.get("name")
            cand["genuine_caller"] = bool(
                cand["subfunction_site_cfg_reachable"] and
                (incoming or cand["subfunction_exported"]))
            cand["exidx_validation"] = (
                "promoted_genuine" if cand["genuine_caller"] else
                "site_not_cfg_reachable_from_subfunction_entry"
                if not cand["subfunction_site_cfg_reachable"] else
                "enclosing_subfunction_without_incoming_call")

        genuine = [c for c in validated if c["genuine_caller"]]
        genuine += [c for c in gap_candidates if c.get("genuine_caller")]
        by_target = {}
        for norm, meta in TARGETS.items():
            hits = [c for c in genuine if c["target"] == fmt(norm)]
            by_target[meta["symbol"]] = {
                "target_entry": meta["entry"],
                "label": meta["label"],
                "genuine_callers": hits,
                "genuine_caller_count": len(hits),
                "status": ("callers_found" if hits else "unresolved"),
            }
        return {
            "schema": 1,
            "issue": 570,
            "subtask": "T06.570",
            "original_elf_sha256": PINNED_ELF_SHA,
            "targets": {meta["symbol"]: {
                "entry": meta["entry"], "address": fmt(norm),
                "label": meta["label"]} for norm, meta in TARGETS.items()},
            "scan": {
                "functions_scanned": scanned_funcs,
                "function_bytes_scanned": scanned_bytes,
                "gap_bytes_scanned": gap_bytes_scanned,
                "gap_ranges": [[fmt(a), fmt(b)] for a, b in gaps_text],
                "functions_with_undecodable_bytes": len(undecodable),
            },
            "direct_hits_total": len(candidates),
            "direct_hits_cfg_reachable": sum(
                1 for c in candidates if c["cfg_reachable_from_entry"]),
            "genuine_callers_total": len(genuine),
            "callers_by_target": by_target,
            "all_direct_hits": validated,
            "gap_candidates": gap_candidates,
            "relocations_naming_wrappers": reloc_hits,
            "relative_relocations_with_wrapper_value": rel_relative_values,
            "pointer_table_hits": pointer_hits,
            "plt_got_callers": ("none: no .rel.plt/.rel.dyn entry names "
                                "_ZdlPv/_ZdaPv/_Znaj/_Znwj"
                                if not reloc_hits else "see relocations"),
            "indirect_callers": "unresolved: BLX-register / GOT-loaded / "
                                "vtable callers need data-flow or runtime "
                                "evidence; none demonstrated by this scan",
            "undecodable_functions": undecodable,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.binary.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
    for symbol, entry in result["callers_by_target"].items():
        print("T06_570_%s_GENUINE_CALLERS=%d status=%s" % (
            symbol, entry["genuine_caller_count"], entry["status"]))
    print("T06_570_DIRECT_HITS=%d GENUINE=%d GAP_CANDIDATES=%d "
          "POINTER_HITS=%d RELOC_HITS=%d" % (
              result["direct_hits_total"], result["genuine_callers_total"],
              len(result["gap_candidates"]), len(result["pointer_table_hits"]),
              len(result["relocations_naming_wrappers"])))


if __name__ == "__main__":
    main()
