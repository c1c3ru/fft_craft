"""Compare every DAT record using native C and Python zlib (read-only)."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import zlib

from test_decode_record import Decoder, ROOT

sys.path.insert(0, str(ROOT / "docs/re-tools"))
import b01_obb_metadata as fat32

MAX_HOST_OUTPUT = 9 * 1024 * 1024


def require(valid, message):
    if not valid:
        raise ValueError(message)


def locate(stream, fat, start, target):
    parts = []
    for cluster in fat32.chain(fat, start, set()):
        stream.seek(fat32.DATA + (cluster - 2) * fat32.CLUSTER)
        data = stream.read(fat32.CLUSTER)
        require(len(data) == fat32.CLUSTER, "truncated directory")
        for i in range(0, len(data), 32):
            entry = data[i:i+32]
            if not entry[0]:
                raise ValueError(f"missing {target}")
            if entry[0] in (46, 229) or (entry[11] & 8 and entry[11] != 15):
                parts.clear()
            elif entry[11] == 15:
                parts.append(entry)
            else:
                name = fat32.long_name(parts, entry)
                parts.clear()
                if name == target:
                    lo, size = struct.unpack_from("<HI", entry, 26)
                    hi = struct.unpack_from("<H", entry, 20)[0]
                    return lo | hi << 16, size, bool(entry[11] & 16)
    raise ValueError(f"missing {target}")


def audit(path, case):
    report = {"compressed": 0, "raw": 0, "old_extent_incomplete": 0,
              "identical": 0, "selected": {}, "obb_sha256": fat32.SHA}
    with path.open("rb") as stream:
        require(path.stat().st_size == fat32.SIZE, "reference OBB not materialized")
        require(hashlib.file_digest(stream, "sha256").hexdigest() == fat32.SHA, "OBB SHA mismatch")
        files, _, _ = fat32.inventory(stream)
        stream.seek(fat32.RESERVED * 512)
        fat = stream.read(fat32.FAT_SECTORS * 512)
        base, _, is_dir = locate(stream, fat, 2, "base")
        require(is_dir, "base is not a directory")
        first, size, is_dir = locate(stream, fat, base, "g2d.dat")
        require(not is_dir and size == files["/base/g2d.dat"], "DAT metadata mismatch")
        clusters = list(fat32.chain(fat, first, set()))
        require(len(clusters) == (size + fat32.CLUSTER - 1) // fat32.CLUSTER, "DAT chain mismatch")

        def read_at(offset, count):
            require(0 <= offset <= size and 0 <= count <= size-offset, "DAT extent mismatch")
            result = bytearray()
            while count:
                i, inside = divmod(offset, fat32.CLUSTER)
                chunk = min(count, fat32.CLUSTER-inside)
                stream.seek(fat32.DATA + (clusters[i] - 2) * fat32.CLUSTER + inside)
                data = stream.read(chunk)
                require(len(data) == chunk, "truncated cluster")
                result += data
                count -= chunk
                offset += chunk
            return result

        table, count = struct.unpack_from("<II", read_at(0, 32), 8)
        require(count == 1269 and table >= 32, "unexpected record table")
        report["records"] = count
        entries = list(struct.iter_unpack("<4I", read_at(table, count*16)))
        ranges = sorted((offset, offset + n) for offset, n, _, _ in entries)
        aliases = len(ranges) - len(set(ranges))
        distinct = sorted(set(ranges))
        require(all(lo >= 32 and (hi <= table or lo >= table + count*16)
                    for lo, hi in distinct), "record overlaps DAT metadata")
        require(all(left[1] <= right[0] for left, right in zip(distinct, distinct[1:])),
                "distinct record ranges overlap")
        report["exact_aliases"] = aliases
        for i, (offset, n, _, _) in enumerate(entries):
            require(n >= 16, f"{i}: incomplete record header")
            record = bytes(read_at(offset, n))
            _, flags, declared, _ = struct.unpack_from("<4I", record)
            require(declared <= MAX_HOST_OUTPUT, f"{i}: host budget exceeded")
            if flags & 2:
                report["compressed"] += 1
                old = zlib.decompressobj()
                old_bytes = len(old.decompress(record[16:n-16], declared+1))
                report["old_extent_incomplete"] += not old.eof
                decoder = zlib.decompressobj()
                expected = decoder.decompress(record[16:], declared+1)
                require(decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail,
                        f"{i}: Python zlib did not finish exactly at record end")
            else:
                report["raw"] += 1
                expected = record[16:]
                old_bytes = len(expected)
            require(declared == len(expected), f"{i}: declared size mismatch")
            status, actual = case.call(record, declared)
            require(status == 0 and actual == expected, f"{i}: native mismatch (status {status})")
            if declared:
                status, _ = case.call(record, declared-1)
                require(status == 3, f"{i}: accepted undersized destination")
            report["identical"] += 1
            if i in (3, 4, 5, 145, 149):
                report["selected"][i] = {"record_bytes": n, "previous_output": old_bytes,
                                         "native_output": declared}
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--obb", type=Path, required=True)
    args = p.parse_args()
    Decoder.setUpClass()
    try:
        print(json.dumps(audit(args.obb, Decoder()), indent=2, sort_keys=True))
    finally:
        Decoder.doClassCleanups()
