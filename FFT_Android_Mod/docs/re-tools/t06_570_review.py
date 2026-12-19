"""Review-only verification for #570. Never writes a ledger or asserts approval."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

import t06_android_allocator as android
import t06_thumb_wrapper_differential as wrappers
import t06_570_callee_microexec as callees

DOCS = Path(__file__).resolve().parents[1]
RESULTS = DOCS / "re-results"
REQUEST = RESULTS / "T06_570_REVIEW_REQUEST.json"
TARGETS = {"002c9115": ("_ZdlPv", 12, 12, 3), "002c9a25": ("_Znaj", 20, 8, 4)}
FILES = (
    "re-baseline/T06_THUMB_WRAPPER_CFG_CONTRACTS.md",
    "re-tools/c-models/t06_android_allocator.cpp",
    "re-tools/c-models/t06_thumb_wrapper_model.cpp",
    "re-tools/t06_android_allocator.py",
    "re-tools/t06_570_callers.py",
    "re-tools/b01_thumb_allocator_callers_570.py",
    "re-tools/test_t06_allocator_boundaries.py",
    "re-tools/t06_thumb_wrapper_differential.py",
    "re-tools/t06_570_callee_microexec.py",
    "re-results/T06_570_ANDROID.json",
    "re-results/T06_570_CALLEE_MICROEXEC.json",
    "re-results/T06_570_CALLERS.json",
    "re-results/B01_THUMB_ALLOCATOR_CALLERS_570.json",
)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_android(report):
    require(report["issue"] == 570 and report["original_elf_sha256"] == android.SHA
            and report["abi"] == "armeabi-v7a" and report["android_api"] == 33
            and report["source_sha256"] == android.digest(android.SOURCE)
            and report["new_semantic_certificates"] == 0 and report["review"] == "pending",
            "Unexpected Android evidence or approval")
    android.verify(report["trace"])


def check_differential(result):
    require(result["new_array_exception_region"] == {
        "classification": "exception_landing_pad", "protected_bl": 0x2c9a26,
        "start": 0x2c9a2c, "end_exclusive": 0x2c9a38, "executed": False},
        "Wrong exceptional region or unproven execution")
    require(len(result["wrappers"]) == 2 and result["real_external_callees_untested"]
            and not result["memory_allocator_equivalence_proven"]
            and result["new_semantic_certificates"] == 0, "Invalid differential scope")
    for address, item in zip(TARGETS, result["wrappers"]):
        _, size, prefix, count = TARGETS[address]
        require(item["marked_thumb_entry"] == "0x" + address
                and item["declared_symbol_bytes"] == size
                and item["bounded_prefix_bytes"] == prefix
                and len(item["scenarios"]) == count and not item["external_callee_executed"],
                "Invalid wrapper contract " + address)


def build():
    """Reconstruct the original request independently of later review metadata."""
    require(android.digest(android.ELF) == android.SHA, "Wrong ELF")
    check_android(read(RESULTS / "T06_570_ANDROID.json"))
    require(callees.audit(android.ELF) == read(RESULTS / "T06_570_CALLEE_MICROEXEC.json"),
            "Microexecution mismatch")
    callers = read(RESULTS / "T06_570_CALLERS.json")
    crosscheck = read(RESULTS / "B01_THUMB_ALLOCATOR_CALLERS_570.json")
    by_target = callers["callers_by_target"]
    require(callers["original_elf_sha256"] == crosscheck["original_elf_sha256"] == android.SHA
            and crosscheck["acceptance"]["cfg_proven_genuine_call_count"] == 1
            and crosscheck["relocations_pointing_at_targets"] == []
            and by_target["_Znaj"]["genuine_callers"] == []
            and [(c["containing_function"], c["site"], c["cfg_reachable_from_entry"])
                 for c in by_target["_ZdlPv"]["genuine_callers"]] == [("_ZdaPv", "0x002c9122", True)],
            "Caller evidence mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "model"
        subprocess.run(["g++", "-std=c++17", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-pedantic", DOCS / "re-tools/c-models/t06_thumb_wrapper_model.cpp",
                        "-o", exe], check=True)
        differential = wrappers.audit(android.ELF, exe)
    check_differential(differential)
    entries = read(DOCS / "re-baseline/canonical_ledger.json")["entries"]
    semantic = read(RESULTS / "semantic-certificates.json")
    present = set(TARGETS).intersection(semantic)
    if present:
        require(present == set(TARGETS) and all(
            semantic[a].get("status") == "partial" and
            semantic[a].get("proof_class") == "thumb_allocator_wrapper_bounded_v1"
            for a in present), "Unexpected Thumb ledger state")
    candidates = {}
    for addr, (symbol, size, prefix, count) in TARGETS.items():
        row = entries[addr]
        path = RESULTS / (addr + ".json")
        checkpoint = read(path)
        require(checkpoint["status"] == "needs_review"
                and row["address"] == checkpoint["address"] == addr
                and row["size"] == checkpoint["size"] == size and row["mangled"] == symbol
                and row["binary_sha256"] == checkpoint["binary_sha256"] == android.SHA,
                "Unexpected ledger or checkpoint " + addr)
        expected = ("needs_review", checkpoint["coverage_pct"]) if present else ("auto_structural", 100.0)
        require((row["checkpoint_status"], row["checkpoint_coverage_pct"]) == expected,
                "T05 and T12 must reconcile together")
        candidates[addr] = dict(symbol=symbol, symbol_bytes=size, normal_bytes=prefix,
                                cases=count, checkpoint_sha256=android.digest(path),
                                historical="auto_structural", current=checkpoint["status"],
                                coverage_pct=checkpoint["coverage_pct"])
    return dict(issue=570, proof_class="thumb_allocator_wrapper_bounded_v1",
                evidence_commit="be857a896a87bf8480b1627478b6b13c5bc908c4",
                status="pending_human_review", new_semantic_certificates=0,
                original_elf_sha256=android.SHA, targets=candidates,
                artifacts={name: android.digest(DOCS / name) for name in FILES},
                host_trace_sha256=hashlib.sha256(json.dumps(differential, sort_keys=True).encode()).hexdigest(),
                scope="Host wrapper differential and recorded ARM32 allocator observations",
                exclusions=["typed bad_alloc catch", "dynamic landing pad", "in-game reachability"])


def encode(data):
    return json.dumps(data, sort_keys=True, indent=2) + "\n"


def verify(request, expected):
    require(encode(request) == encode(expected), "Review package mismatch")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--print-request", action="store_true")
    args = parser.parse_args()
    package = build()
    if args.print_request:
        print(encode(package), end="")
    else:
        verify(read(REQUEST), package)
        print("T06_570_REVIEW_VERIFIED=2 NEW_CERTIFICATES=0")
