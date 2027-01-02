"""Tests for semantic_single_known_callee_branched_review.py
(branched-class spec, 2026-12-25, phase 1).

Positive: make_request builds a well-formed R1 request from the live
ELF (structural re-check + derived-field re-derivation + 7-case
differential re-run inside), the fingerprint is stable and matches
the request, verify_request revalidates it.
Negative: tampering with the fingerprint, the differ code binding, or
the ELF digest is rejected; mutating a branch site changes the
fingerprint (a retargeted branch must not hide behind an intact body
digest).
"""
import hashlib
import json
import unittest
from pathlib import Path

import begin_cleanup_differ as differ_mod
import semantic_single_known_callee_branched_review as review
import semantic_review_protocol as protocol

SO = Path(__file__).resolve().parents[2] / "src/lib/armeabi/libgl2jni.so"


class BranchedReviewRequestTests(unittest.TestCase):
    def test_make_request_builds_well_formed_request(self):
        req = review.make_request(SO)
        self.assertEqual(req["schema"], 1)
        self.assertEqual(req["review_protocol"], protocol.PROTOCOL)
        self.assertEqual(req["elf_sha256"], differ_mod.ELF_SHA256)
        self.assertEqual(req["status"], "human_review_requested")
        self.assertIs(req["certified"], False)
        self.assertEqual(set(req["certificate_fingerprints"]), {"002ca195"})
        self.assertEqual(req["differ_sha256"], review.differ_sha256())
        self.assertTrue(req["instructions_to_reviewer"].strip())

    def test_fingerprint_is_stable_and_matches_request(self):
        req = review.make_request(SO)
        digest = hashlib.sha256(SO.read_bytes()).hexdigest()
        record = review.draft_record(digest)
        fp = review.branched_fingerprint("002ca195", record)
        self.assertEqual(fp, req["certificate_fingerprints"]["002ca195"])
        self.assertEqual(fp, review.branched_fingerprint("002ca195", record))

    def test_fingerprint_binds_the_callee(self):
        # The fingerprint must change if the declared callee changes:
        # a request reviewed for sub_2c8da0 must not also cover a
        # hypothetical wrapper calling another address.
        digest = hashlib.sha256(SO.read_bytes()).hexdigest()
        record = review.draft_record(digest)
        fp = review.branched_fingerprint("002ca195", record)
        other = dict(record, callee="002c8da4", callee_name="sub_2c8da4")
        self.assertNotEqual(fp, review.branched_fingerprint("002ca195", other))

    def test_fingerprint_binds_branch_sites(self):
        # A branch retargeted inside otherwise identical bytes must
        # change the reviewed fingerprint: the body digest alone
        # would not catch it (the bytes change too, but the fingerprint
        # must bind the CFG interpretation, not just the bytes).
        digest = hashlib.sha256(SO.read_bytes()).hexdigest()
        record = review.draft_record(digest)
        fp = review.branched_fingerprint("002ca195", record)
        sites = [dict(site) for site in record["branch_sites"]]
        sites[0] = dict(sites[0], target=0x2ca1a6)
        other = dict(record, branch_sites=sites)
        self.assertNotEqual(fp, review.branched_fingerprint("002ca195", other))

    def test_fingerprint_binds_paths_and_pool(self):
        digest = hashlib.sha256(SO.read_bytes()).hexdigest()
        record = review.draft_record(digest)
        fp = review.branched_fingerprint("002ca195", record)
        other = dict(record, pool_literals={"002ca1c8": 0x00000000,
                                            "002ca1cc": 0x474e5543})
        self.assertNotEqual(fp, review.branched_fingerprint("002ca195", other))
        other = dict(record, paths=record["paths"][:3], path_count=3)
        self.assertNotEqual(fp, review.branched_fingerprint("002ca195", other))

    def test_draft_record_has_branched_fields(self):
        # The 14 inherited fields plus the 5 branched ones, with the
        # spec §1 values for __cxa_begin_cleanup.
        digest = hashlib.sha256(SO.read_bytes()).hexdigest()
        record = review.draft_record(digest)
        for field in review.BRANCHED_FINGERPRINT_FIELDS:
            self.assertIn(field, record, field)
        self.assertEqual(record["proof_class"], "single_known_callee_branched_v1")
        self.assertEqual(record["scope"], "single_known_callee_branched_v1")
        self.assertEqual(record["callee"], "002c8da0")
        self.assertEqual(record["callee_name"], "sub_2c8da0")
        self.assertEqual(record["size"], 60)
        self.assertEqual(record["differ_module"],
                         "docs/re-tools/begin_cleanup_differ.py")
        self.assertEqual(len(record["branch_sites"]), 4)
        self.assertEqual(record["branch_sites"][0],
                         {"site": 0x2ca1a4, "target": 0x2ca1ac,
                          "condition": "beq"})
        self.assertEqual(len(record["paths"]), 4)
        self.assertEqual([len(path) for path in record["paths"]],
                         [11, 15, 19, 23])
        for path in record["paths"]:
            self.assertEqual(path[0], 0x2ca194)
            self.assertEqual(path[-1], 0x2ca1aa)
        self.assertEqual(record["pool_literals"],
                         {"002ca1c8": 0x432b2b00, "002ca1cc": 0x474e5543})
        self.assertEqual(record["return_site"], 0x2ca1aa)
        self.assertEqual(record["path_count"], 4)
        self.assertEqual(record["control_flow"],
                         ["acyclic CFG, exactly one bl to the declared "
                          "callee on every path, branches internal only, "
                          "single return, literal pool accounted"])

    def test_verify_request_revalidates_generated_request(self):
        import tempfile
        req = review.make_request(SO)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "SEMANTIC_BRANCHED_REVIEW_REQUEST.json"
            path.write_text(json.dumps(req), encoding="utf-8")
            self.assertEqual(review.verify_request(SO, path), 1)

    def test_tampered_fingerprint_is_rejected(self):
        import tempfile
        req = review.make_request(SO)
        req["certificate_fingerprints"]["002ca195"] = "0" * 64
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "SEMANTIC_BRANCHED_REVIEW_REQUEST.json"
            path.write_text(json.dumps(req), encoding="utf-8")
            with self.assertRaises(ValueError):
                review.verify_request(SO, path)

    def test_tampered_differ_binding_is_rejected(self):
        import tempfile
        req = review.make_request(SO)
        req["differ_sha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "SEMANTIC_BRANCHED_REVIEW_REQUEST.json"
            path.write_text(json.dumps(req), encoding="utf-8")
            with self.assertRaises(ValueError):
                review.verify_request(SO, path)

    def test_draft_record_is_partial_with_no_reviewer(self):
        digest = hashlib.sha256(SO.read_bytes()).hexdigest()
        record = review.draft_record(digest)
        self.assertEqual(record["status"], "partial")
        self.assertIsNone(record["reviewer"])
        self.assertEqual(record["proof_class"], "single_known_callee_branched_v1")
        self.assertEqual(record["callee"], "002c8da0")
        self.assertEqual(record["callee_name"], "sub_2c8da0")

    def test_branched_request_path_pattern(self):
        self.assertTrue(review.is_branched_review_request_path(
            "FFT_Android_Mod/docs/re-results/SEMANTIC_BRANCHED_REVIEW_REQUEST.json"))
        self.assertTrue(review.is_branched_review_request_path(
            "FFT_Android_Mod/docs/re-results/SEMANTIC_BRANCHED_REVIEW_REQUEST_R2.json"))
        self.assertFalse(review.is_branched_review_request_path(
            "FFT_Android_Mod/docs/re-results/SEMANTIC_SINGLECALL_REVIEW_REQUEST.json"))
        self.assertFalse(review.is_branched_review_request_path(
            "FFT_Android_Mod/docs/re-results/SEMANTIC_BXLR_REVIEW_REQUEST.json"))
        self.assertFalse(review.is_branched_review_request_path(
            "FFT_Android_Mod/docs/re-results/SEMANTIC_LEAFCOPY_REVIEW_REQUEST.json"))

    def test_unknown_address_is_rejected(self):
        digest = hashlib.sha256(SO.read_bytes()).hexdigest()
        with self.assertRaises(ValueError):
            review.draft_record(digest, "00000000")
        with self.assertRaises(ValueError):
            review.make_request(SO, "00000000")


def _approved_record_with_reviewer(login="independent-reviewer"):
    digest = hashlib.sha256(SO.read_bytes()).hexdigest()
    record = review.draft_record(digest)
    record["status"] = "certified"
    record["reviewer"] = {
        "type": "human", "name": "Independent Reviewer",
        "github_login": login, "decision": "approved",
        "approval_pr": "https://github.com/c1c3ru/fft_craft/pull/900",
        "approved_at": "2026-12-19", "notes": "Reviewed the request PR",
        "review_protocol": protocol.PROTOCOL,
    }
    return record


def _stub_provider(record, request, state="APPROVED", reviewer="independent-reviewer",
                   author="c1c3ru", head="abc123", request_path=None, body=None):
    import base64
    payload = json.dumps(request).encode("utf-8")
    content = base64.b64encode(payload).decode("ascii")

    def provider(path):
        if path == "repos/c1c3ru/fft_craft/pulls/900":
            return {"head": {"sha": head}, "user": {"login": author}}
        if path == "repos/c1c3ru/fft_craft/pulls/900/reviews?per_page=100":
            item = {"user": {"login": reviewer, "type": "User"},
                    "state": state, "submitted_at": "2026-12-19T10:00:00Z",
                    "commit_id": head}
            if body is not None:
                item["body"] = body
            return [item]
        if path == "repos/c1c3ru/fft_craft/pulls/900/files?per_page=100":
            return [{"filename": request_path or review.REVIEW_PATH, "status": "added",
                     "patch": None}]
        if path.startswith("repos/c1c3ru/fft_craft/contents/"):
            return {"encoding": "base64", "content": content}
        raise AssertionError(f"unexpected provider path: {path}")
    return provider


class BranchedRemoteReviewTests(unittest.TestCase):
    def test_approved_remote_review_passes(self):
        record = _approved_record_with_reviewer()
        req = review.make_request(SO)
        self.assertTrue(review.verify_remote_review(
            record, "002ca195", provider=_stub_provider(record, req)))

    def test_non_approved_review_is_rejected(self):
        record = _approved_record_with_reviewer()
        req = review.make_request(SO)
        with self.assertRaises(ValueError):
            review.verify_remote_review(
                record, "002ca195",
                provider=_stub_provider(record, req, state="CHANGES_REQUESTED"))

    def test_owner_approval_counts(self):
        # Solo-repo rule (decided 2026-12-18): the owner (c1c3ru) counts as
        # a valid human reviewer, including on a request PR he authored.
        record = _approved_record_with_reviewer(login="c1c3ru")
        req = review.make_request(SO)
        self.assertTrue(review.verify_remote_review(
            record, "002ca195",
            provider=_stub_provider(record, req, reviewer="c1c3ru",
                                    author="c1c3ru")))

    def test_owner_commented_aprovado_counts(self):
        # Solo-maintainer exception (decided 2027-01-01): the owner's
        # COMMENTED review on the exact head counts when its body is
        # exactly "Aprovado" or "Aproved" -- the #901 shape.
        record = _approved_record_with_reviewer(login="c1c3ru")
        req = review.make_request(SO)
        for body in ("Aprovado", "Aproved"):
            with self.subTest(body=body):
                self.assertTrue(review.verify_remote_review(
                    record, "002ca195",
                    provider=_stub_provider(record, req, state="COMMENTED",
                                            reviewer="c1c3ru", author="c1c3ru",
                                            body=body)))

    def test_commented_non_approval_bodies_are_rejected(self):
        record = _approved_record_with_reviewer(login="c1c3ru")
        req = review.make_request(SO)
        for body in ("Aprovado com ressalvas", "ok", ""):
            with self.subTest(body=body):
                with self.assertRaises(ValueError):
                    review.verify_remote_review(
                        record, "002ca195",
                        provider=_stub_provider(record, req, state="COMMENTED",
                                                reviewer="c1c3ru",
                                                author="c1c3ru", body=body))

    def test_commented_aprovado_by_non_author_is_rejected(self):
        record = _approved_record_with_reviewer()
        req = review.make_request(SO)
        with self.assertRaises(ValueError):
            review.verify_remote_review(
                record, "002ca195",
                provider=_stub_provider(record, req, state="COMMENTED",
                                        reviewer="independent-reviewer",
                                        author="c1c3ru", body="Aprovado"))

    def test_malformed_review_evidence_raises_value_error(self):
        # R1 da revisão independente: non-string body or null author login
        # must fail closed with ValueError, never AttributeError.
        record = _approved_record_with_reviewer(login="c1c3ru")
        req = review.make_request(SO)
        with self.assertRaises(ValueError):
            review.verify_remote_review(
                record, "002ca195",
                provider=_stub_provider(record, req, state="COMMENTED",
                                        reviewer="c1c3ru", author="c1c3ru",
                                        body=123))
        with self.assertRaises(ValueError):
            review.verify_remote_review(
                record, "002ca195",
                provider=_stub_provider(record, req, state="COMMENTED",
                                        reviewer="c1c3ru", author=None,
                                        body="Aprovado"))

    def test_request_content_mismatch_is_rejected(self):
        record = _approved_record_with_reviewer()
        req = review.make_request(SO)
        req["certificate_fingerprints"]["002ca195"] = "0" * 64
        with self.assertRaises(ValueError):
            review.verify_remote_review(
                record, "002ca195", provider=_stub_provider(record, req))


if __name__ == "__main__":
    unittest.main()
