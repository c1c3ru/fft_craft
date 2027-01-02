"""Regression: certification requires human approval plus fresh exact ELF execution."""
import base64
import hashlib
import json
import unittest

import semantic_bxlr_contract_pilot as pilot
import semantic_certificate_gate as gate
import semantic_review_protocol as protocol

WORD = bytes.fromhex("1eff2fe1")
DIGEST = "a" * 64
ADDRESS = "00002010"


def approved():
    return {
        "status": "certified",
        "proof_class": gate.SCOPE,
        "scope": "normal_a32_valid_abi_return",
        "binary_sha256": DIGEST,
        "size": 4,
        "instruction_encoding": WORD.hex(),
        "instruction_sha256": hashlib.sha256(WORD).hexdigest(),
        "contract": pilot.isa_contract(WORD),
        "preconditions": list(gate.PRECONDITIONS),
        "postconditions": list(gate.POSTCONDITIONS),
        "memory_effects": list(gate.MEMORY_EFFECTS),
        "control_flow": list(gate.CONTROL_FLOW),
        "test_evidence": list(gate.REQUIRED_EVIDENCE),
        "reviewer": {
            "type": "human", "name": "Independent Reviewer",
            "github_login": "independent-reviewer",
            "decision": "approved", "approval_pr":
                "https://github.com/c1c3ru/fft_craft/pull/325",
            "approved_at": "2026-10-26", "notes": "Signed human-scoped review",
            "review_protocol": protocol.PROTOCOL,
        },
    }


class CertificateGateTests(unittest.TestCase):
    def test_checked_certificate_with_exact_original_arm_word(self):
        checked = []
        def read(binary, address, size):
            self.assertEqual((address, size), (0x2010, 4))
            return WORD
        def execute(address, word):
            checked.append((address, word))
            return 32
        self.assertTrue(gate.verify_one(
            approved(), {"address": ADDRESS, "size": 4},
            None, DIGEST, reader=read, executor=execute))
        self.assertEqual(checked, [(0x2010, WORD)])

    def test_requires_explicit_human_review(self):
        for reviewer in (
            None, "CI", {"type": "bot", "name": "CI",
                         "github_login": "ci[bot]",
                         "decision": "approved", "approval_pr":
                             "https://github.com/c1c3ru/fft_craft/pull/325",
                         "approved_at": "2026-10-26", "notes": "not human"},
            dict(approved()["reviewer"], decision="pending"),
            dict(approved()["reviewer"], approval_pr="https://attacker.test/1"),
        ):
            cert = approved()
            cert["reviewer"] = reviewer
            with self.subTest(reviewer=reviewer):
                with self.assertRaises(ValueError):
                    gate.verify_one(cert, {"address": ADDRESS, "size": 4},
                                    None, DIGEST)

    def test_remote_approval_of_immutable_request(self):
        cert = approved()
        expected_prefix = "repos/c1c3ru/fft_craft/pulls/325"
        fingerprint = protocol.fingerprint(ADDRESS, cert)
        payload = {
            "schema": 1, "review_protocol": protocol.PROTOCOL,
            "elf_sha256": DIGEST,
            "status": "human_review_requested", "certified": False,
            "certificate_fingerprints": {ADDRESS: fingerprint}
        }
        def provider(path):
            self.assertTrue(path.startswith("repos/c1c3ru/fft_craft/"))
            if path == expected_prefix:
                return {"head": {"sha": "commit-abc"},
                        "user": {"login": "review-request-author"}}
            if path.endswith("/reviews?per_page=100"):
                return [{"user": {"login": "independent-reviewer",
                                  "type": "User"},
                         "state": "APPROVED", "commit_id": "commit-abc",
                         "submitted_at": "2026-10-26T15:00:00Z"}]
            if path.endswith("/files?per_page=100"):
                return [{"filename": protocol.REVIEW_PATH,
                         "patch": '@@ -0,0 +1,1 @@\n'
                                  f'+    "{ADDRESS}": "{fingerprint}",\n'}]
            if "/contents/" in path:
                return {"encoding": "base64", "content": base64.b64encode(
                    json.dumps(payload).encode()).decode()}
            raise AssertionError(path)
        self.assertTrue(gate.verify_remote_review(cert, ADDRESS, provider))
        with self.assertRaisesRegex(ValueError, "scoped fingerprint"):
            gate.verify_remote_review(cert, "00002014", provider)
        def wrong_commit(path):
            value = provider(path)
            if path == expected_prefix:
                return {"head": {"sha": "different-head"},
                        "user": {"login": "review-request-author"}}
            return value
        with self.assertRaisesRegex(ValueError, "human APPROVED"):
            gate.verify_remote_review(cert, ADDRESS, wrong_commit)
        def forgery(path):
            value = provider(path)
            if "/contents/" in path:
                copied = dict(payload)
                copied["certificate_fingerprints"] = {ADDRESS: "b" * 64}
                return {"encoding": "base64", "content": base64.b64encode(
                    json.dumps(copied).encode()).decode()}
            return value
        with self.assertRaisesRegex(ValueError, "differs from proposed"):
            gate.verify_remote_review(cert, ADDRESS, forgery)

    def test_owner_approval_counts_and_non_approval_rejects(self):
        # Solo-repo rule (decided 2026-12-18): the owner (c1c3ru) counts as
        # a valid human reviewer, including on a request PR he authored.
        # What still rejects: a last review that is not APPROVED.
        cert = approved()
        cert["reviewer"] = dict(cert["reviewer"], github_login="c1c3ru")
        expected_prefix = "repos/c1c3ru/fft_craft/pulls/325"
        fingerprint = protocol.fingerprint(ADDRESS, cert)
        payload = {
            "schema": 1, "review_protocol": protocol.PROTOCOL,
            "elf_sha256": DIGEST,
            "status": "human_review_requested", "certified": False,
            "certificate_fingerprints": {ADDRESS: fingerprint}
        }
        def provider(state="APPROVED"):
            def _provider(path):
                if path == expected_prefix:
                    return {"head": {"sha": "commit-abc"},
                            "user": {"login": "c1c3ru"}}
                if path.endswith("/reviews?per_page=100"):
                    return [{"user": {"login": "c1c3ru", "type": "User"},
                             "state": state, "commit_id": "commit-abc",
                             "submitted_at": "2026-10-26T15:00:00Z"}]
                if path.endswith("/files?per_page=100"):
                    return [{"filename": protocol.REVIEW_PATH,
                             "patch": '@@ -0,0 +1,1 @@\n'
                                      f'+    "{ADDRESS}": "{fingerprint}",\n'}]
                if "/contents/" in path:
                    return {"encoding": "base64", "content": base64.b64encode(
                        json.dumps(payload).encode()).decode()}
                raise AssertionError(path)
            return _provider
        self.assertTrue(gate.verify_remote_review(cert, ADDRESS, provider()))
        with self.assertRaisesRegex(ValueError, "human APPROVED"):
            gate.verify_remote_review(cert, ADDRESS,
                                      provider("CHANGES_REQUESTED"))

    def test_owner_commented_aprovado_counts_and_other_bodies_reject(self):
        # Solo-maintainer exception (decided 2027-01-01): the owner's
        # COMMENTED review on the exact head counts only when its body is
        # exactly "Aprovado" or "Aproved" -- modelled on the real #847
        # review (COMMENTED "Aproved", head cd14fc62, 2026-12-20).
        cert = approved()
        cert["reviewer"] = dict(cert["reviewer"], github_login="c1c3ru")
        expected_prefix = "repos/c1c3ru/fft_craft/pulls/325"
        fingerprint = protocol.fingerprint(ADDRESS, cert)
        payload = {
            "schema": 1, "review_protocol": protocol.PROTOCOL,
            "elf_sha256": DIGEST,
            "status": "human_review_requested", "certified": False,
            "certificate_fingerprints": {ADDRESS: fingerprint}
        }
        def provider(reviews, head="commit-abc", author="c1c3ru"):
            def _provider(path):
                if path == expected_prefix:
                    return {"head": {"sha": head},
                            "user": {"login": author}}
                if path.endswith("/reviews?per_page=100"):
                    return reviews
                if path.endswith("/files?per_page=100"):
                    return [{"filename": protocol.REVIEW_PATH,
                             "patch": '@@ -0,0 +1,1 @@\n'
                                      f'+    "{ADDRESS}": "{fingerprint}",\n'}]
                if "/contents/" in path:
                    return {"encoding": "base64", "content": base64.b64encode(
                        json.dumps(payload).encode()).decode()}
                raise AssertionError(path)
            return _provider
        def commented(body, commit="commit-abc", login="c1c3ru",
                      user_type="User", at="2026-10-26T15:00:00Z"):
            return {"user": {"login": login, "type": user_type},
                    "state": "COMMENTED", "body": body, "commit_id": commit,
                    "submitted_at": at}
        for body in ("Aproved", "Aprovado", "  APROVADO  ", "aprovado"):
            with self.subTest(body=body):
                self.assertTrue(gate.verify_remote_review(
                    cert, ADDRESS, provider([commented(body)])))
        for body in ("Aprovado com ressalvas", "ok", "", "Não aprovado",
                     "Aprovado!", "Aprovado\nObrigado"):
            with self.subTest(body=body):
                with self.assertRaisesRegex(ValueError, "human APPROVED"):
                    gate.verify_remote_review(
                        cert, ADDRESS, provider([commented(body)]))
        with self.assertRaisesRegex(ValueError, "human APPROVED"):
            gate.verify_remote_review(
                cert, ADDRESS,
                provider([commented("Aprovado", commit="other-head")]))
        with self.assertRaisesRegex(ValueError, "human APPROVED"):
            gate.verify_remote_review(
                cert, ADDRESS,
                provider([commented("Aprovado", user_type="Bot")]))
        # Malformed evidence must fail closed with ValueError, never crash
        # (R1 da revisão independente): non-string body, null author login.
        for body in (123, ["Aprovado"]):
            with self.subTest(body=body):
                with self.assertRaises(ValueError):
                    gate.verify_remote_review(
                        cert, ADDRESS, provider([commented(body)]))
        with self.assertRaises(ValueError):
            gate.verify_remote_review(
                cert, ADDRESS,
                provider([commented("Aprovado")], author=None))
        # A COMMENTED "Aprovado" by a reviewer who is NOT the PR author
        # never counts: only the author is blocked from APPROVED.
        other = approved()
        other["reviewer"] = dict(other["reviewer"],
                                 github_login="independent-reviewer")
        with self.assertRaisesRegex(ValueError, "human APPROVED"):
            gate.verify_remote_review(
                other, ADDRESS,
                provider([commented("Aprovado",
                                    login="independent-reviewer")]))
        # Last review wins: an earlier COMMENTED "Aprovado" does not
        # survive a later non-approval review by the same login.
        with self.assertRaisesRegex(ValueError, "human APPROVED"):
            gate.verify_remote_review(
                cert, ADDRESS, provider([
                    commented("Aprovado", at="2026-10-26T15:00:00Z"),
                    commented("aguardando", at="2026-10-26T16:00:00Z")]))
        self.assertTrue(gate.verify_remote_review(
            cert, ADDRESS, provider([
                commented("aguardando", at="2026-10-26T15:00:00Z"),
                commented("Aprovado", at="2026-10-26T16:00:00Z")])))

    def test_large_added_pr_review_without_patch_still_requires_exact_hash(self):
        cert = approved()
        fingerprint = protocol.fingerprint(ADDRESS, cert)
        content = {
            "schema": 1, "review_protocol": protocol.PROTOCOL,
            "elf_sha256": DIGEST, "status": "human_review_requested",
            "certified": False,
            "certificate_fingerprints": {ADDRESS: fingerprint},
        }
        prefix = "repos/c1c3ru/fft_craft/pulls/325"
        def provider(path):
            if path == prefix:
                return {"head": {"sha": "large-head"},
                        "user": {"login": "request-author"}}
            if path.endswith("/reviews?per_page=100"):
                return [{"user": {"login": "independent-reviewer", "type": "User"},
                         "state": "APPROVED", "commit_id": "large-head",
                         "submitted_at": "2026-10-26T15:00:00Z"}]
            if path.endswith("/files?per_page=100"):
                return [{"filename": protocol.REVIEW_BASE +
                         "SEMANTIC_BXLR_REVIEW_REQUEST_R4.json",
                         "status": "added"}]  # GitHub omitted large diff patch
            if "/contents/" in path:
                return {"encoding": "base64", "content": base64.b64encode(
                    json.dumps(content).encode()).decode()}
            raise AssertionError(path)
        self.assertTrue(gate.verify_remote_review(cert, ADDRESS, provider))
        def modified_file(path):
            data = provider(path)
            if path.endswith("/files?per_page=100"):
                return [dict(data[0], status="modified")]
            return data
        with self.assertRaisesRegex(ValueError, "exact scoped fingerprint"):
            gate.verify_remote_review(cert, ADDRESS, modified_file)
        def tampered_blob(path):
            data = provider(path)
            if "/contents/" in path:
                bad = dict(content)
                bad["certificate_fingerprints"] = {ADDRESS: "f" * 64}
                return {"encoding": "base64", "content": base64.b64encode(
                    json.dumps(bad).encode()).decode()}
            return data
        with self.assertRaisesRegex(ValueError, "differs from proposed"):
            gate.verify_remote_review(cert, ADDRESS, tampered_blob)

    def test_second_round_review_requires_new_file_and_exact_head(self):
        cert = approved()
        fingerprint = protocol.fingerprint(ADDRESS, cert)
        approved_request = {
            "schema": 1, "review_protocol": protocol.PROTOCOL,
            "elf_sha256": DIGEST, "status": "human_review_requested",
            "certified": False,
            "certificate_fingerprints": {ADDRESS: fingerprint},
        }
        prefix = "repos/c1c3ru/fft_craft/pulls/325"
        def provider(path):
            if path == prefix:
                return {"head": {"sha": "second-round-head"},
                        "user": {"login": "review-request-author"}}
            if path.endswith("/reviews?per_page=100"):
                return [{"user": {"login": "independent-reviewer", "type": "User"},
                         "state": "APPROVED", "commit_id": "second-round-head",
                         "submitted_at": "2026-10-26T15:00:00Z"}]
            if path.endswith("/files?per_page=100"):
                return [{"filename": protocol.REVIEW_RETRY_PATH,
                         "patch": f'@@ -0,0 +1,1 @@\n+    "{ADDRESS}": "{fingerprint}",\n'}]
            if path.startswith("repos/c1c3ru/fft_craft/contents/"):
                self.assertIn(protocol.REVIEW_RETRY_PATH, path)
                return {"encoding": "base64", "content": base64.b64encode(
                    json.dumps(approved_request).encode()).decode()}
            raise AssertionError(path)
        self.assertTrue(gate.verify_remote_review(cert, ADDRESS, provider))
        self.assertEqual(len(protocol.REVIEW_PATHS), 2)
        self.assertNotEqual(protocol.REVIEW_PATH, protocol.REVIEW_RETRY_PATH)
        def no_new_fingerprint(path):
            value = provider(path)
            if path.endswith("/files?per_page=100"):
                return [{"filename": protocol.REVIEW_RETRY_PATH,
                         "patch": '@@ -0,0 +1,1 @@\n+  "status": "approved"\n'}]
            return value
        with self.assertRaisesRegex(ValueError, "exact scoped fingerprint"):
            gate.verify_remote_review(cert, ADDRESS, no_new_fingerprint)

    def test_scoped_review_does_not_accept_legacy_patch_or_missing_protocol(self):
        cert = approved()
        cert["reviewer"]["review_protocol"] = "legacy_self_declaration"
        with self.assertRaisesRegex(ValueError, "protocol"):
            gate.verify_one(cert, {"address": ADDRESS, "size": 4},
                            None, DIGEST)

    def test_reject_wrong_binary_opcode_or_unverified_tests(self):
        for change in (
            {"binary_sha256": "b" * 64},
            {"instruction_sha256": "b" * 64},
            {"size": 8},
            {"scope": "whole_program_equivalence"},
            {"contract": "imaginary function"},
        ):
            cert = dict(approved(), **change)
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    gate.verify_one(cert, {"address": ADDRESS, "size": 4},
                                    None, DIGEST, reader=lambda *_: WORD,
                                    executor=lambda *_: 32)
        with self.assertRaisesRegex(ValueError, "ELF no longer"):
            gate.verify_one(approved(), {"address": ADDRESS, "size": 4},
                            None, DIGEST, reader=lambda *_: b"\x00" * 4,
                            executor=lambda *_: 32)
        with self.assertRaisesRegex(ValueError, "insufficient"):
            gate.verify_one(approved(), {"address": ADDRESS, "size": 4},
                            None, DIGEST, reader=lambda *_: WORD,
                            executor=lambda *_: 31)


if __name__ == "__main__":
    unittest.main()
