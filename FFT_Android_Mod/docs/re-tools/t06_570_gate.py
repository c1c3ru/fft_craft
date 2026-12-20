"""Verify a scoped #570 review. Never authorize a full-function certificate."""
import base64
import datetime
import hashlib
import re

import t06_570_review as package
from t06_570_review import require

SCOPE = "thumb_allocator_wrapper_bounded_v1"
REPO = "repos/c1c3ru/fft_craft"
REQUEST = package.RESULTS / "T06_570_REVIEW_REQUEST_R2.json"
PATH = "FFT_Android_Mod/docs/re-results/" + REQUEST.name


def verify_package():
    require(hashlib.sha256(package.REQUEST.read_bytes()).hexdigest() ==
            "8a024ce2cad80c35b99716219988be16e042b16921ebb5b7e222b595ad79070f",
            "Original #835 package changed")
    original = package.read(package.REQUEST)
    package.verify(original, package.build())
    package.verify(package.read(REQUEST), dict(
        issue=570, request=package.REQUEST.name,
        request_sha256=hashlib.sha256(package.REQUEST.read_bytes()).hexdigest(),
        proof_class=SCOPE, targets=list(package.TARGETS), maximum_status="partial",
        status="human_review_requested"))
    return original


def approval(number, login, provider):
    require(type(number) is int and number > 0 and isinstance(login, str)
            and re.fullmatch(r"[a-zA-Z0-9-]+", login)
            and login.lower() not in {"bot", "unknown", "pending", "automated", "ci"},
            "Invalid review identity")
    prefix = f"{REPO}/pulls/{number}"
    pr = provider(prefix)
    sha = pr["head"]["sha"]
    require(re.fullmatch("[0-9a-f]{40}", sha) and pr["base"]["ref"] == "main"
            and pr["base"]["repo"]["full_name"] == "c1c3ru/fft_craft",
            "Unexpected review PR")
    files = provider(prefix + "/files?per_page=100")
    require(isinstance(files, list) and len(files) == pr["changed_files"]
            and any(f["filename"] == PATH and f["status"] == "added" for f in files),
            "PR must add the R2 review request")
    reviews = provider(prefix + "/reviews?per_page=100")
    require(isinstance(reviews, list) and len(reviews) < 100, "Incomplete review history")
    submitted = [r for r in reviews if r.get("submitted_at")
                 and r["user"]["login"].lower() == login.lower()]
    require(submitted, "Missing GitHub review")
    review = max(submitted, key=lambda r: (r["submitted_at"], r["id"]))
    self_review = login.lower() == pr["user"]["login"].lower()
    if self_review:
        # GitHub blocks a PR's own author from submitting an APPROVED review on
        # it, so on a solo-maintainer repo the only state the author can submit
        # on their own PR is COMMENTED. Accept that only with an exact,
        # deliberate marker -- a documented exception, never independent
        # review (see SEMANTIC_CERTIFICATION_POLICY.md, item 4).
        require(review["user"]["type"] == "User" and review["commit_id"] == sha
                and (review["state"] == "APPROVED" or
                     (review["state"] == "COMMENTED"
                      and (review.get("body") or "").strip().lower() == "aprovado")),
                "Solo-maintainer exception requires APPROVED, or a COMMENTED"
                " review whose body is exactly 'aprovado', on current head")
    else:
        require(review["user"]["type"] == "User" and review["state"] == "APPROVED"
                and review["commit_id"] == sha, "Expected human approval on current head")
    for path, local in ((PATH, REQUEST), (PATH.replace(REQUEST.name, package.REQUEST.name),
                                        package.REQUEST)):
        remote = provider(f"{REPO}/contents/{path}?ref={sha}")
        require(remote["encoding"] == "base64"
                and base64.b64decode("".join(remote["content"].split()), validate=True)
                == local.read_bytes(), "Review content mismatch")
    day = datetime.datetime.fromisoformat(review["submitted_at"].replace("Z", "+00:00")).date()
    return dict(pr=number, github_login=review["user"]["login"], commit=sha,
                approved_at=day.isoformat(), review_id=review["id"], author=pr["user"]["login"],
                self_reviewed=self_review)


def records(number, login, provider):
    manifest = verify_package()
    reviewer = approval(number, login, provider)
    return {addr: dict(status="partial", proof_class=SCOPE, reviewer=reviewer,
                       binary_sha256=manifest["original_elf_sha256"], size=target["symbol_bytes"],
                       scope=manifest["scope"], exclusions=manifest["exclusions"],
                       test_evidence=[PATH, manifest["host_trace_sha256"]])
            for addr, target in manifest["targets"].items()}


def check(selected, provider):
    require(set(selected) == set(package.TARGETS)
            and all(r.get("status") == "partial" and r.get("proof_class") == SCOPE
                    for r in selected.values()),
            "Both Thumb wrappers must remain partial")
    reviewer = selected["002c9115"].get("reviewer") or {}
    expected = records(reviewer.get("pr"), reviewer.get("github_login"), provider)
    package.verify(selected, expected)
