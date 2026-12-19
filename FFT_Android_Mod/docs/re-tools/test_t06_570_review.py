"""Negative controls and replay of the bounded allocator review request."""
import copy
import unittest

import t06_570_review as review


class Review570(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.package = review.build()

    def test_recorded_request(self):
        review.verify(review.read(review.REQUEST), self.package)
        self.assertEqual(set(self.package["targets"]), {"002c9115", "002c9a25"})
        self.assertEqual(self.package["new_semantic_certificates"], 0)

    def test_request_cannot_expand_scope_or_claim_approval(self):
        for key, value in (("status", "certified"), ("new_semantic_certificates", 2),
                           ("proof_class", "original_a32_bxlr_normal_return_v1"),
                           ("exclusions", []), ("artifacts", {}), ("host_trace_sha256", "0"*64)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                review.verify({**self.package, key: value}, self.package)

    def test_missing_or_misclassified_target(self):
        for change in ("missing", "tail"):
            bad = copy.deepcopy(self.package)
            if change == "missing":
                del bad["targets"]["002c9115"]
            else:
                bad["targets"]["002c9a25"]["normal_bytes"] = 20
            with self.subTest(change=change), self.assertRaises(ValueError):
                review.verify(bad, self.package)

    def test_wrong_runtime_binding(self):
        report = review.read(review.RESULTS / "T06_570_ANDROID.json")
        for key, value in (("abi", "arm64-v8a"), ("source_sha256", "0"*64),
                           ("original_elf_sha256", "0"*64), ("review", "approved")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                review.check_android({**report, key: value})
