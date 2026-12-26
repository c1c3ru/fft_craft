"""Synthetic host-only regression tests; no actual game data is used."""

import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import save_snapshot as saves


class SaveSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "synthetic.save"
        self.data = bytes(range(256)) * 257
        self.source.write_bytes(self.data)
        self.snapshot = self.root / "snapshot"
        self.destination = self.root / "recovered.save"

    def make_snapshot(self):
        return saves.create_snapshot(self.source, self.snapshot)

    def assert_no_restore(self):
        self.assertFalse(self.destination.exists())
        self.assertFalse(list(self.root.glob(".restore-*")))
        self.assertEqual(self.source.read_bytes(), self.data)

    def test_roundtrip_preserves_original_and_multichunk_data(self):
        expected = {"schema": 1, "size": len(self.data),
                    "sha256": hashlib.sha256(self.data).hexdigest()}
        self.assertEqual(self.make_snapshot(), expected)
        self.assertEqual(saves.verify_snapshot(self.snapshot), expected)
        self.assertEqual(saves.restore_snapshot(self.snapshot, self.destination), expected)
        self.assertEqual(self.destination.read_bytes(), self.data)
        self.assertEqual(self.source.read_bytes(), self.data)
        self.assertFalse(list(self.root.glob(".restore-*")))

    def test_empty_opaque_file_can_be_preserved(self):
        self.source.write_bytes(b"")
        self.assertEqual(self.make_snapshot()["size"], 0)
        saves.restore_snapshot(self.snapshot, self.destination)
        self.assertEqual(self.destination.read_bytes(), b"")

    def test_create_does_not_replace_existing_directory(self):
        self.snapshot.mkdir()
        marker = self.snapshot / "existing"
        marker.write_bytes(b"preserve")
        with self.assertRaises(FileExistsError):
            self.make_snapshot()
        self.assertEqual(list(self.snapshot.iterdir()), [marker])
        self.assertEqual(marker.read_bytes(), b"preserve")

    def test_restore_does_not_replace_existing_file(self):
        self.make_snapshot()
        self.destination.write_bytes(b"existing save")
        with self.assertRaises(FileExistsError):
            saves.restore_snapshot(self.snapshot, self.destination)
        self.assertEqual(self.destination.read_bytes(), b"existing save")
        self.assertFalse(list(self.root.glob(".restore-*")))

    def test_restore_does_not_follow_destination_symlink(self):
        self.make_snapshot()
        target = self.root / "untouched"
        target.write_bytes(b"preserve")
        self.destination.symlink_to(target)
        with self.assertRaises(FileExistsError):
            saves.restore_snapshot(self.snapshot, self.destination)
        self.assertTrue(self.destination.is_symlink())
        self.assertEqual(target.read_bytes(), b"preserve")
        self.assertFalse(list(self.root.glob(".restore-*")))

    def test_same_size_corruption_fails_and_recovery_uses_verified_copy(self):
        self.make_snapshot()
        payload = self.snapshot / saves.PAYLOAD
        changed = bytearray(self.data)
        changed[len(changed) // 2] ^= 1
        payload.write_bytes(changed)
        with self.assertRaisesRegex(saves.SnapshotError, "SHA-256"):
            saves.verify_snapshot(self.snapshot)
        with self.assertRaisesRegex(saves.SnapshotError, "SHA-256"):
            saves.restore_snapshot(self.snapshot, self.destination)
        self.assert_no_restore()
        # Restore a known-good copy, then verify/recover into a new path.
        payload.write_bytes(self.source.read_bytes())
        saves.restore_snapshot(self.snapshot, self.destination)
        self.assertEqual(self.destination.read_bytes(), self.data)

    def test_short_and_appended_payload_are_rejected(self):
        self.make_snapshot()
        payload = self.snapshot / saves.PAYLOAD
        for bad in (self.data[:-1], self.data + b"x"):
            with self.subTest(length=len(bad)):
                payload.write_bytes(bad)
                with self.assertRaisesRegex(saves.SnapshotError, "size"):
                    saves.restore_snapshot(self.snapshot, self.destination)
                self.assert_no_restore()

    def test_missing_manifest_rejects_interrupted_snapshot(self):
        self.make_snapshot()
        (self.snapshot / saves.MANIFEST).unlink()
        with self.assertRaises(FileNotFoundError):
            saves.restore_snapshot(self.snapshot, self.destination)
        self.assert_no_restore()

    def test_malformed_and_untrusted_manifest_rejected(self):
        self.make_snapshot()
        manifest = self.snapshot / saves.MANIFEST
        valid = json.loads(manifest.read_text())
        variants = [b"{", b"[", b"null", b"x" * 4097,
                    b'{"schema":1,"schema":1,"size":0,"sha256":"0"}',
                    b"[" * 1500 + b"]" * 1500]
        for edits in ({"schema": True}, {"schema": 2}, {"size": -1},
                      {"size": True}, {"size": saves.DEFAULT_LIMIT + 1},
                      {"sha256": "not-a-hash"}, {"path": "../../another-file"}):
            variants.append(json.dumps({**valid, **edits}).encode())
        for raw in variants:
            with self.subTest(sample=raw[:80]):
                manifest.write_bytes(raw)
                with self.assertRaises(saves.SnapshotError):
                    saves.restore_snapshot(self.snapshot, self.destination)
                self.assert_no_restore()

    def test_size_limit_exact_and_one_byte_over(self):
        limit = len(self.data)
        with self.assertRaisesRegex(saves.SnapshotError, "max_bytes"):
            saves.create_snapshot(self.source, self.snapshot, limit - 1)
        self.assertFalse(self.snapshot.exists())
        saves.create_snapshot(self.source, self.snapshot, limit)
        with self.assertRaises(saves.SnapshotError):
            saves.restore_snapshot(self.snapshot, self.destination, limit - 1)
        self.assert_no_restore()
        saves.restore_snapshot(self.snapshot, self.destination, limit)
        self.assertEqual(self.destination.read_bytes(), self.data)

    def test_payload_symlink_and_fifo_are_rejected_without_blocking(self):
        self.make_snapshot()
        payload = self.snapshot / saves.PAYLOAD
        payload.unlink()
        payload.symlink_to(self.source)
        with self.assertRaises(OSError):
            saves.restore_snapshot(self.snapshot, self.destination)
        self.assert_no_restore()
        payload.unlink()
        os.mkfifo(payload)
        with self.assertRaises(saves.SnapshotError):
            saves.restore_snapshot(self.snapshot, self.destination)
        self.assert_no_restore()

    def test_failed_create_cleans_only_its_new_directory(self):
        with patch.object(saves, "sync_file", side_effect=OSError("injected write failure")):
            with self.assertRaisesRegex(OSError, "injected"):
                self.make_snapshot()
        self.assertFalse(self.snapshot.exists())
        self.assertEqual(self.source.read_bytes(), self.data)

    def test_failed_restore_never_publishes_partial_destination(self):
        self.make_snapshot()
        with patch.object(saves, "sync_file", side_effect=OSError("injected write failure")):
            with self.assertRaisesRegex(OSError, "injected"):
                saves.restore_snapshot(self.snapshot, self.destination)
        self.assert_no_restore()
        self.assertEqual(saves.verify_snapshot(self.snapshot)["size"], len(self.data))

    def test_create_syncs_contents_then_snapshot_directory_then_parent(self):
        observed = []
        real_fsync = os.fsync

        def track(fd):
            info = os.fstat(fd)
            observed.append((stat.S_ISDIR(info.st_mode), info.st_ino))
            real_fsync(fd)

        with patch.object(saves.os, "fsync", side_effect=track):
            self.make_snapshot()
        self.assertEqual(observed, [
            (False, (self.snapshot / saves.PAYLOAD).stat().st_ino),
            (False, (self.snapshot / saves.MANIFEST).stat().st_ino),
            (True, self.snapshot.stat().st_ino),
            (True, self.root.stat().st_ino),
        ])

    def test_create_directory_sync_failure_reports_error_and_preserves_source(self):
        real_fsync = os.fsync
        root_inode = self.root.stat().st_ino
        for fail_parent in (False, True):
            with self.subTest(fail_parent=fail_parent):
                self.snapshot = self.root / ("snapshot-parent" if fail_parent else "snapshot-child")
                def fail(fd):
                    info = os.fstat(fd)
                    if stat.S_ISDIR(info.st_mode) and (info.st_ino == root_inode) == fail_parent:
                        raise OSError("injected directory sync failure")
                    real_fsync(fd)

                with patch.object(saves.os, "fsync", side_effect=fail):
                    with self.assertRaisesRegex(OSError, "directory sync"):
                        self.make_snapshot()
                self.assertFalse(self.snapshot.exists())
                self.assertEqual(self.source.read_bytes(), self.data)
        # The operation can be attempted again on a known-good filesystem.
        self.make_snapshot()
        self.assertEqual(saves.verify_snapshot(self.snapshot)["size"], len(self.data))

    def test_restore_syncs_destination_and_parent_after_publication(self):
        self.make_snapshot()
        observed = []
        real_fsync = os.fsync

        def track(fd):
            info = os.fstat(fd)
            if stat.S_ISDIR(info.st_mode):
                self.assertEqual(self.destination.read_bytes(), self.data)
                self.assertFalse(list(self.root.glob(".restore-*")))
            observed.append((stat.S_ISDIR(info.st_mode), info.st_ino))
            real_fsync(fd)

        with patch.object(saves.os, "fsync", side_effect=track):
            saves.restore_snapshot(self.snapshot, self.destination)
        self.assertEqual(observed, [
            (False, self.destination.stat().st_ino),
            (True, self.root.stat().st_ino),
        ])

    def test_restore_parent_sync_failure_keeps_verified_copy_and_refuses_overwrite(self):
        self.make_snapshot()
        real_fsync = os.fsync

        def fail(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError("injected directory sync failure")
            real_fsync(fd)

        with patch.object(saves.os, "fsync", side_effect=fail):
            with self.assertRaisesRegex(OSError, "directory sync"):
                saves.restore_snapshot(self.snapshot, self.destination)
        # Link publication succeeded, but durability was not confirmed.
        self.assertEqual(self.destination.read_bytes(), self.data)
        self.assertFalse(list(self.root.glob(".restore-*")))
        with self.assertRaises(FileExistsError):
            saves.restore_snapshot(self.snapshot, self.destination)
        self.assertEqual(self.source.read_bytes(), self.data)
        self.assertEqual(saves.verify_snapshot(self.snapshot)["size"], len(self.data))

    def test_missing_source_cannot_be_created_as_its_own_snapshot(self):
        missing = self.snapshot / saves.PAYLOAD
        with self.assertRaises(FileNotFoundError):
            saves.create_snapshot(missing, self.snapshot)
        self.assertFalse(self.snapshot.exists())

    def test_cli_returns_nonzero_for_corrupt_snapshot(self):
        script = str(SCRIPTS / "save_snapshot.py")
        commands = (["create", str(self.source), str(self.snapshot)],
                    ["verify", str(self.snapshot)])
        for args in commands:
            result = subprocess.run([sys.executable, "-B", script, *args],
                                    capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(result.stdout)["size"], len(self.data))
        (self.snapshot / saves.PAYLOAD).write_bytes(self.data[:-1])
        result = subprocess.run([sys.executable, "-B", script, "restore", str(self.snapshot),
                                 str(self.destination)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("payload size", result.stderr)
        self.assert_no_restore()


if __name__ == "__main__":
    unittest.main()
