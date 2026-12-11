#!/usr/bin/env python3
"""B01 / issue #494: stack-return proofs and external-boundary dispositions.

For the 21 declared entries of the 9 co-terminal groups it runs the static stack
discipline analysis (``b01_stack_discipline``) and then classifies each unique
edge that leaves a group (the 6 direct out-of-group branches and 4 external calls
of the earlier recursion = 5 unique edges):

  * a ``BL`` to a declared entry is proven only if the callee's own returns are all
    proven (so the "callee preserves sp and r4-r11" assumption is discharged);
  * a ``B`` into another group is proven only if every return reached in the
    target group, entered from the same entry, is proven (shared epilogue).

STATIC evidence under stated assumptions; it proves nothing about the callee's
data effects, runtime reachability or semantics, and issues no certificate.
"""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from elftools.elf.elffile import ELFFile

import b01_overlap_elf_evidence as baseline
import b01_stack_discipline as sd

SCHEMA = 1
ISSUE = 494
ELF_SHA256 = baseline.PINNED_ELF_SHA
EXPECTED_ENTRIES = 21
EXPECTED_UNIQUE_BOUNDARIES = 5
EXPECTED_BOUNDARY_OCCURRENCES = 10
EXPECTED_RETURNS = {"pop_pc": 28, "bx_lr": 52}

CALL_PROVEN = "call_to_declared_entry_stack_contract_proven"
BRANCH_PROVEN = "branch_into_group_body_shared_epilogue_proven"
UNRESOLVED = "unresolved"
CLASSES = (CALL_PROVEN, BRANCH_PROVEN, UNRESOLVED)
ASSUMPTIONS = {
    "stores_through_other_pointers_do_not_alias_the_stack": True,
    "indirect_edges_followed": False,
    "calls_to_undeclared_targets_preserve_sp_r4_r11_and_stack": True,
    "callee_data_effects_proven": False,
}
ENTRY_FIELDS = ("entry", "group_end", "visited", "returns", "unresolved", "conflicts")
RETURN_FIELDS = ("site", "kind", "conditional", "verdict", "problems", "sp_at_return",
                 "return_slot_token", "callee_saved_not_restored")
BOUNDARY_FIELDS = ("from", "to", "kind", "occurrences", "classification", "evidence",
                   "target_group_end", "target_is_declared_entry", "target_aliases",
                   "needs_review", "callee_data_effects_proven", "runtime_reachability_proven")


class ContractError(ValueError):
    pass


def h(value):
    return f"{value:08x}"


def _groups(entries):
    pairs = baseline.get_pairs(entries)
    if len(pairs) != 15:
        raise ContractError("Unexpected number of overlap pairs: %d" % len(pairs))
    groups = defaultdict(set)
    for left, right in pairs:
        if left["end"] != right["end"]:
            raise ContractError("Non co-terminal overlap")
        groups[left["end"]].update((left["start"], right["start"]))
    if len(groups) != 9:
        raise ContractError("Unexpected number of groups")
    return {end: (min(starts), sorted(starts)) for end, starts in sorted(groups.items())}


def _all_proven(result):
    return bool(result["returns"]) and not result["conflicts"] and not result["unresolved"] \
        and all(r["verdict"] == sd.PROVEN for r in result["returns"])


def classify_boundary(edge, occurrences, own_results, groups, declared, extended):
    """Return ``(classification, evidence, needs_review)`` for one unique edge.

    ``own_results`` maps entry -> analysis in its own group; ``extended(entry,
    target_end)`` runs the analysis for a window of own group + target group.
    """
    target = int(edge["to"], 16)
    owner = next(((end, lo) for end, (lo, _s) in groups.items() if lo <= target < end), None)
    if edge["kind"] == "call":
        if target not in declared or owner is None:
            return UNRESOLVED, {"reason": "call_target_is_not_a_declared_entry_of_an_analyzed_group"}, True
        callee = own_results.get(target)
        if callee is None:
            return UNRESOLVED, {"reason": "callee_not_analyzed"}, True
        has_calls = any(e["kind"] == "call" for e in callee["edges"])
        if _all_proven(callee) and not has_calls:
            return CALL_PROVEN, {
                "callee_entry": h(target), "callee_returns": len(callee["returns"]),
                "callee_returns_all_proven": True, "callee_makes_calls": False,
                "discharges": "callee preserves sp and r4-r11 on every analysed return path"}, False
        return UNRESOLVED, {"reason": "callee_stack_contract_not_proven",
                            "callee_makes_calls": has_calls}, True
    if owner is None:
        return UNRESOLVED, {"reason": "branch_target_outside_the_analyzed_groups"}, True
    target_end, target_lo = owner
    reached, problems = [], []
    for occurrence in occurrences:
        result = extended(int(occurrence["entry"], 16), target_end)
        inside = [r for r in result["returns"] if target_lo <= int(r["site"], 16) < target_end]
        if not inside:
            problems.append({"entry": occurrence["entry"], "reason": "no_return_reached_in_target_group"})
        elif result["conflicts"] or any(r["verdict"] != sd.PROVEN for r in result["returns"]):
            problems.append({"entry": occurrence["entry"], "reason": "return_not_proven_through_the_branch"})
        reached.append({"entry": occurrence["entry"],
                        "returns_in_target_group": [r["site"] for r in inside]})
    if problems:
        return UNRESOLVED, {"reason": "shared_epilogue_not_proven", "problems": problems}, True
    return BRANCH_PROVEN, {"target_group_end": h(target_end), "entries_checked": reached,
                           "every_return_reached_through_the_branch_is_proven": True}, False


def build_report(binary, inventory):
    binary, inventory = Path(binary), Path(inventory)
    if baseline.sha256(binary) != ELF_SHA256:
        raise ContractError("Original ARM ELF SHA-256 mismatch")
    entries = baseline.get_entries(inventory)
    groups = _groups(entries)
    declared = {e["start"]: e for e in entries}
    decoder = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    decoder.detail = True
    with binary.open("rb") as stream:
        elf = ELFFile(stream)
        if elf["e_machine"] != "EM_ARM" or elf.elfclass != 32 or not elf.little_endian:
            raise ContractError("Expected ELF32 little-endian ARM")
        text = elf.get_section_by_name(".text")
        base, data = int(text["sh_addr"]), text.data()

        def read_word(pc):
            off = pc - base
            return data[off:off + 4] if 0 <= off <= len(data) - 4 else None

        own, rows = {}, []
        for end, (lo, starts) in groups.items():
            for start in starts:
                result = sd.analyze_entry(read_word, [(lo, end)], start, decoder)
                own[start] = result
                rows.append({"entry": h(start), "group_end": h(end), "visited": result["visited"],
                             "returns": result["returns"], "unresolved": result["unresolved"],
                             "conflicts": result["conflicts"]})
        group_of = {s: end for end, (lo, starts) in groups.items() for s in starts}
        leaving = defaultdict(list)
        for start, result in own.items():
            lo, end = groups[group_of[start]][0], group_of[start]
            for edge in result["edges"]:
                if not (lo <= int(edge["to"], 16) < end):
                    leaving[(edge["from"], edge["to"], edge["kind"])].append({
                        "entry": h(start), "sp": edge["sp"],
                        "lr_unmodified": edge["lr_unmodified"],
                        "frame": [list(slot) for slot in edge["frame"]]})
        cache = {}

        def extended(entry, target_end):
            key = (entry, target_end)
            if key not in cache:
                own_end = group_of[entry]
                windows = [(groups[own_end][0], own_end),
                           (groups[target_end][0], target_end)]
                cache[key] = sd.analyze_entry(read_word, windows, entry, decoder)
            return cache[key]

        boundaries = []
        for (src, dst, kind), occurrences in sorted(leaving.items()):
            edge = {"from": src, "to": dst, "kind": kind}
            klass, evidence, review = classify_boundary(
                edge, sorted(occurrences, key=lambda o: o["entry"]), own, groups, declared, extended)
            target = int(dst, 16)
            owner = next((end for end, (lo, _s) in groups.items() if lo <= target < end), None)
            boundaries.append({
                "from": src, "to": dst, "kind": kind,
                "occurrences": sorted(occurrences, key=lambda o: o["entry"]),
                "classification": klass, "evidence": evidence,
                "target_group_end": h(owner) if owner is not None else None,
                "target_is_declared_entry": target in declared,
                "target_aliases": declared[target]["aliases"] if target in declared else [],
                "needs_review": review, "callee_data_effects_proven": False,
                "runtime_reachability_proven": False})
    rows.sort(key=lambda r: r["entry"])
    return {
        "schema": SCHEMA, "stage": "B01", "issue": ISSUE,
        "source_elf_sha256": ELF_SHA256, "inventory_sha256": baseline.sha256(inventory),
        "assumptions": dict(ASSUMPTIONS), "entries": rows,
        "return_summary": _return_summary(rows),
        "boundaries": boundaries, "boundary_counts": _boundary_counts(boundaries),
        "confirmed_runtime_callers": 0, "semantic_certificates_issued": 0, "B01_done": False,
    }


def _return_summary(rows):
    summary = {}
    for kind in ("pop_pc", "bx_lr"):
        items = [(r["entry"], x) for r in rows for x in r["returns"] if x["kind"] == kind]
        summary[kind] = {
            "occurrences": len(items),
            "unique_sites": len({x["site"] for _e, x in items}),
            "proven": sum(1 for _e, x in items if x["verdict"] == sd.PROVEN),
            "unresolved": sum(1 for _e, x in items if x["verdict"] != sd.PROVEN)}
    return summary


def _boundary_counts(boundaries):
    return {"unique": len(boundaries),
            "occurrences": sum(len(b["occurrences"]) for b in boundaries),
            "by_class": dict(sorted(Counter(b["classification"] for b in boundaries).items()))}


def dumps(report):
    return json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _require(condition, message):
    if not condition:
        raise ContractError(message)


def validate_contracts(report):
    """Raise ContractError unless the report is complete, consistent and honest."""
    _require(isinstance(report, dict), "report must be a JSON object")
    _require(report.get("schema") == SCHEMA and report.get("stage") == "B01"
             and report.get("issue") == ISSUE, "wrong schema, stage or issue")
    _require(report.get("source_elf_sha256") == ELF_SHA256, "ELF SHA-256 mismatch")
    _require(report.get("B01_done") is False, "B01_done must be false")
    _require(report.get("semantic_certificates_issued") == 0,
             "semantic_certificates_issued must be 0")
    _require(report.get("confirmed_runtime_callers") == 0, "confirmed_runtime_callers must be 0")
    assumptions = report.get("assumptions")
    _require(isinstance(assumptions, dict)
             and assumptions.get("callee_data_effects_proven") is False
             and assumptions.get("indirect_edges_followed") is False,
             "assumptions must keep data effects and indirect edges unproven")
    rows = report.get("entries")
    _require(isinstance(rows, list) and len(rows) == EXPECTED_ENTRIES,
             "expected %d entries" % EXPECTED_ENTRIES)
    seen = set()
    for row in rows:
        _require(isinstance(row, dict) and all(f in row for f in ENTRY_FIELDS),
                 "entry row missing a field")
        _require(row["entry"] not in seen, "duplicate entry %s" % row["entry"])
        seen.add(row["entry"])
        for ret in row["returns"]:
            _require(all(f in ret for f in RETURN_FIELDS),
                     "return %s/%s missing a field" % (row["entry"], ret.get("site")))
            _require(ret["verdict"] in (sd.PROVEN, sd.UNRESOLVED), "unknown return verdict")
            _require((ret["verdict"] == sd.PROVEN) == (not ret["problems"]),
                     "return %s/%s verdict inconsistent with its problems"
                     % (row["entry"], ret["site"]))
            if ret["verdict"] == sd.PROVEN:
                _require(ret["return_slot_token"] == "lr_0" and ret["sp_at_return"] == 0
                         and not ret["callee_saved_not_restored"],
                         "return %s/%s is marked proven without the evidence" % (row["entry"], ret["site"]))
    _require(report.get("return_summary") == _return_summary(rows),
             "return_summary inconsistent with the entries")
    summary = report["return_summary"]
    for kind, expected in EXPECTED_RETURNS.items():
        _require(summary[kind]["occurrences"] == expected,
                 "expected %d %s returns" % (expected, kind))
    boundaries = report.get("boundaries")
    _require(isinstance(boundaries, list), "boundaries must be a list")
    keys = set()
    for b in boundaries:
        _require(isinstance(b, dict) and all(f in b for f in BOUNDARY_FIELDS),
                 "boundary missing a field")
        key = (b["from"], b["to"], b["kind"])
        _require(key not in keys, "duplicate boundary %s" % (key,))
        keys.add(key)
        _require(b["classification"] in CLASSES, "boundary %s unknown classification" % (key,))
        _require(b["callee_data_effects_proven"] is False
                 and b["runtime_reachability_proven"] is False,
                 "boundary %s must not claim data effects or reachability" % (key,))
        proven = b["classification"] != UNRESOLVED
        _require(b["needs_review"] is (not proven),
                 "boundary %s needs_review inconsistent with its class" % (key,))
        _require(isinstance(b["occurrences"], list) and b["occurrences"],
                 "boundary %s has no occurrences" % (key,))
        if b["classification"] == CALL_PROVEN:
            _require(b["kind"] == "call" and b["target_is_declared_entry"],
                     "boundary %s call class requires a call to a declared entry" % (key,))
            _require(b["evidence"].get("callee_returns_all_proven") is True,
                     "boundary %s call class requires proven callee returns" % (key,))
        if b["classification"] == BRANCH_PROVEN:
            _require(b["kind"] == "branch" and b["target_group_end"] is not None,
                     "boundary %s branch class requires a branch into a group" % (key,))
            _require(b["evidence"].get("every_return_reached_through_the_branch_is_proven") is True,
                     "boundary %s branch class requires proven epilogue returns" % (key,))
    _require(len(boundaries) == EXPECTED_UNIQUE_BOUNDARIES,
             "expected %d unique boundaries" % EXPECTED_UNIQUE_BOUNDARIES)
    _require(report.get("boundary_counts") == _boundary_counts(boundaries),
             "boundary_counts inconsistent with the boundaries")
    _require(report["boundary_counts"]["occurrences"] == EXPECTED_BOUNDARY_OCCURRENCES,
             "expected %d boundary occurrences" % EXPECTED_BOUNDARY_OCCURRENCES)


def main(argv=None):
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=root / "src/lib/armeabi/libgl2jni.so")
    parser.add_argument("--inventory", type=Path, default=root / "docs/RE_FUNCTION_INVENTORY.csv")
    parser.add_argument("--output", type=Path, help="write the contracts JSON here")
    parser.add_argument("--validate", type=Path, help="validate an existing JSON")
    args = parser.parse_args(argv)
    try:
        if args.validate:
            validate_contracts(json.loads(args.validate.read_text(encoding="utf-8")))
            print("B01_BOUNDARY_CONTRACTS_VALID=1")
            return 0
        report = build_report(args.binary, args.inventory)
        validate_contracts(report)
    except (ContractError, ValueError, OSError) as error:
        parser.exit(2, "B01_BOUNDARY_CONTRACTS_REJECTED: %s\n" % error)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(dumps(report), encoding="utf-8")
    print("B01_STACK_RETURNS=" + json.dumps(report["return_summary"], sort_keys=True))
    print("B01_BOUNDARIES=" + json.dumps(report["boundary_counts"], sort_keys=True))
    print("B01_SEMANTIC_CERTIFICATES_NEW=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
