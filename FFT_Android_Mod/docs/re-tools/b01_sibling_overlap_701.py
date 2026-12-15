#!/usr/bin/env python3
"""Backlog #701: classify the `structural_v3` `needs_review` queue by cause.

A prior comment on #701 claimed the remaining `unexplained_code_slots`
checkpoints are each "the entry point of an overlapping sibling function,
already proven `auto_structural` by that sibling's own checkpoint" -- a
known libgcc idiom (several comparison/conversion routines compiled as one
shared body with multiple symbol aliases/entry points at different offsets).
That claim was never independently re-verified against the pinned ELF, and
the checkpoint files it described did not match that claim at the time this
tool was written (they still showed `needs_review`). This tool re-derives
the claim directly, address by address, instead of trusting the prose:

- For each checkpoint currently classified `needs_review` with reason
  `unexplained_code_slots`, every one of its unexplained slot addresses must
  fall inside the declared `[start, start+size)` range of some *other*
  `.dynsym` `STT_FUNC` symbol (the sibling), and that sibling must itself
  have an `auto_structural` checkpoint recorded in `docs/re-results/`.
- If any unexplained slot of a given checkpoint is NOT covered by such a
  sibling, that checkpoint is reported as `unverified_by_this_tool`, not
  silently assumed to be fine -- this tool proves the sibling-overlap class,
  it does not re-explain every possible cause of an unexplained slot.

This does not promote any checkpoint's status (the `structural_v3`
classifier itself does not recognize sibling-overlap as "accounted for" --
changing that is a corpus-wide classifier change, out of this round's
scope, same caution already given for the `instruction_conflict` class).
It gives #701 evidence-backed justification for the remaining
`unexplained_code_slots` entries, which is what its acceptance criterion
asks for ("destinos de salto justificados").
"""
import argparse
import json
from pathlib import Path

from elftools.elf.elffile import ELFFile

import b01_overlap_elf_evidence as baseline

SCHEMA = 1
ISSUE = 701
ELF_SHA256 = baseline.PINNED_ELF_SHA
ROOT = Path(__file__).resolve().parents[2]
ELF_PATH = ROOT / "src/lib/armeabi/libgl2jni.so"
RESULTS_DIR = ROOT / "docs/re-results"


class SiblingOverlapError(ValueError):
    pass


def _sha256(path):
    import hashlib
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def func_symbols(elf_path):
    """``[(start, size, name)]`` for every non-zero `.dynsym` STT_FUNC."""
    with elf_path.open("rb") as f:
        elf = ELFFile(f)
        dynsym = elf.get_section_by_name(".dynsym")
        if dynsym is None:
            raise SiblingOverlapError("no .dynsym section")
        out = []
        for sym in dynsym.iter_symbols():
            if sym["st_info"]["type"] != "STT_FUNC":
                continue
            value = sym["st_value"] & ~1
            if value == 0:
                continue
            out.append((value, int(sym["st_size"]), sym.name))
    return out


def load_checkpoints(results_dir):
    """``{start_addr: status_dict}`` for every real per-function checkpoint,
    v3 (``structural_v3.status``) or legacy (top-level ``status``) alike --
    a sibling symbol with no v3 checkpoint can still have an earlier legacy
    one that already certified it ``auto_structural``."""
    out = {}
    for path in results_dir.glob("*.json"):
        if not path.stem.lower().startswith("0") or len(path.stem) != 8:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        if not isinstance(data, dict) or "address" not in data:
            continue
        sv3 = data.get("structural_v3")
        if isinstance(sv3, dict) and "status" in sv3:
            record = sv3
        elif isinstance(data.get("status"), str):
            record = {"status": data["status"], "reason": data.get("reason")}
        else:
            continue
        try:
            out[int(path.stem, 16)] = record
        except ValueError:
            continue
    return out


def sibling_covering(symbols, addr, exclude_start):
    """A `(start, size, name)` sibling symbol whose range contains `addr`,
    other than the function at `exclude_start` itself, or None."""
    for start, size, name in symbols:
        if start == exclude_start:
            continue
        if start <= addr < start + size:
            return (start, size, name)
    return None


def classify(symbols, checkpoints):
    explained, unverified = [], []
    for start, sv3 in sorted(checkpoints.items()):
        if sv3.get("status") != "needs_review" or sv3.get("reason") != "unexplained_code_slots":
            continue
        slots = [int(s, 16) for s in sv3.get("unexplained_slots", [])]
        if not slots:
            continue
        record = {"address": "0x%x" % start, "unexplained_slots": len(slots)}
        all_covered, siblings_seen = True, set()
        for addr in slots:
            sib = sibling_covering(symbols, addr, start)
            if sib is None:
                all_covered = False
                continue
            sib_start, _, sib_name = sib
            sib_checkpoint = checkpoints.get(sib_start)
            if not sib_checkpoint or sib_checkpoint.get("status") != "auto_structural":
                all_covered = False
                continue
            siblings_seen.add((sib_start, sib_name))
        if all_covered and siblings_seen:
            record["siblings"] = [{"address": "0x%x" % s, "name": n}
                                   for s, n in sorted(siblings_seen)]
            explained.append(record)
        else:
            unverified.append(record)
    return explained, unverified


def build(elf_path=ELF_PATH, results_dir=RESULTS_DIR):
    digest = _sha256(elf_path)
    if digest != ELF_SHA256:
        raise SiblingOverlapError(f"ELF SHA-256 mismatch: {digest}")
    symbols = func_symbols(elf_path)
    checkpoints = load_checkpoints(results_dir)
    explained, unverified = classify(symbols, checkpoints)
    return {
        "schema": SCHEMA,
        "issue": ISSUE,
        "elf_sha256": ELF_SHA256,
        "sibling_overlap_explained": explained,
        "unverified_by_this_tool": unverified,
        "acceptance": {
            "all_unexplained_code_slots_classified": not unverified,
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = build()
    text = json.dumps(result, indent=2, sort_keys=True)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)


if __name__ == "__main__":
    main()
