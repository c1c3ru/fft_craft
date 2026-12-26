#!/usr/bin/env python3
"""Verify complete host test evidence; integrity is not test success."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from save_snapshot import open_regular


class EvidenceError(ValueError):
    """Incomplete, invalid or inconsistent evidence."""


def small_file(path, limit=4096):
    with open_regular(path) as reader:
        data = reader.read(limit + 1)
    if len(data) > limit:
        raise EvidenceError(f"{path.name} exceeds metadata size limit")
    return data


def log_digest(path):
    digest = hashlib.sha256()
    with open_regular(path) as reader:
        while chunk := reader.read(64 * 1024):
            digest.update(chunk)
    return digest.hexdigest().encode("ascii")


def verify(directory, revision, outcome=None):
    """Require the exact two declared files and valid provenance metadata."""
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise EvidenceError("invalid expected commit")
    if outcome not in (None, "success", "failure"):
        raise EvidenceError("invalid expected outcome")
    directory = Path(directory)
    checksums = small_file(directory / "SHA256SUMS")
    expected = re.fullmatch(rb"([0-9a-f]{64})  metadata\.txt\n([0-9a-f]{64})  test\.log\n", checksums)
    if expected is None:
        raise EvidenceError("checksum manifest must contain exactly metadata.txt and test.log")
    metadata = small_file(directory / "metadata.txt")
    if hashlib.sha256(metadata).hexdigest().encode("ascii") != expected[1]:
        raise EvidenceError("metadata checksum mismatch")
    match = re.fullmatch(rb"schema=1\ncommit=([0-9a-f]{40})\nexit_code=(0|[1-9][0-9]{0,2})\n", metadata)
    if match is None or int(match[2]) > 255:
        raise EvidenceError("invalid evidence metadata")
    if match[1].decode("ascii") != revision:
        raise EvidenceError("commit does not match checkout")
    status = int(match[2])
    if outcome is not None and (status == 0) != (outcome == "success"):
        raise EvidenceError("exit code does not match capture outcome")
    if log_digest(directory / "test.log") != expected[2]:
        raise EvidenceError("log checksum mismatch")
    return {"schema": 1, "commit": revision, "exit_code": status}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("revision", help="expected checkout commit SHA")
    parser.add_argument("--outcome", choices=("success", "failure"))
    args = parser.parse_args(argv)
    try:
        verified = verify(args.directory, args.revision, args.outcome)
    except (OSError, ValueError) as error:
        print(f"host evidence: {error}", file=sys.stderr)
        return 1
    print(json.dumps(verified, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
