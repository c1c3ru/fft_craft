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


#738: the configured index ranges for menu_record()'s -15 offset at these two
# RAW_GetBuf sites (native/jni/dat_menu.h, caller 0x2afeec/0x2aff7c). Index 159
# was the one index in 152-161 found (RE_BLUE_SCREEN_INVESTIGATION.md 9.6/9.7)
# NOT to be a "raw 128 KiB" record even after the -15 shift resolved most of
# the family (860/865/912/...); that session's own conclusion (9.7) flagged
# "pode haver outros índices com o mesmo sintoma ainda não vistos" as open.
# This sweeps every index menu_record() currently maps for these two sites,
# through the real compiled adapter (same fft_dat_decode_raw as on device,
# FFT_RAW_BOUNDED path) against the real OBB's g2d.dat, to check whether any
# of them still fails the way 159 did before its fix.
FULL_RANGES = ((152, 161), (828, 1129), (1145, 1283))
FULL_RANGE_CALLERS = (0x2AFEEC, 0x2AFF7C)
# #738: 154/155 are deliberately excluded from menu_record()'s -15 translation
# for these two callers (native/jni/dat_menu.h) -- they belong to the
# "indexed page" family (declared==4608 B), not the "raw 128 KiB" family
# every other index in FULL_RANGES decodes to. Left at identity, the real
# decoder cleanly reports FFT_DECODE_SHORT_OUTPUT (-1) for them here, the
# same visible-failure symptom class index 159 had before its own fix --
# not a silent success with a truncated 4608 B result, which translating
# them would produce. This set lets the sweep tell "known, already-excluded,
# cleanly-failing index" apart from an actual regression.
KNOWN_NON_RAW_INDICES = frozenset({154, 155})


def audit_full_range(obb):
    with obb.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != g2d.fat.SHA:
            raise ValueError("OBB SHA-256 mismatch")
    dat = g2d.read_g2d(obb)
    table, count = struct.unpack_from("<II", dat, 8)
    RawAdapter.setUpClass()
    case = RawAdapter()
    failures = []
    known_excluded = []
    checked = 0
    try:
        case.setUp()
        case.path.write_bytes(dat)
        for lo, hi in FULL_RANGES:
            for index in range(lo, hi + 1):
                record_no = index - 15
                if not (0 <= record_no < count):
                    failures.append({"index": index, "record": record_no,
                                      "reason": "record_out_of_catalog_range"})
                    continue
                offset, size, _, _ = struct.unpack_from("<4I", dat, table + record_no * 16)
                _, flags, declared, _ = struct.unpack_from("<4I", dat, offset)
                for caller in FULL_RANGE_CALLERS:
                    checked += 1
                    result = case.call(index=index, caller=caller)
                    entry = {"index": index, "record": record_no,
                             "caller": f"{caller:x}", "result": result,
                             "record_bytes": size, "header_flags": flags,
                             "header_declared": declared}
                    if index in KNOWN_NON_RAW_INDICES:
                        if result != -1:
                            # Regression: a known-bad index stopped failing
                            # cleanly (e.g. now silently "succeeds" again).
                            failures.append(entry)
                        else:
                            known_excluded.append(entry)
                    elif result != CAPACITY:
                        failures.append(entry)
        return {
            "ranges": [list(r) for r in FULL_RANGES],
            "callers": [f"{c:x}" for c in FULL_RANGE_CALLERS],
            "known_non_raw_indices": sorted(KNOWN_NON_RAW_INDICES),
            "total_checked_calls": checked,
            "known_excluded_clean_failures": known_excluded,
            "failures": failures,
            "all_indices_resolve_to_capacity_or_known_excluded": not failures,
        }
    finally:
        case.doCleanups()
        RawAdapter.doClassCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--obb", type=Path, required=True)
    parser.add_argument("--full-range", action="store_true",
                         help="#738: sweep every index menu_record() maps for "
                              "the two RAW_GetBuf sites, not just the sampled list")
    args = parser.parse_args()
    if args.full_range:
        print(json.dumps(audit_full_range(args.obb), indent=2, sort_keys=True))
    else:
        print(json.dumps(audit(args.obb), indent=2, sort_keys=True))
