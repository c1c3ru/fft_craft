#!/usr/bin/env python3
"""B01 / issue #478: byte-derived disposition of the 15 overlapping ARM intervals.

For every overlapping pair the tool decodes, in A32, the *prefix* of the outer
entry (``[first.start, second.start)``) and follows its path to the shared body.
Symbol names are never used to classify. The result is STATIC evidence about how
two declared entries relate; it does not prove runtime reachability, function
identity or semantic equivalence, and it issues no semantic certificate.
"""
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from capstone.arm import (
    ARM_CC_AL, ARM_CC_INVALID, ARM_INS_B, ARM_INS_BL, ARM_INS_BLX, ARM_INS_BX,
    ARM_INS_LDM, ARM_INS_POP, ARM_OP_IMM, ARM_REG_PC,
)
from elftools.elf.elffile import ELFFile

import b01_overlap_elf_evidence as baseline
import b01_recursive_group_paths as recursive

SCHEMA = 1
ISSUE = 478
ELF_SHA256 = baseline.PINNED_ELF_SHA
EXPECTED_PAIRS = 15
EXPECTED_GROUPS = 9
MAX_PREFIX_SLOTS = 64
FALLTHROUGH = "internal_entrypoint_fallthrough"
TO_START = "internal_entrypoint_branch_to_start"
INTO_BODY = "internal_entrypoint_branch_into_body"
UNRESOLVED = "unresolved"
CLASSES = (FALLTHROUGH, TO_START, INTO_BODY, UNRESOLVED)
FORBIDDEN_PAIR_CLAIMS = ("treated_as_complete_function",
                         "semantic_equivalence_proven", "reachability_proven")
PAIR_FIELDS = ("first", "second", "common_end", "classification", "evidence",
               "source_elf_sha256", "needs_review", "prefix", "side_exits",
               "transfer", "transfer_target", "unresolved_reason",
               "shared_suffix_sha256") + FORBIDDEN_PAIR_CLAIMS
GROUP_FIELDS = ("common_end", "entries", "pair_count", "declared_sum_bytes",
                "declared_union_bytes", "double_counted_bytes",
                "static_decoded_from_entries_bytes", "unreached_declared_bytes",
                "needs_review")
ACCOUNTING_FIELDS = ("declared_sum_bytes", "declared_union_bytes",
                     "double_counted_bytes", "static_decoded_from_entries_bytes",
                     "unreached_declared_bytes")


class DispositionError(ValueError):
    pass


def h(value):
    return f"{value:08x}"


def _non_al(insn):
    return insn.cc not in (ARM_CC_AL, ARM_CC_INVALID)


def _is_stack_return(ins):
    """``pop {..., pc}`` (POP) or ``ldm sp!, {..., pc}`` (LDM) as capstone reports them."""
    listed = ins.op_str.replace("{", " ").replace("}", " ").replace(",", " ").split()
    if "pc" not in listed:
        return False
    return ins.id == ARM_INS_POP or (ins.id == ARM_INS_LDM and ins.op_str.startswith("sp!"))


def _unresolved(result, reason, evidence):
    result["classification"] = UNRESOLVED
    result["unresolved_reason"] = reason
    result["needs_review"] = True
    result["evidence"] = evidence + ["unresolved:" + reason]
    return result


def classify_pair(read_word, first, second, md):
    """Classify one co-terminal overlap from the bytes of the outer prefix.

    ``read_word(pc)`` returns the 4 file-backed executable bytes at ``pc`` or
    ``None``. ``first``/``second`` carry ``start``, ``size`` and ``end``.
    """
    if not (first["start"] < second["start"] < first["end"]
            and first["end"] == second["end"]):
        raise DispositionError("pair is not a nested co-terminal overlap")
    result = {
        "first": h(first["start"]), "second": h(second["start"]),
        "common_end": h(first["end"]), "classification": None,
        "evidence": [], "needs_review": False, "prefix": [], "side_exits": [],
        "transfer": None, "transfer_target": None, "unresolved_reason": None,
        "treated_as_complete_function": False,
        "semantic_equivalence_proven": False, "reachability_proven": False,
    }
    tags = [f"entry:{h(first['start'])}", f"entry:{h(second['start'])}",
            f"common_end:{h(first['end'])}"]
    if any(x % 4 for x in (first["start"], first["size"], second["start"], second["size"])):
        return _unresolved(result, "unaligned_entry", tags)

    pc = first["start"]
    transfer = None
    while pc < second["start"]:
        if len(result["prefix"]) >= MAX_PREFIX_SLOTS:
            return _unresolved(result, "prefix_step_budget_exceeded", tags)
        raw = read_word(pc)
        decoded = list(md.disasm(raw, pc)) if raw is not None and len(raw) == 4 else []
        if len(decoded) != 1 or decoded[0].size != 4:
            return _unresolved(result, "unmapped_or_undecodable", tags)
        ins = decoded[0]
        result["prefix"].append({"address": h(pc), "bytes": raw.hex(),
                                 "mnemonic": ins.mnemonic, "operands": ins.op_str})
        conditional = _non_al(ins)
        if ins.id == ARM_INS_B:
            if len(ins.operands) != 1 or ins.operands[0].type != ARM_OP_IMM:
                return _unresolved(result, "indirect_pc_write", tags)
            target = int(ins.operands[0].imm) & 0xFFFFFFFF
            if conditional:
                result["side_exits"].append({"at": h(pc), "kind": "conditional_branch",
                                             "target": h(target)})
            else:
                transfer = {"at": h(pc), "kind": "branch", "target": target}
                break
        elif ins.id in (ARM_INS_BL, ARM_INS_BLX):
            if not conditional:
                return _unresolved(result, "unconditional_call", tags)
            result["side_exits"].append({"at": h(pc), "kind": "conditional_call"})
        elif ins.id == ARM_INS_BX:
            if not conditional:
                return _unresolved(result, "unconditional_bx", tags)
            result["side_exits"].append({"at": h(pc), "kind": "conditional_bx"})
        elif _is_stack_return(ins):
            if not conditional:
                return _unresolved(result, "stack_return", tags)
            result["side_exits"].append({"at": h(pc), "kind": "conditional_stack_return"})
        else:
            try:
                _read, written = ins.regs_access()
            except Exception:  # noqa: BLE001 - fail closed on any decoder doubt
                return _unresolved(result, "unmodeled_instruction", tags)
            if ARM_REG_PC in written:
                if not conditional:
                    return _unresolved(result, "indirect_pc_write", tags)
                result["side_exits"].append({"at": h(pc), "kind": "conditional_pc_write"})
        pc += 4

    prefix_range = f"prefix:{h(first['start'])}..{h(second['start'])}"
    if transfer is None:
        result["classification"] = FALLTHROUGH
        result["evidence"] = tags + [prefix_range, "straight_line_fallthrough_into_second_entry"]
        return result
    target = transfer["target"]
    result["transfer"] = {"at": transfer["at"], "kind": "branch", "target": h(target)}
    result["transfer_target"] = h(target)
    witness = f"unconditional_b:{transfer['at']}->{h(target)}"
    if target % 4:
        return _unresolved(result, "branch_target_unaligned", tags + [prefix_range, witness])
    if target == second["start"]:
        result["classification"] = TO_START
        result["evidence"] = tags + [prefix_range, witness, "target_is_second_entry_start"]
    elif second["start"] < target < second["end"]:
        result["classification"] = INTO_BODY
        result["evidence"] = tags + [prefix_range, witness, "target_inside_second_interval"]
    elif first["start"] <= target < second["start"]:
        reason = ("backward_branch_in_prefix" if target <= int(transfer["at"], 16)
                  else "forward_branch_within_prefix")
        return _unresolved(result, reason, tags + [prefix_range, witness])
    else:
        return _unresolved(result, "branch_leaves_shared_body", tags + [prefix_range, witness])
    return result


def _merge_union(intervals):
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return sum(end - start for start, end in merged)


def build_report(binary, inventory):
    binary, inventory = Path(binary), Path(inventory)
    if baseline.sha256(binary) != ELF_SHA256:
        raise DispositionError("Original ARM ELF SHA-256 mismatch")
    entries = baseline.get_entries(inventory)
    pairs = baseline.get_pairs(entries)
    if len(pairs) != EXPECTED_PAIRS:
        raise DispositionError("Unexpected number of overlap pairs: %d" % len(pairs))
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    md.detail = True
    with binary.open("rb") as stream:
        elf = ELFFile(stream)
        if elf["e_machine"] != "EM_ARM" or elf.elfclass != 32 or not elf.little_endian:
            raise DispositionError("Expected ELF32 little-endian ARM")
        reloc_sites = recursive.relocations(elf)

        def read_word(pc):
            return baseline.read_executable(elf, stream, pc, 4)[0]

        def read_range(start, size):
            data = baseline.read_executable(elf, stream, start, size)[0]
            if data is None:
                raise DispositionError("Interval outside file-backed executable segment")
            return data

        pair_rows, group_starts = [], defaultdict(set)
        for left, right in pairs:
            row = classify_pair(read_word, left, right, md)
            row["source_elf_sha256"] = ELF_SHA256
            row["shared_suffix_sha256"] = hashlib.sha256(
                read_range(right["start"], right["size"])).hexdigest()
            pair_rows.append(row)
            group_starts[left["end"]].update((left["start"], right["start"]))
        if len(group_starts) != EXPECTED_GROUPS:
            raise DispositionError("Unexpected number of co-terminal groups")
        by_start = {e["start"]: e for e in entries}
        groups = []
        for end, starts in sorted(group_starts.items()):
            members = [by_start[s] for s in sorted(starts)]
            base = members[0]["start"]
            visited = set()
            for entry in members:
                walked = recursive.walk(elf, stream, base, end, entry["start"], md, reloc_sites)
                visited.update(item["pc"] for item in walked["decoded"])
            declared_sum = sum(m["size"] for m in members)
            union = _merge_union((m["start"], m["end"]) for m in members)
            static = 4 * len(visited)
            group_pairs = [p for p in pair_rows if p["common_end"] == h(end)]
            groups.append({
                "common_end": h(end), "pair_count": len(group_pairs),
                "entries": [{"address": h(m["start"]), "size": m["size"],
                             "aliases": m["aliases"],
                             "interval_sha256": hashlib.sha256(
                                 read_range(m["start"], m["size"])).hexdigest()}
                            for m in members],
                "declared_sum_bytes": declared_sum, "declared_union_bytes": union,
                "double_counted_bytes": declared_sum - union,
                "static_decoded_from_entries_bytes": static,
                "unreached_declared_bytes": union - static,
                "needs_review": any(p["needs_review"] for p in group_pairs),
            })
    pair_rows.sort(key=lambda p: (p["first"], p["second"]))
    totals = {name: sum(g[name] for g in groups) for name in ACCOUNTING_FIELDS}
    counts = dict(sorted(Counter(p["classification"] for p in pair_rows).items()))
    return {
        "schema": SCHEMA, "stage": "B01", "issue": ISSUE,
        "source_elf_sha256": ELF_SHA256, "inventory_sha256": baseline.sha256(inventory),
        "pair_count": len(pair_rows), "group_count": len(groups),
        "class_counts": counts, "unresolved_pairs": counts.get(UNRESOLVED, 0),
        "pairs": pair_rows, "groups": groups, "byte_accounting": totals,
        "byte_accounting_note": (
            "declared_sum counts overlapping bytes several times and is not coverage; "
            "static_decoded_from_entries is recursive direct-edge A32 decode from the "
            "declared entries, not runtime reachability"),
        "runtime_reachability_proven": False,
        "semantic_certificates_issued": 0, "B01_done": False,
    }


def dumps(report):
    return json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _require(condition, message):
    if not condition:
        raise DispositionError(message)


def validate_disposition(report, entries=None, inventory_sha256=None):
    """Raise DispositionError unless the disposition is complete and honest."""
    _require(isinstance(report, dict), "report must be a JSON object")
    _require(report.get("schema") == SCHEMA and report.get("stage") == "B01"
             and report.get("issue") == ISSUE, "wrong schema, stage or issue")
    _require(report.get("source_elf_sha256") == ELF_SHA256, "ELF SHA-256 mismatch")
    if inventory_sha256 is not None:
        _require(report.get("inventory_sha256") == inventory_sha256,
                 "inventory SHA-256 mismatch")
    _require(report.get("B01_done") is False, "B01_done must be false")
    _require(report.get("semantic_certificates_issued") == 0,
             "semantic_certificates_issued must be 0")
    _require(report.get("runtime_reachability_proven") is False,
             "runtime_reachability_proven must be false")
    pairs = report.get("pairs")
    _require(isinstance(pairs, list), "pairs must be a list")
    seen = set()
    for pair in pairs:
        _require(isinstance(pair, dict), "pair must be an object")
        for field in PAIR_FIELDS:
            _require(field in pair, "pair %s/%s missing field %s"
                     % (pair.get("first"), pair.get("second"), field))
        key = (pair["first"], pair["second"])
        _require(key not in seen, "duplicate pair %s/%s" % key)
        seen.add(key)
        _require(pair["source_elf_sha256"] == ELF_SHA256,
                 "pair %s/%s ELF SHA-256 mismatch" % key)
        _require(pair["classification"] in CLASSES,
                 "pair %s/%s unknown classification" % key)
        _require(isinstance(pair["needs_review"], bool), "pair needs_review must be bool")
        if pair["classification"] == UNRESOLVED:
            _require(pair["needs_review"] is True,
                     "unresolved pair %s/%s must set needs_review" % key)
            _require(isinstance(pair["unresolved_reason"], str) and pair["unresolved_reason"],
                     "unresolved pair %s/%s needs a reason" % key)
        else:
            _require(pair["unresolved_reason"] is None,
                     "resolved pair %s/%s must not carry an unresolved_reason" % key)
        _require(isinstance(pair["evidence"], list) and pair["evidence"],
                 "pair %s/%s evidence must be a non-empty list" % key)
        for claim in FORBIDDEN_PAIR_CLAIMS:
            _require(pair[claim] is False, "pair %s/%s must not claim %s" % (key + (claim,)))
    if entries is not None:
        expected = {(h(a["start"]), h(b["start"])) for a, b in baseline.get_pairs(entries)}
        _require(seen == expected, "pair set mismatch: missing=%s unexpected=%s"
                 % (sorted(expected - seen), sorted(seen - expected)))
    else:
        _require(len(seen) == EXPECTED_PAIRS, "expected %d distinct pairs" % EXPECTED_PAIRS)
    _require(report.get("pair_count") == len(pairs), "pair count inconsistent")
    ends = {pair["common_end"] for pair in pairs}
    _require(report.get("group_count") == len(ends) == len(report.get("groups", [])),
             "group count inconsistent")
    counts = dict(sorted(Counter(p["classification"] for p in pairs).items()))
    _require(report.get("class_counts") == counts, "class count inconsistent")
    _require(report.get("unresolved_pairs") == counts.get(UNRESOLVED, 0),
             "unresolved count inconsistent")
    groups = report["groups"]
    for group in groups:
        _require(isinstance(group, dict) and all(f in group for f in GROUP_FIELDS),
                 "group missing a required field")
        _require(group["declared_sum_bytes"] - group["declared_union_bytes"]
                 == group["double_counted_bytes"], "group byte accounting inconsistent")
        _require(0 <= group["static_decoded_from_entries_bytes"] <= group["declared_union_bytes"]
                 <= group["declared_sum_bytes"], "group byte bounds inconsistent")
        _require(group["declared_union_bytes"] - group["static_decoded_from_entries_bytes"]
                 == group["unreached_declared_bytes"], "group byte accounting inconsistent")
    acc = report.get("byte_accounting")
    _require(isinstance(acc, dict) and all(f in acc for f in ACCOUNTING_FIELDS),
             "byte_accounting missing a field")
    for name in ACCOUNTING_FIELDS:
        _require(acc[name] == sum(g[name] for g in groups),
                 "byte accounting %s does not match the groups" % name)
    _require(acc["declared_sum_bytes"] - acc["declared_union_bytes"]
             == acc["double_counted_bytes"], "byte accounting inconsistent")
    _require(acc["static_decoded_from_entries_bytes"] <= acc["declared_union_bytes"],
             "byte accounting: decoded bytes exceed the declared union")
    if entries is not None:
        by_start = {h(e["start"]): e for e in entries}
        involved = sorted({a for pair in pairs for a in (pair["first"], pair["second"])})
        _require(all(a in by_start for a in involved), "pair references unknown entry")
        sizes = [by_start[a] for a in involved]
        _require(acc["declared_sum_bytes"] == sum(e["size"] for e in sizes),
                 "byte accounting declared sum differs from the inventory")
        _require(acc["declared_union_bytes"] == _merge_union(
            (e["start"], e["end"]) for e in sizes),
            "byte accounting declared union differs from the inventory")


def main(argv=None):
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=root / "src/lib/armeabi/libgl2jni.so")
    parser.add_argument("--inventory", type=Path, default=root / "docs/RE_FUNCTION_INVENTORY.csv")
    parser.add_argument("--output", type=Path, help="write the disposition JSON here")
    parser.add_argument("--validate", type=Path,
                        help="validate an existing disposition instead of generating one")
    args = parser.parse_args(argv)
    try:
        if args.validate:
            report = json.loads(args.validate.read_text(encoding="utf-8"))
            validate_disposition(report, entries=baseline.get_entries(args.inventory),
                                 inventory_sha256=baseline.sha256(args.inventory))
            print("B01_OVERLAP_DISPOSITION_VALID=1")
            return 0
        report = build_report(args.binary, args.inventory)
        validate_disposition(report, entries=baseline.get_entries(args.inventory),
                             inventory_sha256=baseline.sha256(args.inventory))
    except (DispositionError, ValueError, OSError) as error:
        parser.exit(2, "B01_OVERLAP_DISPOSITION_REJECTED: %s\n" % error)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(dumps(report), encoding="utf-8")
    print("B01_OVERLAP_PAIRS=%d" % report["pair_count"])
    print("B01_OVERLAP_GROUPS=%d" % report["group_count"])
    print("B01_OVERLAP_CLASSES=" + json.dumps(report["class_counts"], sort_keys=True))
    print("B01_OVERLAP_UNRESOLVED=%d" % report["unresolved_pairs"])
    print("B01_OVERLAP_DOUBLE_COUNTED_BYTES=%d" % report["byte_accounting"]["double_counted_bytes"])
    print("B01_SEMANTIC_CERTIFICATES_NEW=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
