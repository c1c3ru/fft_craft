#!/usr/bin/env python3
"""Fail-closed validation gate for *approved*, scoped semantic certificates.

This gate never produces approvals, nor converts a machine-test PASS to a
human-reviewed certificate. Initial supported contract class: exact original
A32 BX LR one-instruction function, under normal valid-return preconditions.
For every approved record, CI checks ELF bytes and reruns differential
Unicorn against an independent normal-instruction-state model.
"""
import argparse
import base64
import datetime
import hashlib
import json
import re
from pathlib import Path

from github_review_api import fetch_review_json

import semantic_coverage
import semantic_evidence
import semantic_bxlr_contract_pilot as bxlr
import semantic_leaf_copy_contract as leaf_copy
import semantic_single_call_contract as single_call
import semantic_single_known_callee_branched_contract as branched

SCOPE = "original_a32_bxlr_normal_return_v1"
LEAF_COPY_SCOPE = leaf_copy.SCOPE
LEAF_COPY_CONTROL_FLOW = (leaf_copy.CONTROL_FLOW_CLAIM,)
SINGLE_CALL_SCOPE = single_call.SCOPE
SINGLE_CALL_CONTROL_FLOW = (single_call.CONTROL_FLOW_CLAIM,)
BRANCHED_SCOPE = branched.SCOPE
BRANCHED_CONTROL_FLOW = (branched.CONTROL_FLOW_CLAIM,)
PR_RE = re.compile(r"^https://github\.com/c1c3ru/fft_craft/pull/[1-9][0-9]*$")
PRECONDITIONS = (
    "ARM state at entry", "executable mapped 4-byte instruction",
    "valid mapped LR destination", "normal execution context",
)
POSTCONDITIONS = (
    "PC=LR & ~1", "CPSR.T=LR & 1",
    "other CPSR bits preserved", "R0-R14 preserved",
)
MEMORY_EFFECTS = ("none in the decoded function body",)
CONTROL_FLOW = ("only unconditional BX LR; no internal callees",)
REQUIRED_EVIDENCE = (
    "original ELF instruction", "Capstone exact opcode",
    "independent pure A32 BX LR transition model",
    "Unicorn PC/CPSR/general-register/memory differential",
)

REVIEW_REQUIRED = (
    "type", "name", "github_login", "decision", "approval_pr",
    "review_protocol",
    "approved_at", "notes",
)


def verify_one(record, row, binary, digest, reader=None, executor=None):
    if record.get("status") != "certified":
        raise ValueError("gate only validates explicitly certified records")
    if (record.get("proof_class") != SCOPE
            or row["size"] != 4
            or record.get("size") != 4
            or record.get("binary_sha256") != digest
            or record.get("scope") != "normal_a32_valid_abi_return"
            or record.get("instruction_encoding") != "1eff2fe1"):
        raise ValueError("unsupported semantic proof class or invalid ELF binding")
    review = record.get("reviewer")
    if not isinstance(review, dict) or any(
            not isinstance(review.get(k), str) or not review[k].strip()
            for k in REVIEW_REQUIRED):
        raise ValueError("human reviewer metadata is missing")
    import semantic_review_protocol as protocol
    if review["review_protocol"] != protocol.PROTOCOL:
        raise ValueError("unsupported human review protocol")
    if (review["type"] != "human" or review["decision"] != "approved"
            or not PR_RE.fullmatch(review["approval_pr"])
            or review["github_login"].strip().lower().endswith("[bot]")
            or review["github_login"].strip().lower() in
            {"bot", "ci", "automated", "pending", "unknown"}):
        raise ValueError("not an explicit recorded human review")
    if (record.get("preconditions") != list(PRECONDITIONS)
            or record.get("postconditions") != list(POSTCONDITIONS)
            or record.get("memory_effects") != list(MEMORY_EFFECTS)
            or record.get("control_flow") != list(CONTROL_FLOW)
            or record.get("test_evidence") != list(REQUIRED_EVIDENCE)):
        raise ValueError("approved BX LR proof must match full scoped contract")
    reader = reader or semantic_evidence.read_function
    executor = executor or bxlr.verify_interworking
    address = int(row["address"], 16)
    original = reader(binary, address, 4)
    if original.hex() != "1eff2fe1":
        raise ValueError("ELF no longer contains a full A32 BX LR body")
    if record.get("instruction_sha256") != hashlib.sha256(original).hexdigest():
        raise ValueError("instruction digest does not match original ELF")
    if record["contract"] != bxlr.isa_contract(original):
        raise ValueError("contract specification differs from actual instruction")
    # Machine observations are deliberately checked live, never trusted from
    # an arbitrary JSON count or old artifact alone.
    count = executor(address, original)
    if count != 32:
        raise ValueError("insufficient independent ARM/Thumb differential tests")
    return True


LEAF_COPY_REQUIRED_FIELDS = (
    "preconditions", "postconditions", "memory_effects",
    "control_flow", "test_evidence",
)


def verify_leaf_copy(record, row, binary, digest, reader=None, differ=None):
    """Second proof class (RE_COMPLETUDE_TASKS.md T12): a bounded,
    branch-free, call-free field read/write ("getter/setter" in T12's
    wording), proved by live structural re-check plus a live differential
    re-run against an independently-derived reference -- never by trusting
    a stored JSON count, and never by reusing the BX LR validator's own
    instruction-level contract on a multi-instruction function.
    """
    if record.get("status") != "certified":
        raise ValueError("gate only validates explicitly certified records")
    if (record.get("proof_class") != LEAF_COPY_SCOPE
            or record.get("scope") != LEAF_COPY_SCOPE
            or record.get("binary_sha256") != digest
            or record.get("size") != row["size"]):
        raise ValueError("unsupported semantic proof class or invalid ELF binding")
    for field in LEAF_COPY_REQUIRED_FIELDS:
        value = record.get(field)
        if not isinstance(value, list) or not value or any(
                not isinstance(item, str) or not item.strip() for item in value):
            raise ValueError(f"approved leaf-copy proof missing complete '{field}'")
    if record["control_flow"] != list(LEAF_COPY_CONTROL_FLOW):
        raise ValueError("leaf-copy proof must match the fixed no-branch/no-call control-flow claim")
    review = record.get("reviewer")
    if not isinstance(review, dict) or any(
            not isinstance(review.get(k), str) or not review[k].strip()
            for k in REVIEW_REQUIRED):
        raise ValueError("human reviewer metadata is missing")
    import semantic_review_protocol as protocol
    if review["review_protocol"] != protocol.PROTOCOL:
        raise ValueError("unsupported human review protocol")
    if (review["type"] != "human" or review["decision"] != "approved"
            or not PR_RE.fullmatch(review["approval_pr"])
            or review["github_login"].strip().lower().endswith("[bot]")
            or review["github_login"].strip().lower() in
            {"bot", "ci", "automated", "pending", "unknown"}):
        raise ValueError("not an explicit recorded human review")

    reader = reader or semantic_evidence.read_function
    address = int(row["address"], 16)
    is_thumb = bool(address & 1)
    original = reader(binary, address, row["size"])
    # Re-derive the structural shape from the CURRENT bytes -- a proof
    # written for one function, or for a function that grew a callee or a
    # branch since, must fail here rather than being accepted on an old
    # claim. This is also what rejects "BX LR proof applied to another
    # function": the BX LR scope literally cannot appear here (checked
    # above), and this check independently rejects anything that is not
    # actually a pure leaf copy, regardless of which proof_class string
    # was written in the record.
    if not leaf_copy.is_pure_leaf_copy(original, address, is_thumb=is_thumb):
        raise ValueError("ELF body is not a pure branch-free, call-free leaf copy")
    if record.get("instruction_sha256") != hashlib.sha256(original).hexdigest():
        raise ValueError("body digest does not match original ELF")

    # Machine observations are deliberately checked live, via the T10
    # differential harness, never trusted from a stored report alone.
    differ = differ or _default_leaf_copy_differ
    report = differ(binary, address, row["size"], record)
    if not isinstance(report, dict) or not report.get("match"):
        raise ValueError("live differential re-run did not match the declared reference")
    return True


def _default_leaf_copy_differ(binary, address, size, record):
    """Real (non-test) differential re-run: delegates to whatever harness
    module the record declares, so the gate never hardcodes one function's
    buffers/inputs. Kept separate from verify_leaf_copy so tests can inject
    a fake `differ` without importing differential_harness at all.
    """
    raise NotImplementedError(
        "no default live differential runner wired up yet -- callers must "
        "pass an explicit `differ`; see T13 for a per-function integration")


def verify_single_call(record, row, binary, digest, reader=None, differ=None):
    """Third proof class (RE_COMPLETUDE_TASKS.md T12.2): a straight-line
    function with exactly ONE call to a KNOWN callee, executed under an
    EXPLICIT stub (`compress` -> `compress2` is the first instance),
    proved by live structural re-check plus a live differential re-run
    against the stub contract -- never by trusting a stored JSON count,
    and never by reusing the BX LR or leaf-copy validators on a function
    that calls. The callee itself is NOT covered here: only its
    documented contract via the explicit stub.
    """
    if record.get("status") != "certified":
        raise ValueError("gate only validates explicitly certified records")
    if (record.get("proof_class") != SINGLE_CALL_SCOPE
            or record.get("scope") != SINGLE_CALL_SCOPE
            or record.get("binary_sha256") != digest
            or record.get("size") != row["size"]):
        raise ValueError("unsupported semantic proof class or invalid ELF binding")
    for field in LEAF_COPY_REQUIRED_FIELDS:
        value = record.get(field)
        if not isinstance(value, list) or not value or any(
                not isinstance(item, str) or not item.strip() for item in value):
            raise ValueError(f"approved single-call proof missing complete '{field}'")
    if record["control_flow"] != list(SINGLE_CALL_CONTROL_FLOW):
        raise ValueError("single-call proof must match the fixed single-bl-to-declared-callee control-flow claim")
    callee = record.get("callee")
    if (not isinstance(callee, str) or len(callee) != 8
            or any(c not in "0123456789abcdef" for c in callee)):
        raise ValueError("single-call proof must declare its callee as eight lowercase hex digits")
    review = record.get("reviewer")
    if not isinstance(review, dict) or any(
            not isinstance(review.get(k), str) or not review[k].strip()
            for k in REVIEW_REQUIRED):
        raise ValueError("human reviewer metadata is missing")
    import semantic_review_protocol as protocol
    if review["review_protocol"] != protocol.PROTOCOL:
        raise ValueError("unsupported human review protocol")
    if (review["type"] != "human" or review["decision"] != "approved"
            or not PR_RE.fullmatch(review["approval_pr"])
            or review["github_login"].strip().lower().endswith("[bot]")
            or review["github_login"].strip().lower() in
            {"bot", "ci", "automated", "pending", "unknown"}):
        raise ValueError("not an explicit recorded human review")

    reader = reader or semantic_evidence.read_function
    address = int(row["address"], 16)
    is_thumb = bool(address & 1)
    # Thumb functions are keyed by their marked (odd) address, but the
    # ELF read and the Capstone structural check need the physical
    # (even) entry: read_function rejects odd starts, and disassembling
    # from the marked address shifts every instruction address by one,
    # so the `bl` target computes one byte high (0x2c9115 instead of
    # 0x2c9114 for operator delete[]). ARM addresses are even, so this
    # is a no-op for them. The live differ below still receives the
    # marked address -- it checks it and reads via PHYSICAL itself.
    physical = address & ~1
    original = reader(binary, physical, row["size"])
    # Re-derive the structural shape from the CURRENT bytes -- a proof
    # written for one function, or for a function that grew a second
    # callee, a branch, or a computed jump since, must fail here rather
    # than being accepted on an old claim. This is also what rejects a
    # BX LR or pure leaf-copy proof misapplied here: neither class can
    # pass a check that requires exactly one `bl` to the declared
    # callee, regardless of which proof_class string was written in
    # the record.
    if not single_call.is_single_known_callee(
            original, physical, int(callee, 16), is_thumb=is_thumb):
        raise ValueError("ELF body is not a single straight-line block with exactly one bl to the declared callee")
    if record.get("instruction_sha256") != hashlib.sha256(original).hexdigest():
        raise ValueError("body digest does not match original ELF")

    # Machine observations are deliberately checked live, via the T10
    # differential harness, never trusted from a stored report alone.
    differ = differ or _default_single_call_differ
    report = differ(binary, address, row["size"], record)
    if not isinstance(report, dict) or not report.get("match"):
        raise ValueError("live differential re-run did not match the declared reference")
    return True


def _default_single_call_differ(binary, address, size, record):
    """Real (non-test) differential re-run: delegates to the registered
    per-function differ (see `_single_call_differ_for`), so the gate
    never hardcodes one function's stub contract. Kept separate from
    `verify_single_call` so tests can inject a fake `differ` without
    importing differential_harness at all.
    """
    raise NotImplementedError(
        "no default live differential runner wired up yet -- callers must "
        "pass an explicit `differ`; see T13 for a per-function integration")


def _branched_int(value):
    """Normalise an address/word spelling (int, or hex-digit string)
    to int, so a record written in JSON and a live analysis in ints
    compare equal. Raises ValueError on anything that is neither."""
    if isinstance(value, bool):
        raise ValueError("boolean is not an address")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9a-f]+", value.strip().lower()):
        return int(value.strip(), 16)
    raise ValueError("address value is neither an int nor hex digits")


def _branched_derived_equal(record, analysis):
    """Compare the record's CFG-derived fields against a live
    `analyze_branched_body` result. Paths compare as a set (the
    contract enumerates them in DFS order, the record lists them in
    spec order); branch sites compare as a set of
    (site, target, condition) triples; pool literals compare as
    {address: word} with both spellings normalised. `path_count`
    must agree with the number of re-derived paths."""
    if not isinstance(analysis, dict) or not analysis.get("ok"):
        return False
    try:
        record_sites = {
            (_branched_int(site["site"]), _branched_int(site["target"]),
             str(site["condition"]))
            for site in record.get("branch_sites", [])}
        live_sites = {
            (_branched_int(site["site"]), _branched_int(site["target"]),
             str(site["condition"]))
            for site in analysis.get("branch_sites", [])}
        record_paths = {
            tuple(_branched_int(addr) for addr in path)
            for path in record.get("paths", [])}
        live_paths = {
            tuple(_branched_int(addr) for addr in path)
            for path in analysis.get("paths", [])}
        record_pool = {
            _branched_int(addr): _branched_int(word)
            for addr, word in record.get("pool_literals", {}).items()}
        live_pool = {
            _branched_int(addr): _branched_int(word)
            for addr, word in analysis.get("pool_literals", {}).items()}
        return (record_sites == live_sites
                and record_paths == live_paths
                and record_pool == live_pool
                and _branched_int(record.get("return_site"))
                == _branched_int(analysis.get("return_site"))
                and record.get("path_count") == len(live_paths)
                == analysis.get("path_count"))
    except (ValueError, TypeError, AttributeError, KeyError):
        return False


def verify_single_known_callee_branched(record, row, binary, digest, reader=None, differ=None):
    """Fourth proof class (branched-class spec, 2026-12-25): a function
    with exactly ONE call to a KNOWN callee on EVERY path, an acyclic
    CFG with internal-only branches, a single return and an accounted
    literal pool (`__cxa_begin_cleanup` is the first instance), proved
    by live structural re-derivation plus a live differential re-run
    against the stub contract -- never by trusting a stored JSON count,
    and never by reusing the BX LR, leaf-copy or single-call validators
    on a function that branches. The callee itself is NOT covered here:
    only its documented contract via the explicit stub.
    """
    if record.get("status") != "certified":
        raise ValueError("gate only validates explicitly certified records")
    if (record.get("proof_class") != BRANCHED_SCOPE
            or record.get("scope") != BRANCHED_SCOPE
            or record.get("binary_sha256") != digest
            or record.get("size") != row["size"]):
        raise ValueError("unsupported semantic proof class or invalid ELF binding")
    for field in LEAF_COPY_REQUIRED_FIELDS:
        value = record.get(field)
        if not isinstance(value, list) or not value or any(
                not isinstance(item, str) or not item.strip() for item in value):
            raise ValueError(f"approved branched proof missing complete '{field}'")
    if record["control_flow"] != list(BRANCHED_CONTROL_FLOW):
        raise ValueError("branched proof must match the fixed acyclic-CFG single-bl control-flow claim")
    callee = record.get("callee")
    if (not isinstance(callee, str) or len(callee) != 8
            or any(c not in "0123456789abcdef" for c in callee)):
        raise ValueError("branched proof must declare its callee as eight lowercase hex digits")
    review = record.get("reviewer")
    if not isinstance(review, dict) or any(
            not isinstance(review.get(k), str) or not review[k].strip()
            for k in REVIEW_REQUIRED):
        raise ValueError("human reviewer metadata is missing")
    import semantic_review_protocol as protocol
    if review["review_protocol"] != protocol.PROTOCOL:
        raise ValueError("unsupported human review protocol")
    if (review["type"] != "human" or review["decision"] != "approved"
            or not PR_RE.fullmatch(review["approval_pr"])
            or review["github_login"].strip().lower().endswith("[bot]")
            or review["github_login"].strip().lower() in
            {"bot", "ci", "automated", "pending", "unknown"}):
        raise ValueError("not an explicit recorded human review")
    # The five CFG-derived fields must be present, not just equal
    # when re-derived: a record missing `pool_literals` would
    # otherwise pass on an instance whose live pool is empty (the
    # comparison defaults a missing field to {}).
    for field in ("branch_sites", "paths", "pool_literals",
                  "return_site", "path_count"):
        if field not in record:
            raise ValueError(
                f"branched proof missing derived field '{field}'")

    reader = reader or semantic_evidence.read_function
    address = int(row["address"], 16)
    is_thumb = bool(address & 1)
    # Same Thumb marked/physical split as verify_single_call: the ELF
    # read and the Capstone structural check need the physical (even)
    # entry; the live differ below still receives the marked address.
    physical = address & ~1
    original = reader(binary, physical, row["size"])
    # Re-derive the structural shape from the CURRENT bytes -- a proof
    # written for one function, or for a function that grew a second
    # callee, a branch, a cycle or a pool word since, must fail here
    # rather than being accepted on an old claim. The digest alone
    # binds the bytes; the re-derivation binds the record's claimed
    # CFG interpretation of those bytes.
    if not branched.is_single_known_callee_branched(
            original, physical, int(callee, 16), is_thumb=is_thumb):
        raise ValueError("ELF body is not a branched single-known-callee body with exactly one bl to the declared callee on every path")
    if record.get("instruction_sha256") != hashlib.sha256(original).hexdigest():
        raise ValueError("body digest does not match original ELF")
    analysis = branched.analyze_branched_body(
        original, physical, int(callee, 16), is_thumb=is_thumb)
    if not _branched_derived_equal(record, analysis):
        raise ValueError("live CFG re-derivation (branch sites, paths, pool literals, return site) differs from the approved record")

    # Machine observations are deliberately checked live, via the T10
    # differential harness, never trusted from a stored report alone.
    differ = differ or _default_branched_differ
    report = differ(binary, address, row["size"], record)
    if not isinstance(report, dict) or not report.get("match"):
        raise ValueError("live differential re-run did not match the declared reference")
    return True


def _default_branched_differ(binary, address, size, record):
    """Real (non-test) differential re-run: delegates to the registered
    per-function differ (see `_branched_differ_for`), so the gate
    never hardcodes one function's stub contract. Kept separate from
    `verify_single_known_callee_branched` so tests can inject a fake
    `differ` without importing differential_harness at all.
    """
    raise NotImplementedError(
        "no default live differential runner wired up yet -- callers must "
        "pass an explicit `differ`; see T13 for a per-function integration")


def github_json(path):
    """Fetch authenticated review evidence with bounded transient recovery."""
    return fetch_review_json(path)


def patch_promotes_address(patch, address):
    """Recognize a reviewable promotion of this precise ledger key in a PR diff."""
    if not isinstance(patch, str):
        return False
    current = None
    for line in patch.splitlines():
        if line.startswith("@@"):
            current = None
            continue
        if not line or line[0] not in "+- " or line.startswith(("+++", "---")):
            continue
        body = line[1:]
        key = re.match(r'^\s*"([0-9a-f]{8})"\s*:\s*\{', body)
        if key:
            current = key.group(1)
        if (line.startswith("+") and current == address
                and re.fullmatch(r'\s*"status"\s*:\s*"certified"\s*,?\s*', body)):
            return True
    return False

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


def verify_remote_review(record, address, provider=github_json):
    """Verify prior human approval of an immutable scoped proof request.

    The approved PR must contain an exact contract fingerprint, not the later
    partial->certified promotion. This avoids the unsatisfiable CI cycle where
    the reviewer identity/date would be needed before the PR could be approved.

    Solo-repo rule (decided 2026-12-18): the repository owner (``c1c3ru``)
    counts as a valid human reviewer, including on a request PR he authored
    himself -- there is no second human in this repo, so requiring a
    different login would block the first certification forever. What still
    holds: the reviewer must be a human (``type: User``, never a bot), the
    last review by that login must be APPROVED -- or, when the reviewer
    is the PR author, COMMENTED with body exactly 'Aprovado'/'Aproved'
    (decided 2027-01-01) -- on the exact head, and the approved request
    must carry this record's fingerprint.

    Solo-maintainer exception (decided 2027-01-01): GitHub blocks the PR
    author from submitting APPROVED, so when the declared reviewer IS the
    PR author, a COMMENTED review on the exact head also counts -- but
    only when its body is exactly "Aprovado" or "Aproved". A COMMENTED
    review by anyone else never counts. Nothing else loosens: fingerprint,
    head, human type and approval date are still enforced below.
    """
    import semantic_review_protocol as protocol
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
    # on the exact head, by a `type: User` account -- and
    # verify_one/verify_leaf_copy still reject bot logins. A bot or a
    # review that is neither never passes.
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
    fingerprint = protocol.fingerprint(address, record)
    changed = [file for file in files if
               protocol.is_review_request_path(file.get("filename"))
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
    # GitHub can truncate large unified diffs. A newly ADDED file is a
    # reliable PR-file fact; its entire content is fetched from the exact
    # reviewer-approved commit below and the fingerprint checked there.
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

def _leaf_copy_differ_for(address):
    """Registry of per-function live differs for `pure_leaf_copy_v1`
    (T12.1). There is deliberately no default: an unregistered address
    fails here instead of being validated by a generic differ. Lazy
    import keeps BX-LR-only gate runs free of the Unicorn harness.
    """
    if address == "001d9ee0":
        import semantic_leaf_copy_differ as differ_mod
        return differ_mod.copy_entry_coord_differ
    raise ValueError(f"no registered leaf-copy differ for {address}")


def _single_call_differ_for(address):
    """Registry of per-function live differs for
    `single_known_callee_stub_v1` (T12.2). There is deliberately no
    default: an unregistered address fails here instead of being
    validated by a generic differ. Lazy import keeps BX-LR-only gate
    runs free of the Unicorn harness.
    """
    if address == "00073ad4":
        import semantic_single_call_differ as differ_mod
        return differ_mod.compress_differ
    if address == "002c9121":
        import delete_array_differ as differ_mod
        return differ_mod.delete_array_differ
    raise ValueError(f"no registered single-call differ for {address}")


def _branched_differ_for(address):
    """Registry of per-function live differs for
    `single_known_callee_branched_v1`. There is deliberately no
    default: an unregistered address fails here instead of being
    validated by a generic differ. Lazy import keeps BX-LR-only gate
    runs free of the Unicorn harness.
    """
    if address == "002ca195":
        import begin_cleanup_differ as differ_mod
        return differ_mod.begin_cleanup_differ
    raise ValueError(f"no registered branched differ for {address}")


def gate(binary, inventory, certificates_path):
    binary, inventory = Path(binary), Path(inventory)
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    certificates = (json.loads(Path(certificates_path).read_text(encoding="utf-8"))
                    if Path(certificates_path).is_file() else {})
    rows = semantic_coverage.ledger(inventory, digest, certificates)
    by_addr = {r["address"]: r for r in rows}
    certified = []
    review_cache = {}

    def cached_github(path):
        if path not in review_cache:
            review_cache[path] = github_json(path)
        return review_cache[path]

    thumb = {a: r for a, r in certificates.items()
             if a in {"002c9115", "002c9a25"}
             or r.get("proof_class") == "thumb_allocator_wrapper_bounded_v1"}
    if thumb:
        import t06_570_gate
        t06_570_gate.check(thumb, cached_github)
        print("T06_570_REVIEWED_PARTIAL=2")
    for address in sorted(certificates):
        record = certificates[address]
        if record.get("status") != "certified":
            continue
        if record.get("proof_class") == LEAF_COPY_SCOPE:
            # Second proof class (T12.1): live structural re-check +
            # function-specific differential, then the leaf-copy remote
            # review (human approval -- APPROVED, or COMMENTED 'Aprovado' by
            # the PR author -- of the exact
            # leaf review request). BX-LR validation below is untouched.
            import semantic_leaf_copy_review as leaf_review
            differ = _leaf_copy_differ_for(address)
            verify_leaf_copy(record, by_addr[address], binary, digest,
                             differ=differ)
            leaf_review.verify_remote_review(
                record, address, provider=cached_github)
            certified.append(address)
            continue
        if record.get("proof_class") == SINGLE_CALL_SCOPE:
            # Third proof class (T12.2): live structural re-check +
            # function-specific differential, then the single-call remote
            # review (human approval -- APPROVED, or COMMENTED 'Aprovado' by
            # the PR author -- of the exact
            # single-call review request). BX-LR and leaf-copy
            # validation above/below are untouched.
            import semantic_single_call_review as single_review
            differ = _single_call_differ_for(address)
            verify_single_call(record, by_addr[address], binary, digest,
                               differ=differ)
            single_review.verify_remote_review(
                record, address, provider=cached_github)
            certified.append(address)
            continue
        if record.get("proof_class") == BRANCHED_SCOPE:
            # Fourth proof class (branched-class spec, 2026-12-25): live
            # structural re-derivation + function-specific differential,
            # then the branched remote review (human approval -- APPROVED, or
            # COMMENTED 'Aprovado' by the PR author -- of the exact
            # branched review request). BX-LR, leaf-copy and
            # single-call validation above/below are untouched.
            import semantic_single_known_callee_branched_review as branched_review
            differ = _branched_differ_for(address)
            verify_single_known_callee_branched(record, by_addr[address], binary, digest,
                                                differ=differ)
            branched_review.verify_remote_review(
                record, address, provider=cached_github)
            certified.append(address)
            continue
        verify_one(record, by_addr[address], binary, digest)
        # A string in reviewer metadata is never treated as proof of consent:
        # GitHub must show a human approval (APPROVED, or COMMENTED
        # 'Aprovado' by the PR author) for the affected PR and head.
        verify_remote_review(record, address, provider=cached_github)
        certified.append(address)
    print(f"SEMANTIC_APPROVED_CERTIFICATES_VERIFIED={len(certified)}")
    print(f"SEMANTIC_APPROVED_CERTIFICATE_BYTES={sum(by_addr[a]['size'] for a in certified)}")
    return certified


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, default=semantic_coverage.BINARY)
    p.add_argument("--inventory", type=Path, default=semantic_coverage.INVENTORY)
    p.add_argument("--certificates", type=Path,
                   default=semantic_coverage.RESULTS / "semantic-certificates.json")
    p.add_argument("--thumb-review", nargs=2, metavar=("PR", "LOGIN"),
                   help="Verify the #570 approval and print partial candidates without writing")
    a = p.parse_args()
    if a.thumb_review:
        import t06_570_gate
        number, login = a.thumb_review
        print(json.dumps(t06_570_gate.records(int(number), login, github_json), indent=2))
        return
    gate(a.binary, a.inventory, a.certificates)


if __name__ == "__main__":
    main()
