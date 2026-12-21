"""Regression for capture_host_evidence.sh using only synthetic commands."""

import os
import hashlib
import sys
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "capture_host_evidence.sh"
VERIFIER = SCRIPT.with_name("verify_host_evidence.py")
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

    def verify(self, directory=None, revision=REVISION, outcome=None):
        command = [sys.executable, "-B", str(VERIFIER), str(directory or self.output), revision]
        if outcome is not None:
            command.extend(["--outcome", outcome])
        return subprocess.run(command, capture_output=True, text=True, timeout=5)

    def rewrite_checksums(self):
        lines = []
        for name in ("metadata.txt", "test.log"):
            digest = hashlib.sha256((self.output / name).read_bytes()).hexdigest()
            lines.append(f"{digest}  {name}\n")
        (self.output / "SHA256SUMS").write_text("".join(lines))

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

    def test_incomplete_manifest_rejected_even_when_sha256sum_succeeds(self):
        self.assertEqual(self.capture("true").returncode, 0)
        sums = self.output / "SHA256SUMS"
        sums.write_bytes(sums.read_bytes().splitlines(keepends=True)[0])
        legacy = subprocess.run(["sha256sum", "--check", "--strict", "SHA256SUMS"],
                                cwd=self.output, capture_output=True, timeout=5)
        self.assertEqual(legacy.returncode, 0)
        self.assertNotEqual(self.verify().returncode, 0)

    def test_duplicate_extra_and_unsafe_paths_are_rejected(self):
        self.assertEqual(self.capture("true").returncode, 0)
        sums = self.output / "SHA256SUMS"
        valid = sums.read_bytes()
        first, second = valid.splitlines(keepends=True)
        for bad in (first + first, valid + first, second + first,
                    first + second.replace(b"test.log", b"../test.log"),
                    first + second.replace(b"test.log", b"/tmp/test.log")):
            with self.subTest(manifest=bad):
                sums.write_bytes(bad)
                self.assertNotEqual(self.verify().returncode, 0)

    def test_malformed_metadata_rejected_even_with_matching_checksum(self):
        self.assertEqual(self.capture("true").returncode, 0)
        path = self.output / "metadata.txt"
        valid = path.read_bytes()
        for bad in (valid + b"exit_code=1\n", valid.replace(b"schema=1", b"schema=2"),
                    valid.replace(b"exit_code=0", b"exit_code=256"),
                    valid.replace(b"exit_code=0", b"exit_code=-1"),
                    valid.replace(b"exit_code=0", b"exit_code=00")):
            with self.subTest(metadata=bad):
                path.write_bytes(bad)
                self.rewrite_checksums()
                self.assertNotEqual(self.verify().returncode, 0)

    def test_revision_and_outcome_must_match(self):
        self.assertEqual(self.capture("sh", "-c", "exit 17").returncode, 17)
        self.assertEqual(self.verify(outcome="failure").returncode, 0)
        self.assertNotEqual(self.verify(outcome="success").returncode, 0)
        self.assertNotEqual(self.verify(revision="f" * 40).returncode, 0)
        self.assertNotEqual(self.verify(revision="main").returncode, 0)

    def test_leaf_symlink_is_not_accepted_as_evidence(self):
        self.assertEqual(self.capture("true").returncode, 0)
        log = self.output / "test.log"
        external = self.root / "external.log"
        log.rename(external)
        log.symlink_to(external)
        self.assertNotEqual(self.verify().returncode, 0)
        self.assertEqual(external.read_bytes(), b"")

    def test_manifest_is_portable_after_directory_move(self):
        self.assertEqual(self.capture("true").returncode, 0)
        moved = self.root / "downloaded"
        self.output.rename(moved)
        self.assertEqual(self.verify(moved).returncode, 0)


if __name__ == "__main__":
    unittest.main()
