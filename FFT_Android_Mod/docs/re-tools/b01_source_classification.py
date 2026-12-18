#!/usr/bin/env python3
"""B01 / issue #489: code-vs-data classification of the 2,126 A32 reference sources.

Each source (a linear-sweep ``BL``/``B`` candidate in ``.text``) is classified with
STATIC flow evidence: recursive descent of direct A32 edges from every declared
even-address entry, with and without the assumption that calls return, plus the
words read by ``ldr rX, [pc, #n]`` (literal data). The result is structural: it
does not prove runtime reachability, model generic indirect or Thumb edges,
confirm live callers, or certify any function. A separate pinned evidence
layer covers only the reviewed #731 dispatch cases. No semantic certificate is issued.
"""
import argparse
import hashlib
import json
import re
from collections import Counter, deque
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from capstone.arm import (
    ARM_CC_AL, ARM_CC_INVALID, ARM_INS_ADD, ARM_INS_B, ARM_INS_BL, ARM_INS_BLX, ARM_INS_BX,
    ARM_INS_CMP, ARM_INS_LDM, ARM_INS_LDR, ARM_INS_POP, ARM_OP_IMM, ARM_OP_MEM, ARM_OP_REG,
    ARM_REG_INVALID, ARM_REG_PC, ARM_SFT_LSL,
)
from elftools.elf.elffile import ELFFile

import b01_overlap_cfg_callers as callers
import b01_overlap_elf_evidence as baseline
import b01_source_evidence_filter as source_filter

SCHEMA = 1
ISSUE = 489
ELF_SHA256 = baseline.PINNED_ELF_SHA
EXPECTED_TOTAL = 2126
POINTER_PROOF = Path(__file__).resolve().parent.parent / "re-results" / "B01_POINTER_TABLE_EDGES_731.json"
POINTER_PROOF_SHA256 = "89c96e8bae32184836dff70f847d7179392d975c2fe0f8cdd01cbe3618d587cb"

DIRECT = "code_reached_direct_cfg"
ASSUMED = "code_reached_assuming_call_return"
LITERAL = "literal_pool_word"
CONFLICT = "conflict_code_reach_and_literal_load"
UNREACHED = "unreached_unresolved"
POINTER = "code_reached_via_reviewed_pointer_dispatch"
PREDISPATCH_RESIDUE = (UNREACHED, POINTER)
CLASSES = (DIRECT, ASSUMED, LITERAL, CONFLICT, UNREACHED, POINTER)
CLASS_RULES = {
    DIRECT: {"proof_type": "recursive_descent_direct_edges_from_declared_A32_entry",
             "unknown_edge": None, "needs_review": False},
    ASSUMED: {"proof_type": "recursive_descent_assuming_call_return_from_declared_A32_entry",
              "unknown_edge": "call_return_assumed", "needs_review": True},
    LITERAL: {"proof_type": "pc_relative_ldr_literal_load_from_reached_code",
              "unknown_edge": None, "needs_review": False},
    CONFLICT: {"proof_type": "code_reach_and_literal_load_conflict",
               "unknown_edge": "code_or_data_interpretation_unresolved", "needs_review": True},
    POINTER: {"proof_type": "reviewed_b01_731_got_relocation_dispatch",
              "unknown_edge": "bounded_dispatch_valid_indices_and_call_return",
              "needs_review": True},
    UNREACHED: {"proof_type": "no_direct_edge_from_declared_A32_entries",
                "unknown_edge": "indirect_thumb_or_data_unresolved", "needs_review": True},
}
PARTITIONS = ("inventory_gap", "inventory_owned")
ROW_FIELDS = ("source_addr", "target", "opcode_hex", "mnemonic", "owner", "owners",
              "inventory_partition", "classification", "proof_type", "unknown_edge",
              "witness_entry", "witness_pred", "literal_load_site",
              "original_elf_sha256", "needs_review", "runtime_proven")
HEX8 = re.compile(r"[0-9a-f]{8}\Z")
HEX_OPCODE = re.compile(r"[0-9a-f]{8}\Z")


class ClassificationError(ValueError):
    pass


def h(value):
    return f"{value:08x}"


def descend(read_word, lo, hi, entries, md, assume_call_return):
    """Recursive descent of direct A32 edges inside ``[lo, hi)``.

    Returns ``(reached, literal)``: ``reached[pc] = (root_entry, predecessor)``
    (``predecessor`` is ``None`` for an entry) and ``literal[slot] = load_pc`` for
    every word read by ``ldr rX, [pc, #imm]`` from reached code. ``entries`` is a
    list of dicts with ``start``; odd (Thumb) or out-of-range entries are ignored.
    """
    reached, literal, queue = {}, {}, deque()

    def add(target, root, predecessor):
        if lo <= target < hi and target % 4 == 0 and target not in reached:
            reached[target] = (root, predecessor)
            queue.append(target)

    for start in sorted(e["start"] for e in entries):
        if start % 2 == 0:
            add(start, start, None)
    while queue:
        pc = queue.popleft()
        root = reached[pc][0]
        raw = read_word(pc)
        decoded = list(md.disasm(raw, pc)) if raw is not None and len(raw) == 4 else []
        if len(decoded) != 1 or decoded[0].size != 4:
            del reached[pc]  # an unreadable/undecodable slot is not evidence of code
            continue
        ins = decoded[0]
        conditional = ins.cc not in (ARM_CC_AL, ARM_CC_INVALID)
        immediate = bool(ins.operands) and ins.operands[0].type == ARM_OP_IMM
        if ins.id == ARM_INS_B and immediate:
            add(ins.operands[0].imm & 0xFFFFFFFF, root, pc)
            if conditional:
                add(pc + 4, root, pc)
        elif ins.id == ARM_INS_BL and immediate:
            add(ins.operands[0].imm & 0xFFFFFFFF, root, pc)
            if assume_call_return or conditional:
                add(pc + 4, root, pc)
        elif ins.id in (ARM_INS_BL, ARM_INS_BLX):
            if assume_call_return or conditional:
                add(pc + 4, root, pc)
        elif ins.id == ARM_INS_BX or _is_stack_return(ins):
            if conditional:
                add(pc + 4, root, pc)
        else:
            _read, written = ins.regs_access()
            if ARM_REG_PC in written:
                if conditional:
                    add(pc + 4, root, pc)
                    limit = _guarded_table_limit(ins, pc, read_word, md)
                    if limit is not None:
                        for index in range(limit + 1):
                            add(pc + 8 + 4 * index, root, pc)
            else:
                add(pc + 4, root, pc)
                if ins.id == ARM_INS_LDR and len(ins.operands) >= 2:
                    operand = ins.operands[1]
                    # [pc, rN] also has disp == 0. Its slot depends on rN.
                    if (operand.type == ARM_OP_MEM and operand.mem.base == ARM_REG_PC
                            and operand.mem.index == ARM_REG_INVALID and not ins.writeback):
                        literal.setdefault((pc + 8 + operand.mem.disp) & 0xFFFFFFFF, pc)
    return reached, literal


def _guarded_table_limit(ins, pc, read_word, md):
    """Inclusive index limit of a bounded ARM branch-table dispatch, or ``None``.

    The idiom is ``cmp rN, #limit`` (unconditional) immediately followed by a
    conditional ``add pc, pc, rN, lsl #2``: ``limit + 1`` finite slots starting
    at ``pc + 8``, each holding a direct ``b``/``bl`` (decoded and followed like
    any other reached instruction once added as a root-threaded edge here).
    Anything else about ``rN`` at that point is a separate, unresolved question.
    """
    if ins.id != ARM_INS_ADD or len(ins.operands) != 3:
        return None
    dst, base, index = ins.operands
    if not (dst.type == ARM_OP_REG and dst.reg == ARM_REG_PC
            and base.type == ARM_OP_REG and base.reg == ARM_REG_PC
            and index.type == ARM_OP_REG
            and index.shift.type == ARM_SFT_LSL and index.shift.value == 2):
        return None
    raw = read_word(pc - 4)
    if raw is None or len(raw) != 4:
        return None
    guard = list(md.disasm(raw, pc - 4))
    if len(guard) != 1 or guard[0].size != 4:
        return None
    guard = guard[0]
    if (guard.id != ARM_INS_CMP or guard.cc not in (ARM_CC_AL, ARM_CC_INVALID)
            or len(guard.operands) != 2):
        return None
    reg, imm = guard.operands
    if not (reg.type == ARM_OP_REG and reg.reg == index.reg
            and imm.type == ARM_OP_IMM and imm.imm >= 0):
        return None
    return imm.imm


def _is_stack_return(ins):
    listed = ins.op_str.replace("{", " ").replace("}", " ").replace(",", " ").split()
    return "pc" in listed and (ins.id == ARM_INS_POP or ins.id == ARM_INS_LDM)


def classify_source(address, strict, assumed, literal):
    """Return ``(classification, witness, literal_load_site)`` (first rule that matches)."""
    in_code, in_literal = address in assumed, address in literal
    if in_code and in_literal:
        return CONFLICT, assumed[address], literal[address]
    if address in strict:
        return DIRECT, strict[address], None
    if in_code:
        return ASSUMED, assumed[address], None
    if in_literal:
        return LITERAL, None, literal[address]
    return UNREACHED, None, None


def source_candidates(binary, inventory):
    """The linear-sweep A32 reference sources, owners from the INVENTORY intervals only.

    Deliberately independent of the v3 checkpoints in ``re-results``: those change
    with every automated batch and must not make this artifact stale.
    """
    entries = baseline.get_entries(inventory)
    pairs = baseline.get_pairs(entries)
    if len(pairs) != 15:
        raise ClassificationError("Canonical overlap pair count drift")
    targets = {x["start"] for pair in pairs for x in pair}
    decoder = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    decoder.detail = True
    with Path(binary).open("rb") as stream:
        incoming, _scanned = callers.candidate_callers(
            ELFFile(stream), stream, targets, decoder, max_witnesses=100000)
    starts = [x["start"] for x in entries]
    max_end_prefix, max_end = [], 0
    for row in entries:
        max_end = max(max_end, row["end"])
        max_end_prefix.append(max_end)
    out = []
    for target, data in sorted(incoming.items()):
        if len(data["witnesses"]) != data["total"]:
            raise ClassificationError("Full source evidence truncated")
        for witness in data["witnesses"]:
            address = int(witness["source"], 16)
            owners = sorted(h(o["start"]) for o in source_filter.candidate_owners(
                entries, address, starts, max_end_prefix))
            out.append({"source": witness["source"], "target": witness["target"],
                        "opcode": witness["instruction_hex"],
                        "mnemonic": witness["mnemonic"], "owners": owners})
    return out


def pointer_witnesses(path=None):
    """Read only the exact, independently reviewed #731 evidence snapshot."""
    path = POINTER_PROOF if path is None else path
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ClassificationError("Cannot read pinned #731 pointer evidence") from exc
    _require(hashlib.sha256(raw).hexdigest() == POINTER_PROOF_SHA256,
             "#731 pointer evidence SHA-256 mismatch")
    proof = json.loads(raw)
    _require(proof["original_elf_sha256"] == ELF_SHA256 and proof["issue"] == 731,
             "#731 pointer evidence identity mismatch")
    hidden = next(d for d in proof["dispatch_resolutions"] if d["site"] == "000845b0")
    _require(hidden["resolved"] and hidden["concrete_target"] == "0008eb34"
             and hidden["caller_dynsym"]["start"] == "00084560"
             and hidden["chain"][-1]["mem_addr"] == "0034318c",
             "#731 hidden-entry dispatch evidence mismatch")
    result = {}
    for row in proof["verdicts"]:
        source = row["source_addr"]
        key = (source, row["target"])
        edge = row["edge"]
        _require(row["verdict"] == "proven" and source != "002ca89c"
                 and key not in result and row["function"] == edge["target"],
                 "#731 pointer evidence contains an invalid verdict")
        # One EHABI interval contains two distinct CFG roots. The latter
        # is reached by vorbis_analysis through mapping0's forward slot,
        # not by the inverse dispatch from vorbis_synthesis.
        if row["function"] == "0008e634" and int(source, 16) >= 0x8eb34:
            result[key] = {"function": hidden["concrete_target"], "dispatch_site": hidden["site"]}
        else:
            result[key] = {"function": row["function"], "dispatch_site": edge["site"]}
    _require(len(result) == 32, "#731 pointer evidence must cover exactly 32 pairs")
    return result


def build_report(binary, inventory):
    binary, inventory = Path(binary), Path(inventory)
    if baseline.sha256(binary) != ELF_SHA256:
        raise ClassificationError("Original ARM ELF SHA-256 mismatch")
    candidates = source_candidates(binary, inventory)
    if len(candidates) != EXPECTED_TOTAL:
        raise ClassificationError("Unexpected number of A32 reference sources: %d"
                                  % len(candidates))
    entries = baseline.get_entries(inventory)
    decoder = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    decoder.detail = True
    with binary.open("rb") as stream:
        elf = ELFFile(stream)
        if elf["e_machine"] != "EM_ARM" or elf.elfclass != 32 or not elf.little_endian:
            raise ClassificationError("Expected ELF32 little-endian ARM")
        text = elf.get_section_by_name(".text")
        if text is None:
            raise ClassificationError("ELF has no .text section")
        base, data = int(text["sh_addr"]), text.data()
        lo, hi = base, base + len(data)

        def read_word(pc):
            offset = pc - base
            return data[offset:offset + 4] if 0 <= offset <= len(data) - 4 else None

        strict, _ = descend(read_word, lo, hi, entries, decoder, False)
        assumed, literal = descend(read_word, lo, hi, entries, decoder, True)
    pointer = pointer_witnesses()
    reached_by = {}
    for function in sorted({w["function"] for w in pointer.values()}):
        reached_by[function], _ = descend(
            read_word, lo, hi, [{"start": int(function, 16)}], decoder, True)
    for (source, _), w in pointer.items():
        _require(int(source, 16) in reached_by[w["function"]],
                 "#731 witness function has no CFG path to %s" % source)
        # Transitive floor dispatches must be reachable inside the inverse
        # mapping function; mapping call sites use the declared-entry descent.
        caller_slots = reached_by["0008e634"] if w["function"] in ("00088d70", "000890ec") else assumed
        _require(int(w["dispatch_site"], 16) in caller_slots,
                 "#731 dispatch site is not reachable for %s" % source)
    rows = []
    for item in candidates:
        address = int(item["source"], 16)
        if (read_word(address) or b"").hex() != item["opcode"]:
            raise ClassificationError("Opcode differs from the ELF bytes at %s" % item["source"])
        klass, witness, load_site = classify_source(address, strict, assumed, literal)
        proof = pointer.get((item["source"], item["target"]))
        if proof is not None:
            _require(klass == UNREACHED and not item["owners"],
                     "#731 proof must refer to a previously unresolved inventory gap")
            klass = POINTER
        rule = CLASS_RULES[klass]
        owners = item["owners"]
        rows.append({
            "source_addr": item["source"], "target": item["target"],
            "opcode_hex": item["opcode"], "mnemonic": item["mnemonic"],
            "owner": owners[-1] if owners else None, "owners": owners,
            "inventory_partition": "inventory_owned" if owners else "inventory_gap",
            "classification": klass, "proof_type": rule["proof_type"],
            "unknown_edge": rule["unknown_edge"],
            "witness_entry": h(witness[0]) if witness else None,
            "witness_pred": h(witness[1]) if witness and witness[1] is not None else None,
            "literal_load_site": h(load_site) if load_site is not None else None,
            "original_elf_sha256": ELF_SHA256,
            "needs_review": rule["needs_review"], "runtime_proven": False,
        })
        if proof is not None:
            rows[-1]["pointer_dispatch_731"] = proof
    rows.sort(key=lambda r: r["source_addr"])
    return {
        "schema": SCHEMA, "stage": "B01", "issue": ISSUE,
        "source_elf_sha256": ELF_SHA256, "inventory_sha256": baseline.sha256(inventory),
        "total_sources": len(rows),
        "class_counts": _counts(rows), "partition_counts": _partition_counts(rows),
        "partition_by_class": _cross(rows),
        "assumptions": {
            "call_return": "assumed only in the code_reached_assuming_call_return tier",
            "thumb_edges_modeled": False, "indirect_edges_resolved": False,
            "reviewed_pointer_evidence_731_sha256": POINTER_PROOF_SHA256,
            "bounded_branch_tables_modeled":
                "cmp rN,#limit (AL) + conditional add pc,pc,rN,lsl#2: the limit+1 "
                "slots at pc+8.. are decoded and followed like any other direct edge; "
                "unbounded or register-only indirect jumps/calls remain unresolved",
            "literal_loads_modeled": "word loads ldr rX, [pc, #imm] from reached code only"},
        "descent": {"entries_used": sum(1 for e in entries if e["start"] % 2 == 0),
                    "reached_slots_strict": len(strict), "reached_slots_assumed": len(assumed),
                    "literal_slots": len(literal)},
        "sources": rows,
        "confirmed_runtime_callers": 0, "semantic_certificates_issued": 0, "B01_done": False,
    }


def _counts(rows):
    return dict(sorted(Counter(r["classification"] for r in rows).items()))


def _partition_counts(rows):
    return dict(sorted(Counter(r["inventory_partition"] for r in rows).items()))


def _cross(rows):
    cross = {}
    for row in rows:
        cell = cross.setdefault(row["inventory_partition"], Counter())
        cell[row["classification"]] += 1
    return {key: dict(sorted(value.items())) for key, value in sorted(cross.items())}


def dumps(report):
    return json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _require(condition, message):
    if not condition:
        raise ClassificationError(message)


def validate_classification(report, candidates=None):
    """Raise ClassificationError unless the classification is complete and honest.

    ``candidates`` is an optional set of ``(source, target)`` pairs recomputed from
    the ELF; when given, the table must match it exactly.
    """
    _require(isinstance(report, dict), "report must be a JSON object")
    _require(report.get("schema") == SCHEMA and report.get("stage") == "B01"
             and report.get("issue") == ISSUE, "wrong schema, stage or issue")
    _require(report.get("source_elf_sha256") == ELF_SHA256, "ELF SHA-256 mismatch")
    _require(report.get("B01_done") is False, "B01_done must be false")
    _require(report.get("semantic_certificates_issued") == 0,
             "semantic_certificates_issued must be 0")
    _require(report.get("confirmed_runtime_callers") == 0,
             "confirmed_runtime_callers must be 0")
    rows = report.get("sources")
    _require(isinstance(rows, list), "sources must be a list")
    _require(report.get("assumptions", {}).get("reviewed_pointer_evidence_731_sha256")
             == POINTER_PROOF_SHA256, "#731 evidence provenance missing or inconsistent")
    _require(report["assumptions"].get("thumb_edges_modeled") is False
             and report["assumptions"].get("indirect_edges_resolved") is False,
             "generic indirect or Thumb edges remain unresolved")
    pointer = pointer_witnesses()
    seen, pairs, observed_pointer = set(), set(), set()
    for row in rows:
        _require(isinstance(row, dict), "source row must be an object")
        for field in ROW_FIELDS:
            _require(field in row, "row %s missing field %s" % (row.get("source_addr"), field))
        address = row["source_addr"]
        _require(isinstance(address, str) and HEX8.fullmatch(address),
                 "invalid source address %r" % (address,))
        _require(isinstance(row["target"], str) and HEX8.fullmatch(row["target"]),
                 "invalid target address in row %s" % address)
        _require(isinstance(row["opcode_hex"], str) and HEX_OPCODE.fullmatch(row["opcode_hex"]),
                 "invalid opcode in row %s" % address)
        _require(address not in seen, "duplicate source %s" % address)
        seen.add(address)
        pairs.add((address, row["target"]))
        _require(row["original_elf_sha256"] == ELF_SHA256, "row %s ELF SHA-256 mismatch" % address)
        klass = row["classification"]
        _require(klass in CLASSES, "row %s unknown classification %r" % (address, klass))
        _require(row["inventory_partition"] in PARTITIONS,
                 "row %s unknown inventory partition" % address)
        key = (address, row["target"])
        if klass == POINTER:
            _require(key in pointer and row.get("pointer_dispatch_731") == pointer[key]
                     and row["inventory_partition"] == "inventory_gap",
                     "row %s invalid #731 pointer proof" % address)
            observed_pointer.add(key)
        else:
            _require("pointer_dispatch_731" not in row, "unexpected #731 pointer proof")
        rule = CLASS_RULES[klass]
        _require(row["proof_type"] == rule["proof_type"],
                 "row %s proof_type does not match its class" % address)
        _require(row["unknown_edge"] == rule["unknown_edge"],
                 "row %s unknown_edge does not match its class" % address)
        _require(row["needs_review"] is rule["needs_review"],
                 "row %s needs_review does not match its class" % address)
        _require(row["runtime_proven"] is False, "row %s must not claim runtime_proven" % address)
        reached = klass in (DIRECT, ASSUMED, CONFLICT)
        _require(reached == (row["witness_entry"] is not None),
                 "row %s witness_entry inconsistent with its class" % address)
        if reached:
            _require(HEX8.fullmatch(str(row["witness_entry"])), "row %s bad witness_entry" % address)
            _require((row["witness_pred"] is None) == (row["witness_entry"] == address),
                     "row %s witness_pred inconsistent" % address)
        else:
            _require(row["witness_pred"] is None, "row %s witness_pred must be null" % address)
        needs_load = klass in (LITERAL, CONFLICT)
        _require(needs_load == (row["literal_load_site"] is not None),
                 "row %s literal_load_site inconsistent with its class" % address)
    _require(report.get("total_sources") == len(rows), "total_sources does not match the rows")
    if len(rows) != EXPECTED_TOTAL:
        revision = report.get("count_revision")
        _require(isinstance(revision, dict) and revision.get("expected") == EXPECTED_TOTAL
                 and revision.get("actual") == len(rows)
                 and isinstance(revision.get("justification"), str)
                 and revision["justification"].strip(),
                 "total is %d, not %d, and no justified count_revision is present"
                 % (len(rows), EXPECTED_TOTAL))
    if candidates is not None:
        _require(pairs == set(candidates),
                 "source set differs from the recomputed candidates: missing=%d unexpected=%d"
                 % (len(set(candidates) - pairs), len(pairs - set(candidates))))
    _require(observed_pointer == set(pointer), "#731 pointer proof set incomplete")
    _require(report.get("class_counts") == _counts(rows), "class count inconsistent")
    _require(report.get("partition_counts") == _partition_counts(rows),
             "partition count inconsistent")
    _require(report.get("partition_by_class") == _cross(rows),
             "partition-by-class count inconsistent")


def main(argv=None):
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, default=root / "src/lib/armeabi/libgl2jni.so")
    parser.add_argument("--inventory", type=Path, default=root / "docs/RE_FUNCTION_INVENTORY.csv")
    parser.add_argument("--output", type=Path, help="write the classification JSON here")
    parser.add_argument("--validate", type=Path,
                        help="validate an existing JSON (recomputes the candidates)")
    args = parser.parse_args(argv)
    try:
        if args.validate:
            report = json.loads(args.validate.read_text(encoding="utf-8"))
            candidates = {(c["source"], c["target"])
                          for c in source_candidates(args.binary, args.inventory)}
            validate_classification(report, candidates=candidates)
            print("B01_SOURCE_CLASSIFICATION_VALID=1")
            return 0
        report = build_report(args.binary, args.inventory)
        validate_classification(report, candidates={
            (r["source_addr"], r["target"]) for r in report["sources"]})
    except (ClassificationError, ValueError, OSError) as error:
        parser.exit(2, "B01_SOURCE_CLASSIFICATION_REJECTED: %s\n" % error)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(dumps(report), encoding="utf-8")
    print("B01_SOURCES=%d" % report["total_sources"])
    print("B01_SOURCE_CLASSES=" + json.dumps(report["class_counts"], sort_keys=True))
    print("B01_SOURCE_CONFIRMED_RUNTIME_CALLERS=0")
    print("B01_SEMANTIC_CERTIFICATES_NEW=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
