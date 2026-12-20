"""Regression for capture_host_evidence.sh using only synthetic commands."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "capture_host_evidence.sh"
REVISION = "0123456789abcdef0123456789abcdef01234567"


class CaptureHostEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / "report with spaces"

    def capture(self, *command, revision=REVISION, output=None):
        return subprocess.run(
            ["bash", str(SCRIPT), str(output or self.output), revision, "--", *command],
            capture_output=True, text=True, timeout=5,
        )

    def verify(self, directory=None):
        return subprocess.run(
            ["sha256sum", "--check", "--strict", "SHA256SUMS"],
            cwd=directory or self.output, capture_output=True, text=True, timeout=5,
        )

    def test_success_captures_both_streams_and_provenance(self):
        result = self.capture("sh", "-c", "echo stdout; echo stderr >&2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.output / "test.log").read_text(), "stdout\nstderr\n")
        self.assertEqual(
            (self.output / "metadata.txt").read_text(),
            f"schema=1\ncommit={REVISION}\nexit_code=0\n",
        )
        self.assertEqual(self.verify().returncode, 0)
        self.assertEqual(os.stat(self.output).st_mode & 0o777, 0o700)

    def test_failure_preserves_exit_status_and_log(self):
        result = self.capture("sh", "-c", "echo synthetic-failure >&2; exit 17")
        self.assertEqual(result.returncode, 17)
        self.assertIn("synthetic-failure", (self.output / "test.log").read_text())
        self.assertIn("exit_code=17\n", (self.output / "metadata.txt").read_text())
        self.assertEqual(self.verify().returncode, 0)

    def test_missing_command_fails_with_evidence(self):
        result = self.capture(str(self.root / "missing-command"))
        self.assertEqual(result.returncode, 127)
        self.assertIn("exit_code=127\n", (self.output / "metadata.txt").read_text())
        self.assertEqual(self.verify().returncode, 0)

    def test_repeated_output_refused_without_running_command(self):
        self.assertEqual(self.capture("true").returncode, 0)
        before = {p.name: p.read_bytes() for p in self.output.iterdir()}
        marker = self.root / "must-not-exist"
        result = self.capture("touch", str(marker))
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(marker.exists())
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.output.iterdir()})

    def test_invalid_commit_refused_without_running_command(self):
        marker = self.root / "must-not-exist"
        result = self.capture("touch", str(marker), revision="main")
        self.assertEqual(result.returncode, 2)
        self.assertFalse(self.output.exists())
        self.assertFalse(marker.exists())

    def test_checksums_detect_altered_log_and_metadata(self):
        self.assertEqual(self.capture("true").returncode, 0)
        for name in ("test.log", "metadata.txt"):
            with self.subTest(name=name):
                path = self.output / name
                original = path.read_bytes()
                path.write_bytes(original + b"altered")
                self.assertNotEqual(self.verify().returncode, 0)
                path.write_bytes(original)
                self.assertEqual(self.verify().returncode, 0)

    def test_manifest_is_portable_after_directory_move(self):
        self.assertEqual(self.capture("true").returncode, 0)
        moved = self.root / "downloaded"
        self.output.rename(moved)
        self.assertEqual(self.verify(moved).returncode, 0)


if __name__ == "__main__":
    unittest.main()
