#!/usr/bin/env python3
"""B01 / issue #489: EHABI owners for the inventory-gap sources without a direct path.

``B01_SOURCE_CLASSIFICATION.json`` can leave sources ``unreached_unresolved`` in the
``inventory_gap`` partition: no interval of ``RE_FUNCTION_INVENTORY.csv`` contains them.
It keeps the same pre-dispatch scope after the #731 overlay so ownership remains
independently checkable. This tool looks for an owner OUTSIDE the inventory, in ``.ARM.exidx``:

* each index entry starts an unwind interval that ends at the next DISTINCT start
  (the table repeats some starts with an extra ``EXIDX_CANTUNWIND`` row);
* an interval is accepted as an owner only if its unwind data is not CANTUNWIND, its
  start is an even ``.text`` address whose first word is ``PUSH {..., lr}`` and no
  inventory interval overlaps it. A CANTUNWIND interval can span many functions and
  is never an owner;
* the linker merges consecutive entries with identical unwind data, so one interval
  can hold more than one function. A ``PUSH {..., lr}`` word inside an accepted
  interval that no descent reaches is recorded as a hidden entry, with any
  ``R_ARM_RELATIVE`` word that points at it as corroboration (address taken).

The sources are then classified by the same recursive descent of direct A32 edges as
``b01_source_classification``, started from the accepted starts and hidden entries.
Static and structural only: no caller, indirect edge, return or runtime use is proven.
"""
import argparse
import hashlib
import json
import sys
import struct
from collections import Counter
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from capstone.arm import ARM_CC_AL, ARM_INS_PUSH, ARM_REG_LR
from elftools.elf.elffile import ELFFile
from elftools.elf.relocation import RelocationSection

import b01_source_classification as sc

SCHEMA = 1
EXIDX_CANTUNWIND = 1
R_ARM_RELATIVE = 23

DIRECT = "exidx_owner_reached_direct_cfg"
ASSUMED = "exidx_owner_reached_assuming_call_return"
UNREACHED = "exidx_owner_unreached"
CANTUNWIND = "cantunwind_region_unresolved"
NO_OWNER = "no_exidx_owner"
CLASSES = (DIRECT, ASSUMED, UNREACHED, CANTUNWIND, NO_OWNER)
ROW_FIELDS = ("source_addr", "opcode_hex", "exidx_owner", "exidx_end", "unwind",
              "classification", "witness_entry", "witness_entry_kind",
              "original_elf_sha256", "runtime_proven")


class GapOwnerError(ValueError):
    pass


def prel31(place, word):
    """EHABI 31-bit place-relative offset (sign bit 30)."""
    return (place + ((word & 0x3fffffff) - (word & 0x40000000))) & 0xffffffff


def exidx_intervals(index_addr, index_data):
    """``[(start, end, unwind_word)]`` with one row per distinct start.

    When a start repeats, the non-CANTUNWIND row wins. ``end`` is the next distinct
    start, so the last row (which has no end) is dropped.
    """
    if len(index_data) % 8:
        raise GapOwnerError(".ARM.exidx size is not a multiple of 8")
    rows = {}
    previous = -1
    for i in range(0, len(index_data), 8):
        word0, word1 = struct.unpack_from("<II", index_data, i)
        if word0 & 0x80000000:
            raise GapOwnerError("exidx function word has bit 31 set")
        start = prel31(index_addr + i, word0)
        if start < previous:
            raise GapOwnerError("exidx is not sorted")
        previous = start
        if start not in rows or rows[start] == EXIDX_CANTUNWIND:
            rows[start] = word1
    starts = sorted(rows)
    return [(s, e, rows[s]) for s, e in zip(starts, starts[1:])]


def unwind_kind(word):
    if word == EXIDX_CANTUNWIND:
        return "cantunwind"
    return "inline" if word & 0x80000000 else "extab"


def relative_pointers(elf, stream):
    """``{value: [offsets]}`` for every ``R_ARM_RELATIVE`` word in a file-backed segment."""
    loads = [s for s in elf.iter_segments() if s["p_type"] == "PT_LOAD"]
    out = {}
    for section in elf.iter_sections():
        if not isinstance(section, RelocationSection):
            continue
        for reloc in section.iter_relocations():
            if reloc["r_info_type"] != R_ARM_RELATIVE:
                continue
            offset = reloc["r_offset"]
            for seg in loads:
                if seg["p_vaddr"] <= offset <= seg["p_vaddr"] + seg["p_filesz"] - 4:
                    stream.seek(seg["p_offset"] + offset - seg["p_vaddr"])
                    value, = struct.unpack("<I", stream.read(4))
                    out.setdefault(value, []).append(offset)
                    break
    return out


def load_gap(classification, inventory):
    """Select the pre-dispatch gap rows, independently of the #731 caller proof."""
    raw = Path(classification).read_bytes()
    source = json.loads(raw)
    try:
        sc.validate_classification(source)
    except sc.ClassificationError as exc:
        raise GapOwnerError(f"Invalid source classification: {exc}") from exc
    inventory_sha = sc.baseline.sha256(Path(inventory))
    if source.get("inventory_sha256") != inventory_sha:
        raise GapOwnerError("Classification inventory SHA-256 mismatch")
    gap = [r for r in source["sources"]
           if r["classification"] in sc.PREDISPATCH_RESIDUE
           and r["inventory_partition"] == "inventory_gap"]
    provenance = {
        "inventory_sha256": inventory_sha,
        "classification_sha256": hashlib.sha256(raw).hexdigest(),
    }
    return gap, provenance


def build_report(binary, inventory, classification):
    binary, inventory = Path(binary), Path(inventory)
    if sc.baseline.sha256(binary) != sc.ELF_SHA256:
        raise GapOwnerError("Original ARM ELF SHA-256 mismatch")
    gap, provenance = load_gap(classification, inventory)
    declared = sc.baseline.get_entries(inventory)
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    md.detail = True
    with binary.open("rb") as stream:
        elf = ELFFile(stream)
        text = elf.get_section_by_name(".text")
        index = elf.get_section_by_name(".ARM.exidx")
        if text is None or index is None:
            raise GapOwnerError("ELF lacks .text or .ARM.exidx")
        base, data = int(text["sh_addr"]), text.data()
        intervals = exidx_intervals(int(index["sh_addr"]), index.data())
        pointers = relative_pointers(elf, stream)
    lo, hi = base, base + len(data)

    def read_word(pc):
        offset = pc - base
        return data[offset:offset + 4] if 0 <= offset <= len(data) - 4 else None

    def push_lr(pc):
        word = read_word(pc)
        ins = next(md.disasm(word, pc), None) if word else None
        return (ins is not None and ins.id == ARM_INS_PUSH and ins.cc == ARM_CC_AL
                and any(op.reg == ARM_REG_LR for op in ins.operands))

    def find(address):
        for interval in intervals:
            if interval[0] <= address < interval[1]:
                return interval
        return None

    owners = {}
    for row in gap:
        address = int(row["source_addr"], 16)
        if (read_word(address) or b"").hex() != row["opcode_hex"]:
            raise GapOwnerError("Opcode differs from the ELF bytes at %s" % row["source_addr"])
        interval = find(address)
        if interval is not None:
            owners.setdefault(interval, []).append(address)
    accepted = []
    for start, end, word in sorted(owners):
        overlap = any(e["start"] < end and start < e["end"] for e in declared)
        if (word != EXIDX_CANTUNWIND and start % 2 == 0 and lo <= start and end <= hi
                and push_lr(start) and not overlap):
            accepted.append((start, end, word))
    entries = [{"start": s} for s, _, _ in accepted]
    first, _ = sc.descend(read_word, lo, hi, entries, md, True)
    hidden = [pc for start, end, _ in accepted for pc in range(start + 4, end, 4)
              if pc not in first and push_lr(pc)]
    entries += [{"start": pc} for pc in hidden]
    strict, _ = sc.descend(read_word, lo, hi, entries, md, False)
    assumed, _ = sc.descend(read_word, lo, hi, entries, md, True)
    kinds = {s: "exidx_start" for s, _, _ in accepted}
    kinds.update({pc: "push_lr_inside_merged_interval" for pc in hidden})

    rows = []
    for row in gap:
        address = int(row["source_addr"], 16)
        interval = find(address)
        witness = None
        if interval is None:
            klass = NO_OWNER
        elif interval not in accepted:
            klass = CANTUNWIND if interval[2] == EXIDX_CANTUNWIND else NO_OWNER
        elif address in strict:
            klass, witness = DIRECT, strict[address][0]
        elif address in assumed:
            klass, witness = ASSUMED, assumed[address][0]
        else:
            klass = UNREACHED
        rows.append({
            "source_addr": row["source_addr"], "opcode_hex": row["opcode_hex"],
            "exidx_owner": sc.h(interval[0]) if interval else None,
            "exidx_end": sc.h(interval[1]) if interval else None,
            "unwind": unwind_kind(interval[2]) if interval else None,
            "classification": klass,
            "witness_entry": sc.h(witness) if witness is not None else None,
            "witness_entry_kind": kinds[witness] if witness is not None else None,
            "original_elf_sha256": sc.ELF_SHA256, "runtime_proven": False,
        })
    rows.sort(key=lambda r: r["source_addr"])
    report = {
        "schema": SCHEMA, "stage": "B01", "issue": sc.ISSUE,
        "source_elf_sha256": sc.ELF_SHA256,
        **provenance,
        "total_sources": len(rows),
        "class_counts": dict(sorted(Counter(r["classification"] for r in rows).items())),
        "owners": [{"start": sc.h(s), "end": sc.h(e), "unwind": unwind_kind(w),
                    "unwind_word": "%08x" % w, "accepted": (s, e, w) in accepted,
                    "inventory_overlap": any(x["start"] < e and s < x["end"] for x in declared),
                    "sources": len(owners[(s, e, w)]),
                    "relative_pointer_sites": [sc.h(o) for o in pointers.get(s, [])]}
                   for s, e, w in sorted(owners)],
        "hidden_entries": [{"start": sc.h(pc), "interval": sc.h(find(pc)[0]),
                            "relative_pointer_sites": [sc.h(o) for o in pointers.get(pc, [])]}
                           for pc in hidden],
        "assumptions": {
            "owner": "EHABI unwind interval, not a symbol; merged intervals may hold several functions",
            "call_return": "assumed only in the %s tier" % ASSUMED,
            "thumb_edges_modeled": False, "indirect_edges_resolved": False},
        "sources": rows,
        "confirmed_runtime_callers": 0, "semantic_certificates_issued": 0, "B01_done": False,
    }
    validate(report, upstream=(gap, provenance))
    return report


def dumps(report):
    return json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def validate(report, *, upstream):
    def need(condition, message):
        if not condition:
            raise GapOwnerError(message)
    need(report.get("source_elf_sha256") == sc.ELF_SHA256, "ELF SHA-256 mismatch")
    rows = report.get("sources", [])
    need(report.get("schema") == SCHEMA and report.get("stage") == "B01"
         and report.get("issue") == sc.ISSUE, "Schema, stage or issue mismatch")
    need(len(rows) == report.get("total_sources"), "Total does not match rows")
    need(len({r["source_addr"] for r in rows}) == len(rows), "Duplicate source_addr")
    for row in rows:
        need(set(row) == set(ROW_FIELDS), "Row fields differ: %s" % row.get("source_addr"))
        need(row["classification"] in CLASSES, "Unknown class %r" % row["classification"])
        need(row["runtime_proven"] is False, "runtime_proven must stay false")
        has_witness = row["classification"] in (DIRECT, ASSUMED)
        need((row["witness_entry"] is not None) == has_witness, "Witness incoherent with class")
        need((row["witness_entry_kind"] is not None) == has_witness, "Witness kind incoherent")
        if row["exidx_owner"] is not None:
            need(int(row["exidx_owner"], 16) <= int(row["source_addr"], 16)
                 < int(row["exidx_end"], 16), "Source outside its exidx interval")
    gap, provenance = upstream
    for key, value in provenance.items():
        need(report.get(key) == value, f"{key} mismatch")
    need({(r["source_addr"], r["opcode_hex"]) for r in rows}
         == {(r["source_addr"], r["opcode_hex"]) for r in gap},
         "Report does not cover the exact current residual set")
    counts = Counter(r["classification"] for r in rows)
    need(report.get("class_counts") == dict(sorted(counts.items())), "class_counts mismatch")
    accepted = {o["start"] for o in report.get("owners", []) if o["accepted"]}
    for owner in report.get("owners", []):
        need(not (owner["accepted"] and (owner["unwind"] == "cantunwind"
                                          or owner["inventory_overlap"])),
             "CANTUNWIND or inventory-overlapping interval accepted as owner")
    for row in rows:
        if row["classification"] in (DIRECT, ASSUMED, UNREACHED):
            need(row["exidx_owner"] in accepted, "Owned class without accepted owner")
    need(report.get("confirmed_runtime_callers") == 0, "No runtime caller is proven")
    need(report.get("semantic_certificates_issued") == 0, "No certificate is issued")
    need(report.get("B01_done") is False, "B01 is not done")


def main(argv=None):
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=root / "src/lib/armeabi/libgl2jni.so")
    parser.add_argument("--inventory", type=Path, default=root / "docs/RE_FUNCTION_INVENTORY.csv")
    parser.add_argument("--classification", type=Path,
                        default=root / "docs/re-results/B01_SOURCE_CLASSIFICATION.json")
    parser.add_argument("--output", type=Path, help="write the JSON here")
    parser.add_argument("--validate", type=Path, help="validate an existing JSON and exit")
    args = parser.parse_args(argv)
    if args.validate:
        validate(json.loads(args.validate.read_text(encoding="utf-8")),
                 upstream=load_gap(args.classification, args.inventory))
        print("B01_GAP_EXIDX_OWNERS_VALID=1")
        return 0
    report = build_report(args.binary, args.inventory, args.classification)
    text = dumps(report)
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    print(json.dumps(report["class_counts"], sort_keys=True), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
