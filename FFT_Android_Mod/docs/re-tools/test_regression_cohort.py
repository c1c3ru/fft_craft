"""Synthetic fixed-membership metadata tests; no game or original binaries."""
import copy
import unittest

from regression_cohort import select_cohort

DIGEST = "a" * 64


class RegressionCohortTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {"address": "00000004", "size": 4, "semantic_status": "unknown"},
            {"address": "00000008", "size": 8, "semantic_status": "certified"},
            {"address": "0000000d", "size": 12, "semantic_status": "partial"},
        ]
        self.fixture = {
            "schema": 1,
            "elf_sha256": DIGEST,
            "source_commit": "b" * 40,
            "inventory_blob_sha": "c" * 40,
            "certificate_blob_sha": "d" * 40,
            "members": [{"address": "00000004", "size": 4},
                        {"address": "00000008", "size": 8}],
        }

    def select(self, **kwargs):
        return select_cohort(kwargs.get("rows", self.rows), kwargs.get("digest", DIGEST),
                             kwargs.get("limit", 2), kwargs.get("cohort", self.fixture))

    def test_membership_independent_of_priority_and_current_status(self):
        result = self.select()
        self.assertEqual([x["address"] for x in result], ["00000004", "00000008"])
        self.rows[0]["semantic_status"] = "certified"
        self.rows.reverse()
        self.assertEqual([x["address"] for x in self.select()],
                         ["00000004", "00000008"])
        self.assertEqual(self.select()[0]["semantic_status"], "certified")

    def test_rejects_wrong_binary_invalid_source_and_count(self):
        with self.assertRaisesRegex(ValueError, "identity"):
            self.select(digest="0" * 64)
        with self.assertRaisesRegex(ValueError, "size differs"):
            self.select(limit=3)
        damaged = copy.deepcopy(self.fixture)
        damaged["source_commit"] = "main"
        with self.assertRaisesRegex(ValueError, "identity"):
            self.select(cohort=damaged)

    def test_rejects_thumb_and_unaligned_member(self):
        for address in ("0000000d", "0000000a", "0000000D"):
            with self.subTest(address=address):
                damaged = copy.deepcopy(self.fixture)
                damaged["members"][0]["address"] = address
                with self.assertRaisesRegex(ValueError, "Invalid A32"):
                    self.select(cohort=damaged)

    def test_rejects_missing_duplicate_and_changed_size(self):
        for member in ({"address": "00000010", "size": 4},
                       {"address": "00000008", "size": 8}):
            damaged = copy.deepcopy(self.fixture)
            damaged["members"][0] = member
            with self.assertRaisesRegex(ValueError, "Duplicate or missing"):
                self.select(cohort=damaged)
        damaged = copy.deepcopy(self.fixture)
        damaged["members"][0]["size"] = 8
        with self.assertRaisesRegex(ValueError, "size changed"):
            self.select(cohort=damaged)

    def test_no_duplicate_inventory(self):
        with self.assertRaisesRegex(ValueError, "Duplicate inventory"):
            self.select(rows=self.rows + [self.rows[0]])


if __name__ == "__main__":
    unittest.main()
