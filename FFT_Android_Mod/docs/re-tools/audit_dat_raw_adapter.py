"""Read-only OBB audit of the experimental C RAW adapter; numeric metadata only.

Uses the host harness, not Android/game execution. Temporary DAT bytes are
deleted on exit. No resource-version equivalence is inferred from a decode.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import zlib

import b01_g2d_capacity_720 as g2d
from test_dat_raw_adapter import CAPACITY, RawAdapter


def audit(obb):
    with obb.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != g2d.fat.SHA:
            raise ValueError("OBB SHA-256 mismatch")
    dat = g2d.read_g2d(obb)
    table, count = struct.unpack_from("<II", dat, 8)
    if len(dat) != 22024016 or count != 1269:
        raise ValueError("unexpected DAT layout")
    report = {"environment": "host; JNI/legacy/logging stubs",
              "obb_sha256": g2d.fat.SHA, "capacity": CAPACITY,
              "index_map": "1002 to 202000: -15 for sampled sheets", "records": []}
    RawAdapter.setUpClass()
    case = RawAdapter()
    try:
        case.setUp()
        case.path.write_bytes(dat)
        # First three: previous New Game capture; remainder: manual tutorial
        # capture on 2026-12-18 (990 occurs in both).
        for index in (860, 912, 990, 996, 998, 1000, 1008, 1066,
                      156, 159, 828, 865, 1129, 1145, 1269, 1283):
            offset, size, _, _ = struct.unpack_from("<4I", dat, table + (index - 15) * 16)
            record = dat[offset:offset + size]
            expected = zlib.decompress(record[16:])
            previous = zlib.decompressobj()
            previous_output = previous.decompress(record[16:-16])
            outputs = []
            for caller in (0x2AFEEC, 0x2AFF7C):
                result = case.call(index=index, caller=caller)
                actual = case.dst.raw[8:-8]
                if result != len(expected) or actual != expected:
                    raise AssertionError(f"native mismatch: {caller:x}/{index}")
                outputs.append(result)
            report["records"].append({"index": index, "record": index - 15, "record_bytes": size,
                                      "native_results": outputs,
                                      "sha256": hashlib.sha256(expected).hexdigest(),
                                      "legacy_extent_output": len(previous_output),
                                      "legacy_extent_eof": previous.eof})
        before = case.dst.raw
        result = case.call(index=149)
        if result != -1 or case.dst.raw != before:
            raise AssertionError("oversized record 149 accepted or wrote output")
        report["oversized_record_149"] = {"result": result, "destination_unchanged": True}
        return report
    finally:
        case.doCleanups()
        RawAdapter.doClassCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--obb", type=Path, required=True)
    print(json.dumps(audit(parser.parse_args().obb), indent=2, sort_keys=True))
