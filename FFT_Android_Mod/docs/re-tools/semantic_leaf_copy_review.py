#!/usr/bin/env python3
"""Phase 1 of the T11 two-phase flow, specialised for the second proof
class `pure_leaf_copy_v1` (RE_COMPLETUDE_TASKS.md T12.1; spec
T06-T12-570-560.md, T12.1).

Why a new module instead of reusing `semantic_review_protocol`:
that protocol is BX-LR-specific by construction -- `make_request`
requires `proof_class == gate.SCOPE`, `size == 4` and
`instruction_encoding == "1eff2fe1"`, and `fingerprint()` requires the
BX-LR field set (`instruction_encoding`, `contract`). A leaf-copy
record has none of those (120 bytes, no single instruction encoding,
no `contract` field), so `fingerprint("001d9ee0", record)` raises
`ValueError: missing field in contract fingerprint` (verified live
2026-12-17). This module mirrors the BX-LR protocol's shape -- same
top-level request schema, same `review_protocol` string, same
"approval is read from GitHub, never fabricated" rule -- with a
leaf-specific fingerprint and a leaf-specific live proof:

- the record's fields (pre/postconditions, control flow, memory
  effects, test evidence, body digest);
- the exact differ code, bound by sha256 of this repo's
  `semantic_leaf_copy_differ.py` at request time, so a later edit to
  the differ invalidates the reviewed request instead of silently
  changing what was approved.

Stage one (this module, `make_request`) publishes a review-only
fingerprint manifest. A human reviews that PR on GitHub (in this solo
repo, the repository owner ``c1c3ru`` -- decided 2026-12-18; the gate
still requires a human ``type: User`` APPROVED review on the exact head
(or, since 2027-01-01, a COMMENTED review whose body is exactly
'Aprovado'/'Aproved' when the reviewer is the PR author),
never a bot). Stage two (a later PR, after that approval) promotes the matching
partial ledger entry to `certified` -- the gate must dispatch
`pure_leaf_copy_v1` records to `verify_leaf_copy` with the registered
differ and verify the remote review against a leaf request path (see
the proposed `semantic_certificate_gate.py` / `semantic_review_protocol.py`
diffs noted in `t12-analise.md`; the gate does NOT dispatch leaf-copy
records today).

This module never writes `semantic-certificates.json` and never marks
anything certified.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

import semantic_certificate_gate as gate
import semantic_evidence
import semantic_leaf_copy_contract as leaf_copy
import semantic_leaf_copy_differ as differ_mod
import semantic_review_protocol as protocol

ADDRESS = "001d9ee0"
REVIEW_BASE = "FFT_Android_Mod/docs/re-results/"
REVIEW_FILENAME = re.compile(r"SEMANTIC_LEAFCOPY_REVIEW_REQUEST(?:_R(?:[2-9]|[1-9][0-9]+))?\.json\Z")
REVIEW_PATH = REVIEW_BASE + "SEMANTIC_LEAFCOPY_REVIEW_REQUEST.json"

LEAF_FINGERPRINT_FIELDS = (
    "binary_sha256", "size", "proof_class", "scope",
    "instruction_sha256", "contract",
    "preconditions", "postconditions", "control_flow", "memory_effects",
    "test_evidence", "differ_sha256",
)


def is_leaf_review_request_path(path):
    """Accept only enumerated versioned immutable leaf-copy review requests."""
    return (isinstance(path, str) and path.startswith(REVIEW_BASE)
            and REVIEW_FILENAME.fullmatch(path[len(REVIEW_BASE):]) is not None)


def differ_sha256():
    return hashlib.sha256(
        Path(differ_mod.__file__).read_bytes()).hexdigest()


def leaf_fingerprint(address, record):
    """Canonical binding to the exact address, body digest, scope and
    differ code. Mirrors protocol.fingerprint's canonical JSON form."""
    if not isinstance(record, dict) or not isinstance(address, str):
        raise ValueError("invalid semantic contract")
    if len(address) != 8 or any(c not in "0123456789abcdef" for c in address):
        raise ValueError("address must be eight lowercase hex digits")
    if any(field not in record for field in LEAF_FINGERPRINT_FIELDS):
        raise ValueError("missing field in leaf-copy contract fingerprint")
    content = {"address": address,
               **{name: record[name] for name in LEAF_FINGERPRINT_FIELDS}}
    raw = json.dumps(content, sort_keys=True, ensure_ascii=True,
                     separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def draft_record(digest):
    """The phase-1 (partial, uncertified) record for copy_entry_coord.

    `reviewer` stays None until phase 2: no human has approved anything
    yet, and the gate refuses any record whose reviewer metadata is not
    a real GitHub APPROVED review.
    """
    return {
        "status": "partial",
        "proof_class": gate.LEAF_COPY_SCOPE,
        "scope": gate.LEAF_COPY_SCOPE,
        "binary_sha256": digest,
        "size": differ_mod.SIZE,
        "name": "copy_entry_coord(BWORK*, EDATA*)",
        "instruction_sha256": differ_mod.BODY_SHA256,
        "contract": (
            "copy_entry_coord: BWORK+0x4f/0x50/0x51/0x184/0x186 written "
            "from EDATA+0x19/0x1a/0x1b/0x1e/0x1f per NOTES sec. 658 "
            "(bit 6 of BWORK+0x51 preserved; +0x184 zero-extended); "
            "r0, r1, r4, lr, sp preserved; no branches, no calls"
        ),
        "differ_sha256": differ_sha256(),
        "differ_module": "docs/re-tools/semantic_leaf_copy_differ.py",
        "preconditions": [
            "ARM state at entry; BWORK* in r0 and EDATA* in r1 point to mapped readable memory",
            "BWORK buffer is at least 0x1e6 bytes (confirmed sizeof(BWORK)); EDATA bytes 0x19..0x1f readable",
            "valid mapped LR destination; normal execution context",
        ],
        "postconditions": [
            "BWORK+0x4f = EDATA+0x19; BWORK+0x50 = EDATA+0x1a",
            "BWORK+0x51 bit-merged from EDATA+0x1b (bit 7; bits 0-1 with bits 2-3 cleared; bits 4-5; bit 6 preserved)",
            "BWORK+0x184 = zero-extended halfword of EDATA+0x1e (high byte 0); BWORK+0x186 = EDATA+0x1f",
            "r0, r1, r4, lr, sp preserved; no other BWORK/EDATA byte changed",
        ],
        "memory_effects": [
            "writes fixed offsets 0x4f, 0x50, 0x51, 0x184, 0x185, 0x186 of BWORK from EDATA; reads EDATA+0x19/0x1a/0x1b/0x1e/0x1f only",
        ],
        "control_flow": list(gate.LEAF_COPY_CONTROL_FLOW),
        "test_evidence": [
            "Unicorn differential vs. independent Python reference (NOTES sec. 658), 7 deterministic cases, 30 instructions each",
        ],
        "reviewer": None,
    }


def make_request(binary):
    """Build the phase-1 review request, after re-running the full live
    proof (structural re-check + 7-case differential). Raises on any
    failure; a request is only built from a currently-passing proof."""
    binary = Path(binary)
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    if digest != differ_mod.ELF_SHA256:
        raise ValueError("ELF digest does not match the reference ELF")
    record = draft_record(digest)
    code = semantic_evidence.read_function(binary, differ_mod.ADDRESS, differ_mod.SIZE)
    if hashlib.sha256(code).hexdigest() != differ_mod.BODY_SHA256:
        raise ValueError("ELF body digest changed since the reference was derived")
    if not leaf_copy.is_pure_leaf_copy(code, differ_mod.ADDRESS, is_thumb=False):
        raise ValueError("ELF body is not a pure branch-free, call-free leaf copy")
    report = differ_mod.copy_entry_coord_differ(
        binary, differ_mod.ADDRESS, differ_mod.SIZE, record)
    if not report.get("match"):
        raise ValueError(f"live differential did not match: {report.get('reason')}")
    return {
        "schema": 1, "review_protocol": protocol.PROTOCOL,
        "elf_sha256": digest,
        "status": "human_review_requested",
        "certified": False,
        "certificate_fingerprints": {
            ADDRESS: leaf_fingerprint(ADDRESS, record),
        },
        "differ_sha256": differ_sha256(),
        "instructions_to_reviewer": (
            "Review the exact original ELF body at 0x1d9ee0 (120 bytes), "
            "the NOTES sec. 658 pseudocode it is claimed to implement, the "
            "7-case Unicorn differential report, and each contract "
            "fingerprint. Approve this PR only if you accept the contract "
            "on its own merits. Approval does not certify anything by "
            "itself: a second PR promotes the ledger entry, and the gate "
            "re-runs the live proof before accepting it."
        ),
    }


def verify_request(binary, request_path):
    """Revalidate a historical leaf-copy review request: fingerprint,
    ELF binding, structural shape and live differential must all still
    hold. Raises on any mismatch."""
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
            or request["differ_sha256"] != differ_sha256()
            or not isinstance(request["instructions_to_reviewer"], str)
            or not request["instructions_to_reviewer"].strip()):
        raise ValueError("invalid original ELF leaf-copy review request")
    fingerprints = request["certificate_fingerprints"]
    if (not isinstance(fingerprints, dict) or set(fingerprints) != {ADDRESS}):
        raise ValueError("invalid reviewed address set")
    record = draft_record(digest)
    if leaf_fingerprint(ADDRESS, record) != fingerprints[ADDRESS]:
        raise ValueError("reviewed fingerprint mismatch at 001d9ee0")
    report = differ_mod.copy_entry_coord_differ(
        binary, differ_mod.ADDRESS, differ_mod.SIZE, record)
    if not report.get("match"):
        raise ValueError(f"reviewed differential execution failed: {report.get('reason')}")
    print(f"SEMANTIC_LEAFCOPY_REVIEW_REQUEST_REVERIFIED={len(fingerprints)}")
    print("SEMANTIC_LEAFCOPY_REVIEW_REQUEST_NEW_CERTIFICATIONS=0")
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
    leaf-copy request): the declared reviewer must have left a human
    APPROVED review on the exact head of the PR that added the
    review-request file, on the declared date, and the approved request
    content must carry this record's leaf fingerprint. In this solo repo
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
    fingerprint = leaf_fingerprint(address, record)
    changed = [file for file in files if
               is_leaf_review_request_path(file.get("filename"))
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
    args = p.parse_args()
    if args.verify_request is not None:
        if args.output is not None:
            p.error("--verify-request cannot be used with --output")
        verify_request(args.binary, args.verify_request)
        return
    if args.output is None:
        p.error("--output is required when creating a new review request")
    request = make_request(args.binary)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(request, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
    print(f"SEMANTIC_LEAFCOPY_HUMAN_REVIEW_REQUESTED={len(request['certificate_fingerprints'])}")
    print("SEMANTIC_LEAFCOPY_HUMAN_REVIEW_CERTIFIED=0")


if __name__ == "__main__":
    main()
