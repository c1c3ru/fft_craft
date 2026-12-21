#!/usr/bin/env python3
"""Host-only integrity snapshots for opaque, locally exported save files."""

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path

DEFAULT_LIMIT = 64 * 1024 * 1024
CHUNK_SIZE = 64 * 1024
MANIFEST_LIMIT = 4096
PAYLOAD = "payload.bin"
MANIFEST = "manifest.json"


class SnapshotError(ValueError):
    """Invalid, incomplete, changed or oversized snapshot."""


def check_limit(limit):
    if type(limit) is not int or limit <= 0:
        raise SnapshotError("max_bytes must be a positive integer")


def open_regular(path):
    # Reject leaf symlinks and do not block opening a FIFO. Use the descriptor's
    # metadata rather than a separate path stat to validate the opened object.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise SnapshotError("expected a regular file")
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def file_stamp(info):
    return info.st_size, info.st_mtime_ns, info.st_ctime_ns


def copy_hash(source, sink, limit, expected_size=None):
    """Stream at most limit bytes; reject incomplete or changed input."""
    check_limit(limit)
    digest = hashlib.sha256()
    total = 0
    with open_regular(source) as reader:
        before = os.fstat(reader.fileno())
        if before.st_size > limit:
            raise SnapshotError("input exceeds max_bytes")
        if expected_size is not None and before.st_size != expected_size:
            raise SnapshotError("payload size does not match manifest")
        while True:
            # Read one additional byte at the boundary to detect growth.
            chunk = reader.read(min(CHUNK_SIZE, limit - total + 1))
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise SnapshotError("input exceeds max_bytes")
            digest.update(chunk)
            if sink is not None:
                sink.write(chunk)
        after = os.fstat(reader.fileno())
        if total != before.st_size or file_stamp(before) != file_stamp(after):
            raise SnapshotError("input changed during read")
    return {"schema": 1, "size": total, "sha256": digest.hexdigest()}


def sync_file(writer):
    writer.flush()
    os.fsync(writer.fileno())


def sync_directory(path):
    """Persist directory entry updates before reporting success on Linux."""
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def exclusive_file(path):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    return os.fdopen(fd, "wb")


def create_snapshot(source, snapshot, max_bytes=DEFAULT_LIMIT):
    """Create a new private snapshot directory; never replace an existing one."""
    check_limit(max_bytes)
    # In particular, do not treat a file created by this operation as its own
    # source if the caller accidentally refers to the new snapshot directory.
    with open_regular(source):
        pass
    snapshot = Path(snapshot)
    snapshot.mkdir(mode=0o700)
    try:
        with exclusive_file(snapshot / PAYLOAD) as writer:
            manifest = copy_hash(source, writer, max_bytes)
            sync_file(writer)
        # Manifest is a completion marker; a half-written snapshot cannot verify.
        with exclusive_file(snapshot / MANIFEST) as writer:
            writer.write((json.dumps(manifest, sort_keys=True) + "\n").encode("ascii"))
            sync_file(writer)
        # File fsync alone does not guarantee persistence of directory entries.
        sync_directory(snapshot)
        sync_directory(snapshot.parent)
        return manifest
    except BaseException:
        # Only clean files in the directory this invocation created.
        for name in (MANIFEST, PAYLOAD):
            (snapshot / name).unlink(missing_ok=True)
        snapshot.rmdir()
        raise


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SnapshotError("duplicate manifest key")
        result[key] = value
    return result


def read_manifest(snapshot, max_bytes):
    check_limit(max_bytes)
    with open_regular(Path(snapshot) / MANIFEST) as reader:
        raw = reader.read(MANIFEST_LIMIT + 1)
    if len(raw) > MANIFEST_LIMIT:
        raise SnapshotError("manifest exceeds size limit")
    try:
        info = json.loads(raw, object_pairs_hook=unique_object)
    except (json.JSONDecodeError, UnicodeError, RecursionError) as error:
        raise SnapshotError("invalid manifest") from error
    if (type(info) is not dict or set(info) != {"schema", "size", "sha256"} or
            type(info["schema"]) is not int or info["schema"] != 1 or
            type(info["size"]) is not int or not 0 <= info["size"] <= max_bytes or
            not isinstance(info["sha256"], str) or
            not re.fullmatch(r"[0-9a-f]{64}", info["sha256"])):
        raise SnapshotError("unsupported or invalid manifest")
    return info


def verify_payload(snapshot, writer, max_bytes):
    info = read_manifest(snapshot, max_bytes)
    observed = copy_hash(Path(snapshot) / PAYLOAD, writer, max_bytes, info["size"])
    if observed != info:
        raise SnapshotError("payload SHA-256 does not match manifest")
    return observed


def verify_snapshot(snapshot, max_bytes=DEFAULT_LIMIT):
    return verify_payload(snapshot, None, max_bytes)


def restore_snapshot(snapshot, destination, max_bytes=DEFAULT_LIMIT):
    """Verify while copying, then publish to a new path without overwriting."""
    check_limit(max_bytes)
    destination = Path(destination)
    # Same-directory temporary file allows atomic, no-clobber link publication.
    fd, temp = tempfile.mkstemp(prefix=".restore-", dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as writer:
            info = verify_payload(snapshot, writer, max_bytes)
            sync_file(writer)
        # Unlike replace/rename, link fails even if an existing target is a
        # symlink or a file created concurrently. Never delete the final target.
        os.link(temp, destination, follow_symlinks=False)
    finally:
        os.unlink(temp)
    # If sync fails after publication, report failure but keep the verified copy.
    # Never remove a published destination or allow a retry to overwrite it.
    sync_directory(destination.parent)
    return info


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_LIMIT,
                        help="maximum payload size (default: 64 MiB)")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="copy an exported file to a new snapshot")
    create.add_argument("source", type=Path)
    create.add_argument("snapshot", type=Path)
    verify = commands.add_parser("verify", help="verify snapshot size and SHA-256")
    verify.add_argument("snapshot", type=Path)
    restore = commands.add_parser("restore", help="restore to a new, unused file path")
    restore.add_argument("snapshot", type=Path)
    restore.add_argument("destination", type=Path)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        if args.command == "create":
            result = create_snapshot(args.source, args.snapshot, args.max_bytes)
        elif args.command == "verify":
            result = verify_snapshot(args.snapshot, args.max_bytes)
        else:
            result = restore_snapshot(args.snapshot, args.destination, args.max_bytes)
    except (OSError, SnapshotError) as error:
        print(f"save snapshot: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
