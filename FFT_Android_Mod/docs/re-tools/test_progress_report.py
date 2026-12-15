"""progress_report.summarize() must not crash on a non-checkpoint JSON file
in docs/re-results/ (e.g. a list-rooted artifact from an unrelated tool)."""
import hashlib
import tempfile
import unittest
from pathlib import Path

import progress_report as pr


class SummarizeNonDictJsonTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.binary = self.root / "fake.so"
        self.binary.write_bytes(b"not a real elf, just bytes for a digest")
        self.digest = hashlib.sha256(self.binary.read_bytes()).hexdigest()
        self.inventory = self.root / "inventory.csv"
        self.results = self.root / "re-results"
        self.results.mkdir()

    def write_inventory(self, rows):
        header = "address,size,demangled,status\n"
        body = "".join(f"{a},{s},{d},{st}\n" for a, s, d, st in rows)
        self.inventory.write_text(header + body, encoding="utf-8")

    def write_checkpoint(self, name, address, size, status="auto_structural"):
        import json
        (self.results / name).write_text(json.dumps({
            "address": address, "size": size, "status": status,
            "binary_sha256": self.digest, "pipeline_version": 2,
        }), encoding="utf-8")

    def test_list_rooted_artifact_file_is_skipped_not_crashed_on(self):
        self.write_inventory([("00001000", "16", "foo()", "unknown")])
        self.write_checkpoint("00001000.json", "00001000", 16)
        import json
        (self.results / "B01_SOME_LIST_ARTIFACT.json").write_text(
            json.dumps([{"record": 1}, {"record": 2}]), encoding="utf-8")
        report = pr.summarize(self.inventory, self.results, self.binary)
        self.assertEqual(report["checkpoints"], 1)

    def test_normal_dict_checkpoint_is_still_counted(self):
        self.write_inventory([("00002000", "32", "bar()", "unknown")])
        self.write_checkpoint("00002000.json", "00002000", 32)
        report = pr.summarize(self.inventory, self.results, self.binary)
        self.assertEqual(report["checkpoints"], 1)
        self.assertEqual(report["accepted_count"], 1)

    def test_malformed_non_json_file_is_still_skipped(self):
        self.write_inventory([("00003000", "8", "baz()", "unknown")])
        (self.results / "broken.json").write_text("{not json", encoding="utf-8")
        report = pr.summarize(self.inventory, self.results, self.binary)
        self.assertEqual(report["checkpoints"], 0)


if __name__ == "__main__":
    unittest.main()
