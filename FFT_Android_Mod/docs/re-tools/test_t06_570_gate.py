"""Synthetic API controls only. No approval is created or persisted."""
import base64
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import semantic_certificate_gate as gate
import semantic_coverage as coverage
import t06_570_gate as thumb


class ThumbGate(unittest.TestCase):
    def setUp(self):
        self.sha = "c" * 40
        prefix = thumb.REPO + "/pulls/123"
        self.review = dict(id=1, user=dict(login="example", type="User"),
                           submitted_at="2026-12-18T18:00:00Z", state="APPROVED", commit_id=self.sha)
        self.reviews = [self.review]
        self.file = dict(filename=thumb.PATH, status="added")
        self.api = {
            prefix: dict(head=dict(sha=self.sha), user=dict(login="author"), changed_files=1,
                         base=dict(ref="main", repo=dict(full_name="c1c3ru/fft_craft"))),
            prefix + "/reviews?per_page=100": self.reviews,
            prefix + "/files?per_page=100": [self.file],
        }
        for path in (thumb.REQUEST, thumb.package.REQUEST):
            self.content = dict(encoding="base64", content=base64.b64encode(path.read_bytes()).decode())
            self.api[f"{thumb.REPO}/contents/FFT_Android_Mod/docs/re-results/{path.name}?ref={self.sha}"] = self.content

    def run_gate(self, entries):
        with tempfile.TemporaryDirectory() as folder, patch.object(
                gate, "github_json", side_effect=self.api.__getitem__):
            path = Path(folder) / "ledger.json"
            path.write_text(json.dumps(entries))
            with contextlib.redirect_stdout(io.StringIO()):
                return gate.gate(coverage.BINARY, coverage.INVENTORY, path)

    def test_integrated_partial_does_not_count(self):
        records = thumb.records(123, "example", self.api.__getitem__)
        self.assertEqual(self.run_gate(records), [])
        records["002c9115"]["reviewer"]["approved_at"] = "2026-12-17"
        with self.assertRaisesRegex(ValueError, "package mismatch"):
            self.run_gate(records)

    def test_missing_pair_or_changed_class(self):
        records = thumb.records(123, "example", self.api.__getitem__)
        with self.assertRaisesRegex(ValueError, "remain partial"):
            self.run_gate({"002c9115": records["002c9115"]})
        records["002c9115"]["proof_class"] = gate.SCOPE
        with self.assertRaisesRegex(ValueError, "remain partial"):
            self.run_gate(records)

    def test_cannot_certify(self):
        with self.assertRaisesRegex(ValueError, "remain partial"):
            thumb.check({a: dict(status="certified", proof_class=thumb.SCOPE)
                         for a in thumb.package.TARGETS}, self.api.__getitem__)

    def test_no_review_or_superseded(self):
        self.reviews.clear()
        with self.assertRaisesRegex(ValueError, "Missing"):
            thumb.approval(123, "example", self.api.__getitem__)
        self.reviews.extend([self.review, dict(self.review, id=2, state="CHANGES_REQUESTED")])
        with self.assertRaisesRegex(ValueError, "human approval"):
            thumb.approval(123, "example", self.api.__getitem__)

    def test_wrong_head_or_bot(self):
        for change in (dict(commit_id="f"*40), dict(user=dict(login="example", type="Bot"))):
            self.reviews[:] = [dict(self.review, **change)]
            with self.assertRaisesRegex(ValueError, "human approval"):
                thumb.approval(123, "example", self.api.__getitem__)

    def test_changed_package_or_reused_request(self):
        self.content["content"] = "e30="
        with self.assertRaisesRegex(ValueError, "content mismatch"):
            thumb.approval(123, "example", self.api.__getitem__)
        self.file["status"] = "modified"
        with self.assertRaisesRegex(ValueError, "must add"):
            thumb.approval(123, "example", self.api.__getitem__)

    def test_solo_maintainer_self_review_exception(self):
        self.reviews[:] = [dict(self.review, user=dict(login="author", type="User"),
                                state="COMMENTED", body="aprovado")]
        reviewer = thumb.approval(123, "author", self.api.__getitem__)
        self.assertTrue(reviewer["self_reviewed"])
        self.assertEqual(reviewer["github_login"], "author")

    def test_solo_maintainer_requires_exact_marker(self):
        for body in ("lgtm", "Aprovado!", "", None):
            self.reviews[:] = [dict(self.review, user=dict(login="author", type="User"),
                                    state="COMMENTED", body=body)]
            with self.assertRaisesRegex(ValueError, "Solo-maintainer"):
                thumb.approval(123, "author", self.api.__getitem__)

    def test_solo_maintainer_marker_is_case_and_space_insensitive(self):
        self.reviews[:] = [dict(self.review, user=dict(login="author", type="User"),
                                state="COMMENTED", body="  APROVADO  \n")]
        reviewer = thumb.approval(123, "author", self.api.__getitem__)
        self.assertTrue(reviewer["self_reviewed"])

    def test_independent_reviewer_cannot_use_comment_marker(self):
        self.reviews[:] = [dict(self.review, state="COMMENTED", body="aprovado")]
        with self.assertRaisesRegex(ValueError, "human approval"):
            thumb.approval(123, "example", self.api.__getitem__)

    def test_non_self_review_marks_reviewer_accordingly(self):
        reviewer = thumb.approval(123, "example", self.api.__getitem__)
        self.assertFalse(reviewer["self_reviewed"])

    def test_reconciliation_requires_both_ledgers(self):
        package = thumb.package
        original_read = package.read
        candidates = thumb.records(123, "example", self.api.__getitem__)
        reconcile = False

        def read(path):
            if path.name == "semantic-certificates.json":
                return candidates
            data = original_read(path)
            if path.name == "canonical_ledger.json":
                # Force a known baseline here instead of trusting the live
                # repo's current reconciliation state, which this same test
                # module's own reconciliation (run elsewhere) may have changed.
                for address in candidates:
                    row = data["entries"][address]
                    if reconcile:
                        row["checkpoint_status"] = "needs_review"
                        row["checkpoint_coverage_pct"] = original_read(
                            package.RESULTS / (address + ".json"))["coverage_pct"]
                    else:
                        row["checkpoint_status"] = "auto_structural"
                        row["checkpoint_coverage_pct"] = 100.0
            return data

        with patch.object(package, "read", side_effect=read):
            with self.assertRaisesRegex(ValueError, "reconcile together"):
                thumb.verify_package()
            reconcile = True
            self.assertEqual(self.run_gate(candidates), [])
