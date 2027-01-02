#!/usr/bin/env python3
"""Phase 1 of the T11 two-phase flow, specialised for the fourth proof
class `single_known_callee_branched_v1` (branched-class spec,
2026-12-25): a function with exactly ONE call to a KNOWN callee on
EVERY path, an acyclic CFG with internal-only branches, a single
return and an accounted literal pool. First instance:
`__cxa_begin_cleanup` (0x2ca195, 60 bytes, Thumb) ->
`sub_2c8da0` (0x2c8da0); its differ lives in
`begin_cleanup_differ.py` and its review request in
`SEMANTIC_BRANCHED_REVIEW_REQUEST.json`.

This module mirrors `semantic_single_call_review.py` (same top-level
request schema, same `review_protocol` string, same "approval is read
from GitHub, never fabricated" rule), with a branched-specific
fingerprint and a branched-specific live proof:

- the record's fields (pre/postconditions, control flow, memory
  effects, test evidence, body digest, callee) plus the CFG-derived
  fields (`branch_sites`, `paths`, `pool_literals`, `return_site`,
  `path_count`), so a branch retargeted inside otherwise identical
  bytes still changes the reviewed fingerprint;
- the exact differ code, bound by sha256 of this repo's
  `begin_cleanup_differ.py` at request time, so a later edit to the
  differ invalidates the reviewed request instead of silently
  changing what was approved;
- the live structural re-derivation (`analyze_branched_body`) -- a
  request is only built from a currently-passing proof, and
  `verify_request` re-runs the whole proof instead of trusting the
  stored JSON.

Stage one (this module, `make_request`) publishes a review-only
fingerprint manifest. A human reviews that PR on GitHub (in this solo
repo, the repository owner ``c1c3ru`` -- decided 2026-12-18; the gate
still requires a human ``type: User`` APPROVED review on the exact head
(or, since 2027-01-01, a COMMENTED review whose body is exactly
'Aprovado'/'Aproved' when the reviewer is the PR author),
never a bot). Stage two (a later PR, after that approval) promotes the matching
partial ledger entry to `certified` -- the gate must dispatch
`single_known_callee_branched_v1` records to
`verify_single_known_callee_branched` with the registered differ and
verify the remote review against a branched request path (see
`semantic_certificate_gate.py`).

This module never writes `semantic-certificates.json` and never marks
anything certified. The callee itself (`sub_2c8da0`) is NOT covered by
this class: the stub stands in for its documented contract only -- and
that contract is conditional (the real callee's `r0` return contract
is still unknown; spec Q-B1). The stub returns a scenario-configured
pointer in `r0`, never an arbitrary value, because the wrapper uses
the returned `r0` as the base of its `[r0, #8]` accesses.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

import semantic_certificate_gate as gate
import semantic_evidence
import semantic_single_known_callee_branched_contract as branched
import begin_cleanup_differ as differ_mod
import semantic_review_protocol as protocol

ADDRESS = "002ca195"
REVIEW_BASE = "FFT_Android_Mod/docs/re-results/"
REVIEW_FILENAME = re.compile(r"SEMANTIC_BRANCHED_REVIEW_REQUEST(?:_R(?:[2-9]|[1-9][0-9]+))?\.json\Z")
REVIEW_PATH = REVIEW_BASE + "SEMANTIC_BRANCHED_REVIEW_REQUEST.json"
REVIEW_PATH_R2 = REVIEW_BASE + "SEMANTIC_BRANCHED_REVIEW_REQUEST_R2.json"

BRANCHED_FINGERPRINT_FIELDS = (
    "binary_sha256", "size", "proof_class", "scope",
    "instruction_sha256", "contract",
    "preconditions", "postconditions", "control_flow", "memory_effects",
    "test_evidence", "differ_sha256", "callee", "callee_name",
    "branch_sites", "paths", "pool_literals", "return_site", "path_count",
)


def is_branched_review_request_path(path):
    """Accept only enumerated versioned immutable branched review requests."""
    return (isinstance(path, str) and path.startswith(REVIEW_BASE)
            and REVIEW_FILENAME.fullmatch(path[len(REVIEW_BASE):]) is not None)


def _differ_module_for(address):
    """Per-instance differ module: `__cxa_begin_cleanup` uses its own
    (`begin_cleanup_differ.py`)."""
    if address == ADDRESS:
        return differ_mod
    raise ValueError(f"no registered branched review instance for {address}")


def _differ_fn_for(address):
    if address == ADDRESS:
        return differ_mod.begin_cleanup_differ
    raise ValueError(f"no registered branched review instance for {address}")


def differ_sha256(address=ADDRESS):
    return hashlib.sha256(
        Path(_differ_module_for(address).__file__).read_bytes()).hexdigest()


def branched_fingerprint(address, record):
    """Canonical binding to the exact address, body digest, scope,
    callee, CFG-derived fields and differ code. Mirrors
    protocol.fingerprint's canonical JSON form."""
    if not isinstance(record, dict) or not isinstance(address, str):
        raise ValueError("invalid semantic contract")
    if len(address) != 8 or any(c not in "0123456789abcdef" for c in address):
        raise ValueError("address must be eight lowercase hex digits")
    if any(field not in record for field in BRANCHED_FINGERPRINT_FIELDS):
        raise ValueError("missing field in branched contract fingerprint")
    content = {"address": address,
               **{name: record[name] for name in BRANCHED_FINGERPRINT_FIELDS}}
    raw = json.dumps(content, sort_keys=True, ensure_ascii=True,
                     separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def draft_record(digest, address=ADDRESS):
    """The phase-1 (partial, uncertified) record for one instance
    (`__cxa_begin_cleanup` for 002ca195).

    `reviewer` stays None until phase 2: no human has approved anything
    yet, and the gate refuses any record whose reviewer metadata is not
    a real GitHub APPROVED review.

    The CFG-derived fields are the spec §1 values (physical Thumb
    addresses; paths are instruction-address sequences entry->return):
    P1 11, P2 15, P3 19, P4 23 instructions. The two pool words are
    the literal values, not their meaning (spec Q-B2).
    """
    if address == ADDRESS:
        return {
            "status": "partial",
            "proof_class": gate.BRANCHED_SCOPE,
            "scope": gate.BRANCHED_SCOPE,
            "binary_sha256": digest,
            "size": differ_mod.SIZE,
            "name": "__cxa_begin_cleanup",
            "instruction_sha256": differ_mod.BODY_SHA256,
            "contract": (
                "__cxa_begin_cleanup: acyclic Thumb CFG, exactly one bl "
                "to sub_2c8da0 (0x2c8da0) on every path, before the first "
                "branch, so the callee is called exactly once per "
                "execution; 3 conditional branches + 1 unconditional "
                "branch, all internal; 4 entry-to-return paths; a single "
                "return (pop {r4, pc} at 0x2ca1aa) with r0 == 1 on every "
                "path; the literal pool (0x2ca1c8 = 0x432b2b00, 0x2ca1cc = "
                "0x474e5543) and 2 alignment padding bytes account for "
                "the 10 tail bytes; r4 preserved (push/pop), sp restored; "
                "the wrapper uses the r0 returned by the callee as the "
                "base of its [r0, #8] accesses, so the stub returns a "
                "scenario-configured pointer (never arbitrary); r1/r2/r3/"
                "r12 values are stubbed-execution observations, not "
                "wrapper guarantees; the callee sub_2c8da0 itself is NOT "
                "covered -- only its documented stub contract, which is "
                "conditional (the real callee's r0 return contract is "
                "still unknown, spec Q-B1)"
            ),
            "differ_sha256": differ_sha256(address),
            "differ_module": "docs/re-tools/begin_cleanup_differ.py",
            "callee": f"{differ_mod.CALLEE:08x}",
            "callee_name": differ_mod.CALLEE_NAME,
            "preconditions": [
                "Thumb state at entry; valid mapped LR destination; normal execution context",
                "r0 points to a mapped object covering [r0-0x1c, r0+0xc); the stub for sub_2c8da0 returns a mapped pointer in r0 (identity or a distinct RET buffer, per scenario)",
            ],
            "postconditions": [
                "r0 == 1 on every path (movs r0, #1 before the single return); r4 preserved; sp restored",
                "exactly one stubbed call to sub_2c8da0 with r0 = entry pointer; per-path writes: [r0,#8] = r0-0x38 on P1/P2/P4 only (not on P3), counter+1 on P3/P4, [r0,#-0x1c] = old [r0,#8] only on P4 -- all through the r0 returned by the callee",
                "OBJ/RET buffers byte-identical except the declared per-path writes; written_bytes exact per path (12/12/12/20 including the 8 push bytes)",
            ],
            "memory_effects": [
                "per path: 8 push bytes on the stack plus 4 B (P1/P2), 4 B (P3) or 12 B (P4) in the entry/returned object; no other writes",
            ],
            "control_flow": list(gate.BRANCHED_CONTROL_FLOW),
            "test_evidence": [
                "Unicorn differential vs. independent C reference model, 7 deterministic cases (S1-S7), 11/15/19/23 instructions per path, exactly one stubbed call to sub_2c8da0",
            ],
            "branch_sites": [
                {"site": 0x2ca1a4, "target": 0x2ca1ac, "condition": "beq"},
                {"site": 0x2ca1b2, "target": 0x2ca1a6, "condition": "bne"},
                {"site": 0x2ca1bc, "target": 0x2ca1a8, "condition": "bne"},
                {"site": 0x2ca1c4, "target": 0x2ca1a8, "condition": "b"},
            ],
            "paths": [
                [0x2ca194, 0x2ca196, 0x2ca198, 0x2ca19a, 0x2ca19e, 0x2ca1a0,
                 0x2ca1a2, 0x2ca1a4, 0x2ca1a6, 0x2ca1a8, 0x2ca1aa],
                [0x2ca194, 0x2ca196, 0x2ca198, 0x2ca19a, 0x2ca19e, 0x2ca1a0,
                 0x2ca1a2, 0x2ca1a4, 0x2ca1ac, 0x2ca1ae, 0x2ca1b0, 0x2ca1b2,
                 0x2ca1a6, 0x2ca1a8, 0x2ca1aa],
                [0x2ca194, 0x2ca196, 0x2ca198, 0x2ca19a, 0x2ca19e, 0x2ca1a0,
                 0x2ca1a2, 0x2ca1a4, 0x2ca1ac, 0x2ca1ae, 0x2ca1b0, 0x2ca1b2,
                 0x2ca1b4, 0x2ca1b6, 0x2ca1b8, 0x2ca1ba, 0x2ca1bc, 0x2ca1a8,
                 0x2ca1aa],
                [0x2ca194, 0x2ca196, 0x2ca198, 0x2ca19a, 0x2ca19e, 0x2ca1a0,
                 0x2ca1a2, 0x2ca1a4, 0x2ca1ac, 0x2ca1ae, 0x2ca1b0, 0x2ca1b2,
                 0x2ca1b4, 0x2ca1b6, 0x2ca1b8, 0x2ca1ba, 0x2ca1bc, 0x2ca1be,
                 0x2ca1c0, 0x2ca1c2, 0x2ca1c4, 0x2ca1a8, 0x2ca1aa],
            ],
            "pool_literals": {
                "002ca1c8": 0x432b2b00,
                "002ca1cc": 0x474e5543,
            },
            "return_site": 0x2ca1aa,
            "path_count": 4,
            "reviewer": None,
        }
    raise ValueError(f"no registered branched review instance for {address}")


_INSTRUCTIONS = {
    ADDRESS: (
        "Review the exact original ELF body at 0x2ca195 (60 bytes, "
        "Thumb), the single bl to sub_2c8da0 (0x2c8da0) on every path "
        "of the acyclic CFG (4 paths, 3 conditional + 1 unconditional "
        "internal branches, single return at 0x2ca1aa), the accounted "
        "literal pool (0x2ca1c8, 0x2ca1cc) and 2 alignment padding "
        "bytes, the 7-case Unicorn differential report, and each "
        "contract fingerprint. Register discipline is scoped: only "
        "r0 == 1, r4, sp and the per-path writes are wrapper "
        "properties; r1/r2/r3/r12 values are stubbed-execution "
        "observations. The callee sub_2c8da0 itself is NOT covered by "
        "this class, and its stub contract is conditional (the real "
        "callee's r0 return contract is still unknown, spec Q-B1). "
        "Approve this PR only if you accept the contract on its own "
        "merits. Approval does not certify anything by itself: a "
        "second PR promotes the ledger entry, and the gate re-runs "
        "the live proof before accepting it."
    ),
}


def _live_branched_proof(binary, address):
    """Re-run the full live branched proof (structural re-check +
    derived-field re-derivation + 7-case differential) and return the
    draft record. Raises on any failure; callers build or revalidate
    a request only from a currently-passing proof."""
    binary = Path(binary)
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    differ_module = _differ_module_for(address)
    if digest != differ_module.ELF_SHA256:
        raise ValueError("ELF digest does not match the reference ELF")
    record = draft_record(digest, address)
    # Thumb instances are keyed by their marked (odd) address, but the
    # ELF read and the Capstone structural check need the physical
    # (even) entry -- see semantic_certificate_gate.verify_single_call.
    physical = differ_module.ADDRESS & ~1
    is_thumb = bool(differ_module.ADDRESS & 1)
    code = semantic_evidence.read_function(binary, physical, differ_module.SIZE)
    if hashlib.sha256(code).hexdigest() != differ_module.BODY_SHA256:
        raise ValueError("ELF body digest changed since the reference was derived")
    if not branched.is_single_known_callee_branched(code, physical, differ_module.CALLEE,
                                                    is_thumb=is_thumb):
        raise ValueError("ELF body is not a branched single-known-callee body with exactly one bl to the declared callee on every path")
    analysis = branched.analyze_branched_body(code, physical, differ_module.CALLEE,
                                             is_thumb=is_thumb)
    if not gate._branched_derived_equal(record, analysis):
        raise ValueError("live CFG re-derivation differs from the draft record")
    report = _differ_fn_for(address)(
        binary, differ_module.ADDRESS, differ_module.SIZE, record)
    if not report.get("match"):
        raise ValueError(f"live differential did not match: {report.get('reason')}")
    return record


def make_request(binary, address=ADDRESS):
    """Build the phase-1 review request, after re-running the full live
    proof (structural re-check + derived-field re-derivation + 7-case
    differential). Raises on any failure; a request is only built from
    a currently-passing proof."""
    binary = Path(binary)
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    record = _live_branched_proof(binary, address)
    return {
        "schema": 1, "review_protocol": protocol.PROTOCOL,
        "elf_sha256": digest,
        "status": "human_review_requested",
        "certified": False,
        "certificate_fingerprints": {
            address: branched_fingerprint(address, record),
        },
        "differ_sha256": differ_sha256(address),
        "instructions_to_reviewer": _INSTRUCTIONS[address],
    }


def verify_request(binary, request_path, address=ADDRESS):
    """Revalidate a historical branched review request: fingerprint,
    ELF binding, structural shape, derived CFG fields and live
    differential must all still hold. Raises on any mismatch."""
    binary, request_path = Path(binary), Path(request_path)
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    request = json.loads(request_path.read_text(encoding="utf-8"))
    expected_keys = {
        "schema", "review_protocol", "elf_sha256", "status",
        "certified", "certificate_fingerprints", "differ_sha256",
        "instructions_to_reviewer",
    }
    if (not isinstance(request, dict) or set(request) != expected_keys
            or request["schema"] != 1 or request["review_protocol"] != protocol.PROTOCOL
            or request["elf_sha256"] != digest
            or request["status"] != "human_review_requested"
            or request["certified"] is not False
            or request["differ_sha256"] != differ_sha256(address)
            or not isinstance(request["instructions_to_reviewer"], str)
            or not request["instructions_to_reviewer"].strip()):
        raise ValueError("invalid original ELF branched review request")
    fingerprints = request["certificate_fingerprints"]
    if (not isinstance(fingerprints, dict) or set(fingerprints) != {address}):
        raise ValueError("invalid reviewed address set")
    record = _live_branched_proof(binary, address)
    if branched_fingerprint(address, record) != fingerprints[address]:
        raise ValueError(f"reviewed fingerprint mismatch at {address}")
    print(f"SEMANTIC_BRANCHED_REVIEW_REQUEST_REVERIFIED={len(fingerprints)}")
    print("SEMANTIC_BRANCHED_REVIEW_REQUEST_NEW_CERTIFICATIONS=0")
    return len(fingerprints)


COMMENTED_APPROVAL_BODIES = ("aprovado", "aproved")


def _is_commented_approval(review):
    """COMMENTED review whose body is exactly an approval word.

    Solo-maintainer exception (decided 2027-01-01): GitHub blocks a PR
    author from submitting APPROVED on their own PR, so the author's
    COMMENTED review counts only when its body is exactly "Aprovado"
    or "Aproved" (strip, case-insensitive). "Aproved" is accepted
    because the existing #847 review already carries that body. Any
    other body -- "Aprovado com ressalvas", "ok", empty -- never counts.
    """
    return (review.get("state") == "COMMENTED"
            and isinstance(review.get("body"), str)
            and review["body"].strip().lower() in COMMENTED_APPROVAL_BODIES)


def verify_remote_review(record, address, provider=None):
    """Phase-2 remote check (mirrors
    `semantic_certificate_gate.verify_remote_review`, but for a
    branched request): the declared reviewer must have left a human
    APPROVED review on the exact head of the PR that added the
    review-request file, on the declared date, and the approved request
    content must carry this record's branched fingerprint. In this solo repo
    the reviewer may be the PR author himself (``c1c3ru`` -- decided
    2026-12-18); a bot never counts. Approval is read from GitHub,
    never fabricated. Solo-maintainer exception (decided 2027-01-01):
    when the declared reviewer is the PR author, a COMMENTED review
    on the exact head also counts, but only when its body is exactly
    "Aprovado" or "Aproved". `provider` defaults to the gate's
    authenticated `github_json` (requires GH_TOKEN)."""
    import datetime
    import base64
    import semantic_certificate_gate as gate_mod
    provider = provider or gate_mod.github_json
    review = record["reviewer"]
    if review.get("review_protocol") != protocol.PROTOCOL:
        raise ValueError("unsupported human review protocol")
    number = int(review["approval_pr"].rsplit("/", 1)[-1])
    prefix = f"repos/c1c3ru/fft_craft/pulls/{number}"
    pr = provider(prefix)
    reviews = provider(prefix + "/reviews?per_page=100")
    files = provider(prefix + "/files?per_page=100")
    if (not isinstance(pr, dict) or not isinstance(reviews, list)
            or not isinstance(files, list)
            or not isinstance(pr.get("head"), dict)
            or not isinstance(pr["head"].get("sha"), str)
            or not isinstance(pr.get("user"), dict)):
        raise ValueError("malformed external review PR evidence")
    head_sha = pr["head"]["sha"]
    reviewer_login = review["github_login"].strip().lower()
    # No author != reviewer check: in this solo repo the owner (c1c3ru) may
    # approve a request PR he authored (decided 2026-12-18). The human-only
    # bar is still enforced below -- last review APPROVED, or COMMENTED
    # "Aprovado"/"Aproved" by the PR author himself (decided 2027-01-01),
    # on the exact head, by a `type: User` account.
    effective = sorted(
        (item for item in reviews if
         item.get("user", {}).get("login", "").lower() == reviewer_login
         and item.get("submitted_at")), key=lambda item: item["submitted_at"])
    if not effective:
        raise ValueError("no GitHub review by declared reviewer")
    approved = effective[-1]
    self_review = reviewer_login == (pr["user"].get("login") or "").strip().lower()
    if (approved.get("commit_id") != head_sha
            or approved.get("user", {}).get("type") != "User"
            or (approved.get("state") != "APPROVED"
                and not (self_review and _is_commented_approval(approved)))):
        raise ValueError("last review is not human APPROVED (or COMMENTED "
                         "approval by the PR author) on exact request head")
    try:
        declared_date = datetime.date.fromisoformat(review["approved_at"])
        actual_date = datetime.datetime.fromisoformat(
            approved["submitted_at"].replace("Z", "+00:00")).date()
    except (ValueError, TypeError) as exc:
        raise ValueError("invalid approval date") from exc
    if declared_date != actual_date:
        raise ValueError("declared approval date differs from GitHub")
    fingerprint = branched_fingerprint(address, record)
    changed = [file for file in files if
               is_branched_review_request_path(file.get("filename"))
               and (file.get("status") == "added"
                    or isinstance(file.get("patch"), str))]
    def includes_approved_fingerprint(patch):
        for line in patch.splitlines():
            if not line.startswith("+") or line.startswith("+++"):
                continue
            matched = re.fullmatch(
                r'\s*"([0-9a-f]{8})"\s*:\s*"([0-9a-f]{64})"\s*,?\s*',
                line[1:])
            if matched and matched.group(1) == address and matched.group(2) == fingerprint:
                return True
        return False
    approved_sources = [item for item in changed if
                        item.get("status") == "added"
                        or includes_approved_fingerprint(item.get("patch"))]
    if len(approved_sources) != 1:
        raise ValueError("review PR must add the exact scoped fingerprint in one review request")
    approved_path = approved_sources[0]["filename"]
    ref = f"repos/c1c3ru/fft_craft/contents/{approved_path}?ref={head_sha}"
    document = provider(ref)
    if (not isinstance(document, dict)
            or document.get("encoding") != "base64"
            or not isinstance(document.get("content"), str)):
        raise ValueError("review request content unavailable at approved commit")
    try:
        payload = json.loads(base64.b64decode(
            document["content"], validate=False).decode("utf-8"))
    except (ValueError, TypeError, UnicodeError) as exc:
        raise ValueError("invalid reviewed request payload") from exc
    if (payload.get("schema") != 1
            or payload.get("review_protocol") != protocol.PROTOCOL
            or payload.get("elf_sha256") != record["binary_sha256"]
            or payload.get("status") != "human_review_requested"
            or payload.get("certified") is not False
            or payload.get("certificate_fingerprints", {}).get(address) != fingerprint):
        raise ValueError("approved request differs from proposed certificate")
    return True


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path,
                   default=Path(__file__).resolve().parents[2] / "src/lib/armeabi/libgl2jni.so")
    p.add_argument("--output", type=Path)
    p.add_argument("--verify-request", type=Path)
    p.add_argument("--address", default=ADDRESS,
                   help="review instance address (default: __cxa_begin_cleanup 002ca195)")
    args = p.parse_args()
    if args.verify_request is not None:
        if args.output is not None:
            p.error("--verify-request cannot be used with --output")
        verify_request(args.binary, args.verify_request, args.address)
        return
    if args.output is None:
        p.error("--output is required when creating a new review request")
    request = make_request(args.binary, args.address)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(request, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
    print(f"SEMANTIC_BRANCHED_HUMAN_REVIEW_REQUESTED={len(request['certificate_fingerprints'])}")
    print("SEMANTIC_BRANCHED_HUMAN_REVIEW_CERTIFIED=0")


if __name__ == "__main__":
    main()
