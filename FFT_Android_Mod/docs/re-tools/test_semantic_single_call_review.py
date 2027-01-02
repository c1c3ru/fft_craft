#!/usr/bin/env python3
"""Tests for semantic_single_call_review.py (T12.2 phase 1).

Positive: make_request builds a well-formed request from the live ELF
(structural + 7-case differential re-run inside), the fingerprint is
stable and matches the request, verify_request revalidates it.
Negative: tampering with the fingerprint, the differ code binding, or
the ELF digest is rejected; the BX-LR protocol's fingerprint refuses
a single-call record (documents why this module exists).
"""
import hashlib
import json
import unittest
from pathlib import Path

import semantic_single_call_differ as differ_mod
import semantic_single_call_review as review
import semantic_review_protocol as protocol

SO = Path(__file__).resolve().parents[2] / "src/lib/armeabi/libgl2jni.so"


class ReviewRequestTests(unittest.TestCase):
    def test_make_request_builds_well_formed_request(self):
        req = review.make_request(SO)
        self.assertEqual(req["schema"], 1)
        self.assertEqual(req["review_protocol"], protocol.PROTOCOL)
        self.assertEqual(req["elf_sha256"], differ_mod.ELF_SHA256)
        self.assertEqual(req["status"], "human_review_requested")
        self.assertIs(req["certified"], False)
        self.assertEqual(set(req["certificate_fingerprints"]), {"00073ad4"})
        self.assertEqual(req["differ_sha256"], review.differ_sha256())
        self.assertTrue(req["instructions_to_reviewer"].strip())

    def test_fingerprint_is_stable_and_matches_request(self):
        req = review.make_request(SO)
        digest = hashlib.sha256(SO.read_bytes()).hexdigest()
        record = review.draft_record(digest)
        fp = review.single_fingerprint("00073ad4", record)
        self.assertEqual(fp, req["certificate_fingerprints"]["00073ad4"])
        self.assertEqual(fp, review.single_fingerprint("00073ad4", record))

    def test_fingerprint_binds_the_callee(self):
        # The fingerprint must change if the declared callee changes:
        # a request reviewed for compress2 must not also cover a
        # hypothetical wrapper calling another address.
        digest = hashlib.sha256(SO.read_bytes()).hexdigest()
        record = review.draft_record(digest)
        fp = review.single_fingerprint("00073ad4", record)
        other = dict(record, callee="00073af0", callee_name="compressBound")
        self.assertNotEqual(fp, review.single_fingerprint("00073ad4", other))

    def test_verify_request_revalidates_generated_request(self):
        import tempfile
        req = review.make_request(SO)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "SEMANTIC_SINGLECALL_REVIEW_REQUEST.json"
            path.write_text(json.dumps(req), encoding="utf-8")
            self.assertEqual(review.verify_request(SO, path), 1)

    def test_tampered_fingerprint_is_rejected(self):
        import tempfile
        req = review.make_request(SO)
        req["certificate_fingerprints"]["00073ad4"] = "0" * 64
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "SEMANTIC_SINGLECALL_REVIEW_REQUEST.json"
            path.write_text(json.dumps(req), encoding="utf-8")
            with self.assertRaises(ValueError):
                review.verify_request(SO, path)

    def test_tampered_differ_binding_is_rejected(self):
        import tempfile
        req = review.make_request(SO)
        req["differ_sha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "SEMANTIC_SINGLECALL_REVIEW_REQUEST.json"
            path.write_text(json.dumps(req), encoding="utf-8")
            with self.assertRaises(ValueError):
                review.verify_request(SO, path)

    def test_draft_record_is_partial_with_no_reviewer(self):
        digest = hashlib.sha256(SO.read_bytes()).hexdigest()
        record = review.draft_record(digest)
        self.assertEqual(record["status"], "partial")
        self.assertIsNone(record["reviewer"])
        self.assertEqual(record["proof_class"], "single_known_callee_stub_v1")
        self.assertEqual(record["callee"], "00073a2c")
        self.assertEqual(record["callee_name"], "compress2")

    def test_bxlr_fingerprint_refuses_single_call_record(self):
        # Documents why a single-call-specific module exists: the BX-LR
        # protocol requires instruction_encoding/contract fields.
        digest = hashlib.sha256(SO.read_bytes()).hexdigest()
        record = review.draft_record(digest)
        with self.assertRaises(ValueError):
            protocol.fingerprint("00073ad4", record)

    def test_single_request_path_pattern(self):
        self.assertTrue(review.is_single_review_request_path(
            "FFT_Android_Mod/docs/re-results/SEMANTIC_SINGLECALL_REVIEW_REQUEST.json"))
        self.assertTrue(review.is_single_review_request_path(
            "FFT_Android_Mod/docs/re-results/SEMANTIC_SINGLECALL_REVIEW_REQUEST_R2.json"))
        self.assertFalse(review.is_single_review_request_path(
            "FFT_Android_Mod/docs/re-results/SEMANTIC_BXLR_REVIEW_REQUEST.json"))
        self.assertFalse(review.is_single_review_request_path(
            "FFT_Android_Mod/docs/re-results/SEMANTIC_LEAFCOPY_REVIEW_REQUEST.json"))


class DeleteArrayReviewTests(unittest.TestCase):
    """Second instance (ataque-92): operator delete[] (0x2c9121, 8 bytes,
    Thumb). Mirrors the compress tests, against the R2 request."""

    def test_make_request_builds_well_formed_r2_request(self):
        req = review.make_request(SO, "002c9121")
        self.assertEqual(req["schema"], 1)
        self.assertEqual(req["review_protocol"], protocol.PROTOCOL)
        self.assertEqual(req["elf_sha256"], differ_mod.ELF_SHA256)
        self.assertEqual(req["status"], "human_review_requested")
        self.assertIs(req["certified"], False)
        self.assertEqual(set(req["certificate_fingerprints"]), {"002c9121"})
        self.assertEqual(req["differ_sha256"],
                         review.differ_sha256("002c9121"))
        self.assertTrue(req["instructions_to_reviewer"].strip())

    def test_fingerprint_is_stable_and_matches_r2_request(self):
        req = review.make_request(SO, "002c9121")
        digest = hashlib.sha256(SO.read_bytes()).hexdigest()
        record = review.draft_record(digest, "002c9121")
        fp = review.single_fingerprint("002c9121", record)
        self.assertEqual(fp, req["certificate_fingerprints"]["002c9121"])
        self.assertEqual(fp, review.single_fingerprint("002c9121", record))

    def test_fingerprint_binds_the_callee_r2(self):
        digest = hashlib.sha256(SO.read_bytes()).hexdigest()
        record = review.draft_record(digest, "002c9121")
        fp = review.single_fingerprint("002c9121", record)
        other = dict(record, callee="002c9115",
                     callee_name="operator delete(void*)")
        self.assertNotEqual(fp, review.single_fingerprint("002c9121", other))

    def test_verify_request_revalidates_generated_r2_request(self):
        import tempfile
        req = review.make_request(SO, "002c9121")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "SEMANTIC_SINGLECALL_REVIEW_REQUEST_R2.json"
            path.write_text(json.dumps(req), encoding="utf-8")
            self.assertEqual(review.verify_request(SO, path, "002c9121"), 1)

    def test_tampered_differ_binding_is_rejected_r2(self):
        import tempfile
        req = review.make_request(SO, "002c9121")
        req["differ_sha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "SEMANTIC_SINGLECALL_REVIEW_REQUEST_R2.json"
            path.write_text(json.dumps(req), encoding="utf-8")
            with self.assertRaises(ValueError):
                review.verify_request(SO, path, "002c9121")

    def test_draft_record_r2_is_partial_with_no_reviewer(self):
        digest = hashlib.sha256(SO.read_bytes()).hexdigest()
        record = review.draft_record(digest, "002c9121")
        self.assertEqual(record["status"], "partial")
        self.assertIsNone(record["reviewer"])
        self.assertEqual(record["proof_class"], "single_known_callee_stub_v1")
        self.assertEqual(record["callee"], "002c9114")
        self.assertEqual(record["callee_name"], "operator delete(void*)")
        self.assertEqual(record["differ_module"],
                         "docs/re-tools/delete_array_differ.py")

    def test_unknown_address_is_rejected(self):
        digest = hashlib.sha256(SO.read_bytes()).hexdigest()
        with self.assertRaises(ValueError):
            review.draft_record(digest, "00000000")
        with self.assertRaises(ValueError):
            review.make_request(SO, "00000000")


def _approved_record_with_reviewer(login="independent-reviewer"):
    import base64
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


def _approved_delete_array_record_with_reviewer(login="independent-reviewer"):
    digest = hashlib.sha256(SO.read_bytes()).hexdigest()
    record = review.draft_record(digest, "002c9121")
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
    calls = {}

    def provider(path):
        calls[path] = True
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


class RemoteReviewTests(unittest.TestCase):
    def test_approved_remote_review_passes(self):
        record = _approved_record_with_reviewer()
        req = review.make_request(SO)
        self.assertTrue(review.verify_remote_review(
            record, "00073ad4", provider=_stub_provider(record, req)))

    def test_approved_remote_review_passes_r2(self):
        record = _approved_delete_array_record_with_reviewer()
        req = review.make_request(SO, "002c9121")
        self.assertTrue(review.verify_remote_review(
            record, "002c9121",
            provider=_stub_provider(record, req,
                                    request_path=review.REVIEW_PATH_R2)))

    def test_non_approved_review_is_rejected(self):
        record = _approved_record_with_reviewer()
        req = review.make_request(SO)
        with self.assertRaises(ValueError):
            review.verify_remote_review(
                record, "00073ad4",
                provider=_stub_provider(record, req, state="CHANGES_REQUESTED"))

    def test_owner_approval_counts(self):
        # Solo-repo rule (decided 2026-12-18): the owner (c1c3ru) counts as
        # a valid human reviewer, including on a request PR he authored.
        record = _approved_record_with_reviewer(login="c1c3ru")
        req = review.make_request(SO)
        self.assertTrue(review.verify_remote_review(
            record, "00073ad4",
            provider=_stub_provider(record, req, reviewer="c1c3ru",
                                    author="c1c3ru")))

    def test_owner_commented_aprovado_counts(self):
        # Solo-maintainer exception (decided 2027-01-01): the owner's
        # COMMENTED review on the exact head counts when its body is
        # exactly "Aprovado" or "Aproved" -- the #847 shape ("Aproved").
        record = _approved_record_with_reviewer(login="c1c3ru")
        req = review.make_request(SO)
        for body in ("Aprovado", "Aproved"):
            with self.subTest(body=body):
                self.assertTrue(review.verify_remote_review(
                    record, "00073ad4",
                    provider=_stub_provider(record, req, state="COMMENTED",
                                            reviewer="c1c3ru", author="c1c3ru",
                                            body=body)))
        # delete[] R2 request: the #886 shape.
        record2 = _approved_delete_array_record_with_reviewer(login="c1c3ru")
        req2 = review.make_request(SO, "002c9121")
        self.assertTrue(review.verify_remote_review(
            record2, "002c9121",
            provider=_stub_provider(record2, req2, state="COMMENTED",
                                    reviewer="c1c3ru", author="c1c3ru",
                                    body="Aprovado",
                                    request_path=review.REVIEW_PATH_R2)))

    def test_commented_non_approval_bodies_are_rejected(self):
        record = _approved_record_with_reviewer(login="c1c3ru")
        req = review.make_request(SO)
        for body in ("Aprovado com ressalvas", "ok", ""):
            with self.subTest(body=body):
                with self.assertRaises(ValueError):
                    review.verify_remote_review(
                        record, "00073ad4",
                        provider=_stub_provider(record, req, state="COMMENTED",
                                                reviewer="c1c3ru",
                                                author="c1c3ru", body=body))

    def test_commented_aprovado_by_non_author_is_rejected(self):
        record = _approved_record_with_reviewer()
        req = review.make_request(SO)
        with self.assertRaises(ValueError):
            review.verify_remote_review(
                record, "00073ad4",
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
                record, "00073ad4",
                provider=_stub_provider(record, req, state="COMMENTED",
                                        reviewer="c1c3ru", author="c1c3ru",
                                        body=123))
        with self.assertRaises(ValueError):
            review.verify_remote_review(
                record, "00073ad4",
                provider=_stub_provider(record, req, state="COMMENTED",
                                        reviewer="c1c3ru", author=None,
                                        body="Aprovado"))

    def test_request_content_mismatch_is_rejected(self):
        record = _approved_record_with_reviewer()
        req = review.make_request(SO)
        req["certificate_fingerprints"]["00073ad4"] = "0" * 64
        with self.assertRaises(ValueError):
            review.verify_remote_review(
                record, "00073ad4", provider=_stub_provider(record, req))


if __name__ == "__main__":
    unittest.main()
