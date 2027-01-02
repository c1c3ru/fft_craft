#!/usr/bin/env python3
"""Phase 1 of the T11 two-phase flow, specialised for the third proof
class `single_known_callee_stub_v1` (RE_COMPLETUDE_TASKS.md T12.2; spec
T06-T12-570-560.md, Q2 decidida 2026-12-17): a straight-line function
with exactly ONE call to a KNOWN callee, executed under an EXPLICIT
stub. First instance: `compress` (0x73ad4, 28 bytes) -> `compress2`
(0x73a2c). Second instance (ataque-92): `operator delete[]`
(0x2c9121, 8 bytes, Thumb) -> `operator delete` (0x2c9114); its
differ lives in `delete_array_differ.py` and its review request in
`SEMANTIC_SINGLECALL_REVIEW_REQUEST_R2.json`. Register discipline for
the second instance is scoped by the independent review (D1): only r3,
sp and r0 passthrough are wrapper properties; r1/r2/r12 and LR are
stubbed-execution observations.

Why a new module instead of reusing `semantic_review_protocol`:
that protocol is BX-LR-specific by construction -- `make_request`
requires `proof_class == gate.SCOPE`, `size == 4` and
`instruction_encoding == "1eff2fe1"`, and `fingerprint()` requires the
BX-LR field set (`instruction_encoding`, `contract`). A single-call
record has none of those (28 bytes, no single instruction encoding),
so this module mirrors the BX-LR protocol's shape -- same top-level
request schema, same `review_protocol` string, same "approval is read
from GitHub, never fabricated" rule -- with a single-call-specific
fingerprint and a single-call-specific live proof:

- the record's fields (pre/postconditions, control flow, memory
  effects, test evidence, body digest, callee);
- the exact differ code, bound by sha256 of this repo's
  `semantic_single_call_differ.py` at request time, so a later edit to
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
`single_known_callee_stub_v1` records to `verify_single_call` with the
registered differ and verify the remote review against a single-call
request path (see `semantic_certificate_gate.py`).

This module never writes `semantic-certificates.json` and never marks
anything certified. The callee itself (`compress2`) is NOT covered by
this class: the stub stands in for its documented zlib contract only.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

import semantic_certificate_gate as gate
import semantic_evidence
import semantic_single_call_contract as single_call
import semantic_single_call_differ as differ_mod
import delete_array_differ as delete_array_mod
import semantic_review_protocol as protocol

ADDRESS = "00073ad4"
DELETE_ARRAY_ADDRESS = "002c9121"
REVIEW_BASE = "FFT_Android_Mod/docs/re-results/"
REVIEW_FILENAME = re.compile(r"SEMANTIC_SINGLECALL_REVIEW_REQUEST(?:_R(?:[2-9]|[1-9][0-9]+))?\.json\Z")
REVIEW_PATH = REVIEW_BASE + "SEMANTIC_SINGLECALL_REVIEW_REQUEST.json"
REVIEW_PATH_R2 = REVIEW_BASE + "SEMANTIC_SINGLECALL_REVIEW_REQUEST_R2.json"

SINGLE_FINGERPRINT_FIELDS = (
    "binary_sha256", "size", "proof_class", "scope",
    "instruction_sha256", "contract",
    "preconditions", "postconditions", "control_flow", "memory_effects",
    "test_evidence", "differ_sha256", "callee", "callee_name",
)


def is_single_review_request_path(path):
    """Accept only enumerated versioned immutable single-call review requests."""
    return (isinstance(path, str) and path.startswith(REVIEW_BASE)
            and REVIEW_FILENAME.fullmatch(path[len(REVIEW_BASE):]) is not None)


def _differ_module_for(address):
    """Per-instance differ module: compress uses the shared differ,
    operator delete[] its own (`delete_array_differ.py`)."""
    if address == ADDRESS:
        return differ_mod
    if address == DELETE_ARRAY_ADDRESS:
        return delete_array_mod
    raise ValueError(f"no registered single-call review instance for {address}")


def _differ_fn_for(address):
    if address == ADDRESS:
        return differ_mod.compress_differ
    if address == DELETE_ARRAY_ADDRESS:
        return delete_array_mod.delete_array_differ
    raise ValueError(f"no registered single-call review instance for {address}")


def differ_sha256(address=ADDRESS):
    return hashlib.sha256(
        Path(_differ_module_for(address).__file__).read_bytes()).hexdigest()


def single_fingerprint(address, record):
    """Canonical binding to the exact address, body digest, scope,
    callee and differ code. Mirrors protocol.fingerprint's canonical
    JSON form."""
    if not isinstance(record, dict) or not isinstance(address, str):
        raise ValueError("invalid semantic contract")
    if len(address) != 8 or any(c not in "0123456789abcdef" for c in address):
        raise ValueError("address must be eight lowercase hex digits")
    if any(field not in record for field in SINGLE_FINGERPRINT_FIELDS):
        raise ValueError("missing field in single-call contract fingerprint")
    content = {"address": address,
               **{name: record[name] for name in SINGLE_FINGERPRINT_FIELDS}}
    raw = json.dumps(content, sort_keys=True, ensure_ascii=True,
                     separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def draft_record(digest, address=ADDRESS):
    """The phase-1 (partial, uncertified) record for one instance
    (`compress` by default; `operator delete[]` for 002c9121).

    `reviewer` stays None until phase 2: no human has approved anything
    yet, and the gate refuses any record whose reviewer metadata is not
    a real GitHub APPROVED review.
    """
    if address == ADDRESS:
        return {
            "status": "partial",
            "proof_class": gate.SINGLE_CALL_SCOPE,
            "scope": gate.SINGLE_CALL_SCOPE,
            "binary_sha256": digest,
            "size": differ_mod.SIZE,
            "name": "compress(Bytef *dest, uLongf *destLen, const Bytef *source, uLong sourceLen)",
            "instruction_sha256": differ_mod.BODY_SHA256,
            "contract": (
                "compress: single straight-line block, exactly one bl to "
                "compress2 (0x73a2c) with level -1 (Z_DEFAULT_COMPRESSION) "
                "forwarded on the stack at [sp] per AAPCS; r0=dest, r1=destLen, "
                "r2=source, r3=sourceLen forwarded verbatim; the stub's return "
                "is propagated verbatim in r0; r1/r2/r3/ip/sp/lr discipline per "
                "the differ; the wrapper itself writes only to the stack "
                "(saved LR + level slot); the callee compress2 is NOT covered "
                "-- only its documented zlib contract via the explicit stub"
            ),
            "differ_sha256": differ_sha256(address),
            "differ_module": "docs/re-tools/semantic_single_call_differ.py",
            "callee": f"{differ_mod.CALLEE:08x}",
            "callee_name": differ_mod.CALLEE_NAME,
            "preconditions": [
                "ARM state at entry; dest, destLen and source point to mapped readable memory",
                "valid mapped LR destination; normal execution context",
            ],
            "postconditions": [
                "r0 is the callee return value, propagated verbatim (zlib codes Z_OK=0, Z_STREAM_ERROR=-2, Z_MEM_ERROR=-4, Z_BUF_ERROR=-5, or any stubbed value)",
                "r1/r2/r3 intact; r12 (ip) == 0xFFFFFFFF (the level); sp restored; lr == 0x73ae8 (the return address the bl itself wrote)",
                "DEST/DESTLEN/SRC buffers byte-identical -- the wrapper writes nothing into its arguments",
            ],
            "memory_effects": [
                "exactly 2 writes, both inside the harness stack page: the saved LR and the level slot at [sp]",
            ],
            "control_flow": list(gate.SINGLE_CALL_CONTROL_FLOW),
            "test_evidence": [
                "Unicorn differential vs. independent zlib-API reference, 7 deterministic cases, 7 instructions each, exactly one stubbed call to compress2",
            ],
            "reviewer": None,
        }
    if address == DELETE_ARRAY_ADDRESS:
        return {
            "status": "partial",
            "proof_class": gate.SINGLE_CALL_SCOPE,
            "scope": gate.SINGLE_CALL_SCOPE,
            "binary_sha256": digest,
            "size": delete_array_mod.SIZE,
            "name": "operator delete[](void*)",
            "instruction_sha256": delete_array_mod.BODY_SHA256,
            "contract": (
                "operator delete[]: single straight-line Thumb block, "
                "exactly one bl to operator delete (0x2c9114); r0 "
                "forwarded verbatim (including NULL); the wrapper itself "
                "writes only the 8 push bytes on the stack; r3 preserved "
                "(push/pop), sp restored, r0 after the call is whatever "
                "the callee leaves (the wrapper does not touch r0 after "
                "the call); r1/r2/r12 and LR values observed in the "
                "stubbed execution (r1/r2/r12 intact, lr == 0x2c9127) "
                "are observations of the stubbed execution only, not "
                "wrapper guarantees -- with the real callee, r1/r2/r12 "
                "are caller-saved (AAPCS) and LR is overwritten by the "
                "callee's own bl (observed 0x2c911f on the non-null "
                "path); the callee operator delete is NOT covered -- "
                "only its documented C++ contract via the explicit stub"
            ),
            "differ_sha256": differ_sha256(address),
            "differ_module": "docs/re-tools/delete_array_differ.py",
            "callee": f"{delete_array_mod.CALLEE:08x}",
            "callee_name": delete_array_mod.CALLEE_NAME,
            "preconditions": [
                "Thumb state at entry; valid mapped LR destination; normal execution context",
            ],
            "postconditions": [
                "r0 is the stub return value, propagated verbatim (the callee returns void: no return contract is claimed for operator delete)",
                "r3 preserved; sp restored to the harness value; r1/r2/r12/lr as observed in the stubbed execution (r1/r2/r12 intact, r12 == 0x77777777, lr == 0x2c9127) -- stubbed-execution observations, not wrapper guarantees",
                "PTR_A/PTR_B buffers byte-identical -- the wrapper writes nothing into its arguments",
            ],
            "memory_effects": [
                "exactly 2 writes, 8 bytes, both inside the harness stack page: the push {r3, lr}",
            ],
            "control_flow": list(gate.SINGLE_CALL_CONTROL_FLOW),
            "test_evidence": [
                "Unicorn differential vs. independent stub contract, 7 deterministic cases, 3 instructions each, exactly one stubbed call to operator delete (0x2c9114)",
            ],
            "reviewer": None,
        }
    raise ValueError(f"no registered single-call review instance for {address}")


_INSTRUCTIONS = {
    ADDRESS: (
        "Review the exact original ELF body at 0x73ad4 (28 bytes), "
        "the single bl to compress2 (0x73a2c) with level -1 forwarded "
        "on the stack, the 7-case Unicorn differential report, and "
        "each contract fingerprint. Approve this PR only if you accept "
        "the contract on its own merits. Approval does not certify "
        "anything by itself: a second PR promotes the ledger entry, "
        "and the gate re-runs the live proof before accepting it. "
        "The callee compress2 itself is NOT covered by this class."
    ),
    DELETE_ARRAY_ADDRESS: (
        "Review the exact original ELF body at 0x2c9121 (8 bytes, "
        "Thumb), the single bl to operator delete (0x2c9114) with r0 "
        "forwarded verbatim (including NULL), the 7-case Unicorn "
        "differential report, and each contract fingerprint. Register "
        "discipline is scoped: only r3, sp and r0 passthrough are "
        "wrapper properties; r1/r2/r12 and LR values are "
        "stubbed-execution observations (with the real callee, LR is "
        "0x2c911f on the non-null path). Approve this PR only if you "
        "accept the contract on its own merits. Approval does not "
        "certify anything by itself: a second PR promotes the ledger "
        "entry, and the gate re-runs the live proof before accepting "
        "it. The callee operator delete itself is NOT covered by this "
        "class."
    ),
}


def make_request(binary, address=ADDRESS):
    """Build the phase-1 review request, after re-running the full live
    proof (structural re-check + 7-case differential). Raises on any
    failure; a request is only built from a currently-passing proof."""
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
    if not single_call.is_single_known_callee(code, physical, differ_module.CALLEE,
                                              is_thumb=is_thumb):
        raise ValueError("ELF body is not a single straight-line block with exactly one bl to the declared callee")
    report = _differ_fn_for(address)(
        binary, differ_module.ADDRESS, differ_module.SIZE, record)
    if not report.get("match"):
        raise ValueError(f"live differential did not match: {report.get('reason')}")
    return {
        "schema": 1, "review_protocol": protocol.PROTOCOL,
        "elf_sha256": digest,
        "status": "human_review_requested",
        "certified": False,
        "certificate_fingerprints": {
            address: single_fingerprint(address, record),
        },
        "differ_sha256": differ_sha256(address),
        "instructions_to_reviewer": _INSTRUCTIONS[address],
    }


def verify_request(binary, request_path, address=ADDRESS):
    """Revalidate a historical single-call review request: fingerprint,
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
            or request["differ_sha256"] != differ_sha256(address)
            or not isinstance(request["instructions_to_reviewer"], str)
            or not request["instructions_to_reviewer"].strip()):
        raise ValueError("invalid original ELF single-call review request")
    fingerprints = request["certificate_fingerprints"]
    if (not isinstance(fingerprints, dict) or set(fingerprints) != {address}):
        raise ValueError("invalid reviewed address set")
    record = draft_record(digest, address)
    if single_fingerprint(address, record) != fingerprints[address]:
        raise ValueError(f"reviewed fingerprint mismatch at {address}")
    differ_module = _differ_module_for(address)
    report = _differ_fn_for(address)(
        binary, differ_module.ADDRESS, differ_module.SIZE, record)
    if not report.get("match"):
        raise ValueError(f"reviewed differential execution failed: {report.get('reason')}")
    print(f"SEMANTIC_SINGLECALL_REVIEW_REQUEST_REVERIFIED={len(fingerprints)}")
    print("SEMANTIC_SINGLECALL_REVIEW_REQUEST_NEW_CERTIFICATIONS=0")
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
    single-call request): the declared reviewer must have left a human
    APPROVED review on the exact head of the PR that added the
    review-request file, on the declared date, and the approved request
    content must carry this record's single-call fingerprint. In this solo repo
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
    fingerprint = single_fingerprint(address, record)
    changed = [file for file in files if
               is_single_review_request_path(file.get("filename"))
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
                   help="review instance address (default: compress 00073ad4)")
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
    print(f"SEMANTIC_SINGLECALL_HUMAN_REVIEW_REQUESTED={len(request['certificate_fingerprints'])}")
    print("SEMANTIC_SINGLECALL_HUMAN_REVIEW_CERTIFIED=0")


if __name__ == "__main__":
    main()
