#!/usr/bin/env python3
"""Cheap preflight that lets re-batches skip a scheduled run ONLY with proof.

Standard library only: it must run before any heavy dependency is installed.
See docs/re-baseline/CI468_QUEUE_PREFLIGHT.md (issue #468).

A scheduled run may be skipped only when ALL of these hold:
  * the event is ``schedule`` (manual dispatch and push never skip);
  * the four work queues, RECOMPUTED now from the files, are all zero;
  * a valid QUEUE_EMPTY_PROOF.json exists, emitted by an earlier full batch;
  * every binding in that proof (ELF, inventory, review queue, certificates,
    structural rules, tools) matches the current state.

Any doubt or internal error means "run" (fail open). The roadmap tracker's
task statuses are deliberately never consulted.
"""
from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parents[1]  # FFT_Android_Mod
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import semantic_coverage  # noqa: E402  (standard-library only)

PROOF_NAME = "QUEUE_EMPTY_PROOF.json"
PROOF_KIND = "re_batches_queue_empty"
PROOF_SCHEMA = 1
QUEUES = ("new_functions", "stale_review_v3", "evidence_pending", "semantic_open")
BINDING_KEYS = ("elf_sha256", "inventory_sha256", "review_queue_sha256",
                "certificates_sha256", "rules_version", "rules_fingerprint",
                "evidence_version", "tools_sha256")
INT_BINDINGS = {"rules_version", "evidence_version"}
# Mirrors parallel_loop.CONFIRMED / PIPELINE_VERSION and structural_v3.RULES_FILES.
# test_queue_preflight asserts the fingerprint stays identical to structural_v3's.
CONFIRMED = {"read_structural", "read_full", "confirmed_by_similarity"}
PIPELINE_VERSION = 2
RULES_FILES = ("structural_v3.py", "jtable.py", "semantic_evidence.py")
REQUIREMENTS = Path(".github/ci/requirements-arm-re.txt")


@dataclass
class Decision:
    skip: bool
    reasons: list = field(default_factory=list)
    counts: dict | None = None

    def to_dict(self, event):
        return {"schema": 1, "event": event, "skip": self.skip,
                "reasons": self.reasons, "counts": self.counts}


# --------------------------------------------------------------- measurement

def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_int_constant(path, name):
    """Read ``NAME = <int>`` from a module WITHOUT importing it (no capstone)."""
    for node in ast.parse(Path(path).read_text(encoding="utf-8")).body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id == name
                and isinstance(node.value, ast.Constant)
                and type(node.value.value) is int):
            return node.value.value
    raise ValueError(f"integer constant {name} not found in {path}")


def rules_fingerprint(tools):
    """Same value as structural_v3.fingerprint(), without importing capstone.

    structural_v3 truncates to the first 20 hex characters; so must this, since
    that is what checkpoints store in ``structural_fingerprint``.
    """
    digest = hashlib.sha256()
    for name in RULES_FILES:
        digest.update(name.encode("ascii"))
        digest.update((Path(tools) / name).read_bytes())
    return digest.hexdigest()[:20]


def tools_sha256(tools, repo_root):
    """Hash of every non-test tool plus the pinned requirements."""
    digest = hashlib.sha256()
    for path in sorted(Path(tools).glob("*.py")):
        if path.name.startswith("test_"):
            continue
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    digest.update(b"requirements")
    digest.update((Path(repo_root) / REQUIREMENTS).read_bytes())
    return digest.hexdigest()


def _load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _read_csv(path):
    with Path(path).open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def _checkpoint_is_current(checkpoint, digest, size):
    return (isinstance(checkpoint, dict)
            and checkpoint.get("binary_sha256") == digest
            and checkpoint.get("size") == size
            and checkpoint.get("pipeline_version") == PIPELINE_VERSION)


def measure(root, repo_root=None):
    """Recompute bindings and the four queue sizes from the working tree.

    Raises on any inconsistency; callers must treat that as "run".
    """
    root = Path(root)
    repo_root = Path(repo_root) if repo_root else root.parent
    tools = root / "docs/re-tools"
    results = root / "docs/re-results"
    elf = root / "src/lib/armeabi/libgl2jni.so"
    inventory = root / "docs/RE_FUNCTION_INVENTORY.csv"
    review_queue = results / "REVIEW_QUEUE.csv"
    certificates = results / "semantic-certificates.json"

    digest = sha256_file(elf)
    rules_version = read_int_constant(tools / "structural_v3.py", "VERSION")
    evidence_version = read_int_constant(tools / "semantic_evidence.py", "EVIDENCE_VERSION")
    fingerprint = rules_fingerprint(tools)
    rows = _read_csv(inventory)

    new_functions = stale_review = 0
    for row in rows:  # parallel_loop.py: new functions and --upgrade-v3
        if row["status"] in CONFIRMED:
            continue
        size = int(row["size"])
        checkpoint = _load_json(results / (row["address"] + ".json"))
        current = (_checkpoint_is_current(checkpoint, digest, size)
                   and checkpoint.get("status") != "error")
        if not current:
            new_functions += 1
        if (_checkpoint_is_current(checkpoint, digest, size)
                and checkpoint.get("status") == "needs_review"
                and (checkpoint.get("structural_version") != rules_version
                     or checkpoint.get("structural_fingerprint") != fingerprint)):
            stale_review += 1

    marker = f"ELF SHA-256: `{digest}`"  # semantic_evidence.py
    version_marker = f"Evidence schema: v{evidence_version}"
    evidence_pending = 0
    for row in _read_csv(review_queue):
        address = row["address"].strip().lower()
        if len(address) != 8 or any(c not in "0123456789abcdef" for c in address):
            raise ValueError(f"unexpected review address: {address!r}")
        path = results / "semantic-evidence" / f"{address}.md"
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            evidence_pending += 1
            continue
        if marker not in text or version_marker not in text:
            evidence_pending += 1

    certs = json.loads(certificates.read_text(encoding="utf-8")) if certificates.is_file() else {}
    ledger = semantic_coverage.ledger(inventory, digest, certs)  # raises on stale certs
    semantic_open = sum(1 for item in ledger if item["semantic_status"] != "certified")

    return {
        "bindings": {
            "elf_sha256": digest,
            "inventory_sha256": sha256_file(inventory),
            "review_queue_sha256": sha256_file(review_queue),
            "certificates_sha256": sha256_file(certificates) if certificates.is_file() else "absent",
            "rules_version": rules_version,
            "rules_fingerprint": fingerprint,
            "evidence_version": evidence_version,
            "tools_sha256": tools_sha256(tools, repo_root),
        },
        "counts": {"new_functions": new_functions, "stale_review_v3": stale_review,
                   "evidence_pending": evidence_pending, "semantic_open": semantic_open},
    }


# ------------------------------------------------------------------- proof

def build_proof(measured):
    nonzero = {k: v for k, v in measured["counts"].items() if v}
    if nonzero:
        raise ValueError(f"queue is not empty, refusing to emit a proof: {nonzero}")
    return {"schema": PROOF_SCHEMA, "kind": PROOF_KIND,
            "bindings": dict(measured["bindings"]), "counts": dict(measured["counts"])}


def write_proof(path, proof):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(proof, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def validate_proof(proof):
    """Return the reasons a proof is unusable (empty list = well-formed)."""
    if proof is None:
        return ["proof_missing"]
    if not isinstance(proof, dict):
        return ["proof_invalid:not_an_object"]
    problems = []
    if type(proof.get("schema")) is not int or proof["schema"] != PROOF_SCHEMA:
        problems.append("proof_invalid:schema")
    if proof.get("kind") != PROOF_KIND:
        problems.append("proof_invalid:kind")
    counts = proof.get("counts")
    if (not isinstance(counts, dict) or set(counts) != set(QUEUES)
            or any(type(v) is not int or v != 0 for v in counts.values())):
        problems.append("proof_invalid:counts")
    bindings = proof.get("bindings")
    if not isinstance(bindings, dict) or set(bindings) != set(BINDING_KEYS):
        problems.append("proof_invalid:bindings")
    else:
        for key in BINDING_KEYS:
            value = bindings[key]
            if key in INT_BINDINGS:
                ok = type(value) is int
            else:
                ok = isinstance(value, str) and bool(value)
            if not ok:
                problems.append(f"proof_invalid:binding_type:{key}")
    return problems


# ---------------------------------------------------------------- decision

def decide(event, measured, proof):
    reasons = []
    if event != "schedule":
        reasons.append("event_not_schedule")
    reasons += [f"queue:{name}={count}" for name, count in measured["counts"].items() if count]
    problems = validate_proof(proof)
    reasons += problems
    if not problems:
        reasons += [f"stale_binding:{key}" for key in BINDING_KEYS
                    if proof["bindings"][key] != measured["bindings"][key]]
    if reasons:
        return Decision(False, reasons, dict(measured["counts"]))
    return Decision(True, ["justified_empty_queue"], dict(measured["counts"]))


def run_decide(root, event, proof_path=None):
    """Measure and decide. ANY failure means run (fail open)."""
    try:
        root = Path(root)
        path = Path(proof_path) if proof_path else root / "docs/re-results" / PROOF_NAME
        try:
            proof = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            proof = None
        except (OSError, ValueError):
            proof = "unreadable"
        return decide(event, measure(root), proof)
    except Exception as error:  # noqa: BLE001 - deliberate fail-open boundary
        return Decision(False, [f"error:{type(error).__name__}: {error}"[:300]])


# --------------------------------------------------------------------- CLI

def _one_line(text):
    return " ".join(str(text).split())[:300]


def _publish(decision, event, github_output, summary, report):
    """Best effort: a failure to publish must never turn into a skip."""
    reasons = ", ".join(_one_line(r) for r in decision.reasons)
    report_text = json.dumps(decision.to_dict(event), indent=2, sort_keys=True) + "\n"
    for target, mode, text in (
            (github_output, "a",
             f"skip={'true' if decision.skip else 'false'}\nreasons={reasons}\n"),
            (summary, "a", _summary(decision, event, reasons)),
            (report, "w", report_text)):
        if not target:
            continue
        try:
            with Path(target).open(mode, encoding="utf-8") as stream:
                stream.write(text)
        except OSError as error:
            print(f"::warning::could not write {target}: {error}")


def _summary(decision, event, reasons):
    lines = ["### Queue preflight (issue #468)", "",
             f"- Event: `{event}`",
             f"- Decision: **{'SKIP (justified empty queue)' if decision.skip else 'RUN full batch'}**",
             f"- Reasons: {reasons}"]
    if decision.counts is not None:
        lines += ["", "| Queue | Pending |", "|---|---|"]
        lines += [f"| {name} | {count} |" for name, count in decision.counts.items()]
    if decision.skip:
        lines += ["", "SKIPPED_JUSTIFIED=1"]
    return "\n".join(lines) + "\n"


def cmd_decide(args):
    event = args.event if args.event is not None else os.environ.get("GITHUB_EVENT_NAME", "")
    decision = run_decide(args.root, event, args.proof)
    print(f"EVENT={event}")
    print(f"SKIP={'true' if decision.skip else 'false'}")
    print("REASONS=" + ", ".join(_one_line(r) for r in decision.reasons))
    if decision.counts is not None:
        print("COUNTS=" + json.dumps(decision.counts, sort_keys=True))
    _publish(decision, event, args.github_output, args.summary, args.report)
    return 0  # never fail the decision step: absence of skip=true means run


def cmd_emit_proof(args):
    root = Path(args.root)
    path = Path(args.proof) if args.proof else root / "docs/re-results" / PROOF_NAME
    try:
        measured = measure(root)
        nonzero = {k: v for k, v in measured["counts"].items() if v}
        if nonzero:
            print(f"PROOF_EMITTED=false (queue not empty: {json.dumps(nonzero, sort_keys=True)})")
            return 0
        write_proof(path, build_proof(measured))
        print("PROOF_EMITTED=true")
    except Exception as error:  # noqa: BLE001 - optional optimisation, never break the batch
        print(f"::warning::queue proof not emitted: {type(error).__name__}: {_one_line(error)}")
        print("PROOF_EMITTED=false (error)")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("decide", "emit-proof"):
        p = sub.add_parser(name)
        p.add_argument("--root", type=Path, default=ROOT)
        p.add_argument("--proof", type=Path, default=None)
    sub.choices["decide"].add_argument("--event", default=None)
    sub.choices["decide"].add_argument("--github-output", type=Path, default=None)
    sub.choices["decide"].add_argument("--summary", type=Path, default=None)
    sub.choices["decide"].add_argument("--report", type=Path, default=None)
    args = parser.parse_args(argv)
    return cmd_decide(args) if args.command == "decide" else cmd_emit_proof(args)


if __name__ == "__main__":
    sys.exit(main())
