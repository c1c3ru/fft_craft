#!/usr/bin/env python3
"""B01 / issue #733: correlate the real OBB's 23 entries to proven ELF/Smali
cross-references, not just basename presence.

``b01_obb_metadata.py`` already flags 5 of the 23 entries as `basename_candidates`
(their basename appears as an ASCII token somewhere in the ELF or in Smali), but
a name match alone does not prove a reader actually loads that string -- #733's
own scope explicitly warns against that leap ("não assumir uso só pela presença
do literal"). This tool adds the missing step: an independent xref for each of
the 5 candidates, found by re-deriving it from the pinned binaries rather than
trusting the name match:

- `fftpack.bin`: already proven by #464's StorageUtil -> JNI -> `CAPP_INFO::Init`
  chain (`docs/re-results/A04_JNI_RUNTIME_BOUND.md`); not re-derived here.
- `sound.dat`/`g2d.dat`/`music.dat`: a contiguous, 3-slot `R_ARM_RELATIVE`
  pointer table (confirmed by relocation, not by assumption) whose values are
  exactly these three strings' `.rodata` addresses, in that order. This is the
  single parameterized table `Boot_Init` (`0x2b3464`) walks to open
  `m_pFileDAT[i]` via `Project_Archive_GetFile(i)` -- already documented in
  `docs/REVERSE_ENGINEERING_NOTES.md` (search `0x34490c`); this tool
  re-confirms the table's existence and contents directly from relocations,
  independent of that narrative description.
- `movie/09.mp4`: not a path-construction source at all -- the basename match
  is `GL2JNIActivity$9$3.smali`'s `const-string ".*/09.mp4"` used in a
  `String.matches(...)` check against `MoviePlayer.GetMovieFileName()`'s
  *return value*, to special-case the skip-dialog UI for cutscene #9. Proven
  by the invoke chain, not by presence of the literal alone.

The other 18 entries have no ELF or Smali token match at all and stay
`unresolved`, per the project's existing never-promote-by-assumption rule.
Per #733's acceptance criterion, this tool never reads or publishes the OBB's
file content, and never prints the 18 unresolved paths -- only their
`path_sha256`, matching the convention `b01_obb_metadata.py` already set.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile
from elftools.elf.enums import ENUM_RELOC_TYPE_ARM
from elftools.elf.relocation import RelocationSection

sys.path.insert(0, str(Path(__file__).resolve().parent))
import b01_obb_metadata as obb  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"
ELF_SHA256 = "bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc"
R_ARM_RELATIVE = ENUM_RELOC_TYPE_ARM["R_ARM_RELATIVE"]

# (string VA, expected NUL-terminated bytes) -- read directly from .rodata,
# not assumed from the issue's prior narrative.
STRING_VAS = {
    "fftpack.bin": 0x2DDCC0,
    "sound.dat": 0x2DF328,
    "g2d.dat": 0x2DF338,
    "music.dat": 0x2DF340,
}
# The 3-slot table Boot_Init (0x2b3464) walks; order matches m_pFileDAT index.
TABLE_BASE = 0x34490C
TABLE_NAMES = ["sound.dat", "g2d.dat", "music.dat"]

MOVIE_SMALI = ROOT / "src/smali/com/square_enix/FFT_Android/GL2JNIActivity$9$3.smali"
MOVIE_PATTERN = re.compile(
    r'.*MoviePlayer;->GetMovieFileName\(\)Ljava/lang/String;\n(?:.*\n){0,6}?'
    r'\s*const-string\s+v\d+,\s*"\.\*/09\.mp4"\n(?:.*\n){0,6}?'
    r'.*Ljava/lang/String;->matches\(',
)


class ObbXrefError(ValueError):
    pass


def read_string_at(stream, elf, va, expect):
    """Read ``len(expect)`` bytes at virtual address ``va`` and require an exact match."""
    for section in elf.iter_sections():
        lo = int(section["sh_addr"])
        if section["sh_type"] == "SHT_NOBITS" or lo == 0:
            continue
        hi = lo + int(section["sh_size"])
        if lo <= va < hi:
            stream.seek(int(section["sh_offset"]) + (va - lo))
            raw = stream.read(len(expect))
            if raw != expect:
                raise ObbXrefError(f"0x{va:x}: expected {expect!r}, found {raw!r}")
            return
    raise ObbXrefError(f"0x{va:x} is outside every section")


def read_word(stream, elf, va):
    for seg in elf.iter_segments():
        if seg["p_type"] != "PT_LOAD":
            continue
        lo, off, size = int(seg["p_vaddr"]), int(seg["p_offset"]), int(seg["p_filesz"])
        if lo <= va and va + 4 <= lo + size:
            stream.seek(off + va - lo)
            raw = stream.read(4)
            if len(raw) != 4:
                raise ObbXrefError(f"truncated read at 0x{va:x}")
            return int.from_bytes(raw, "little")
    raise ObbXrefError(f"0x{va:x} is outside every PT_LOAD segment")


def relocated_slots(elf):
    """``{slot_addr: pointer_value}`` for every R_ARM_RELATIVE relocation."""
    out = {}
    for section in elf.iter_sections():
        if isinstance(section, RelocationSection):
            for item in section.iter_relocations():
                if item["r_info_type"] == R_ARM_RELATIVE:
                    out[int(item["r_offset"])] = None
    return out


def verify_elf_evidence(elf_path):
    """Confirm the 4 ELF-side literals and the 3-slot filename table by direct
    read, not by trusting any prior narrative description."""
    with elf_path.open("rb") as stream:
        elf = ELFFile(stream)
        for name, va in STRING_VAS.items():
            read_string_at(stream, elf, va, name.encode("ascii") + b"\x00")
        slots = relocated_slots(elf)
        table_slots = [TABLE_BASE + 4 * i for i in range(len(TABLE_NAMES))]
        for slot in table_slots:
            if slot not in slots:
                raise ObbXrefError(f"0x{slot:x} is not an R_ARM_RELATIVE target")
        values = [read_word(stream, elf, slot) for slot in table_slots]
        expected = [STRING_VAS[name] for name in TABLE_NAMES]
        if values != expected:
            raise ObbXrefError(f"table at 0x{TABLE_BASE:x} holds {values!r}, expected {expected!r}")
    return {"string_vas": {k: f"{v:08x}" for k, v in STRING_VAS.items()},
            "table_base": f"{TABLE_BASE:08x}", "table_order": TABLE_NAMES}


def verify_smali_evidence():
    if not MOVIE_SMALI.is_file():
        raise ObbXrefError(f"missing {MOVIE_SMALI}")
    text = MOVIE_SMALI.read_text(encoding="utf-8")
    if not MOVIE_PATTERN.search(text):
        raise ObbXrefError("09.mp4 skip-dialog regex chain not found in GL2JNIActivity$9$3.smali")
    return {"file": MOVIE_SMALI.name, "pattern": "MoviePlayer.GetMovieFileName().matches('.*/09.mp4')"}


KNOWN_EVIDENCE = {
    "fftpack.bin": {"source": "elf", "status": "found",
                    "detail": "StorageUtil -> JNI -> CAPP_INFO::Init path copy, proven by #464 "
                              "(docs/re-results/A04_JNI_RUNTIME_BOUND.md); not re-derived here."},
    "sound.dat": {"source": "elf", "status": "found",
                  "detail": "slot 0 of the 3-entry R_ARM_RELATIVE table at 0x34490c, walked by "
                            "Boot_Init (0x2b3464) via Project_Archive_GetFile(i) into m_pFileDAT[0]."},
    "g2d.dat": {"source": "elf", "status": "found",
                "detail": "slot 1 of the same table, into m_pFileDAT[1]."},
    "music.dat": {"source": "elf", "status": "found",
                  "detail": "slot 2 of the same table, into m_pFileDAT[2]."},
    "09.mp4": {"source": "smali", "status": "found",
               "detail": "not a path-construction source: GL2JNIActivity$9$3.smali matches "
                         "MoviePlayer.GetMovieFileName()'s return value against '.*/09.mp4' to "
                         "special-case cutscene #9's skip-dialog UI."},
}


def classify(files, tokens):
    entries = []
    for path, size in sorted(files.items()):
        basename = path.rsplit("/", 1)[-1].lower()
        evidence = KNOWN_EVIDENCE.get(basename)
        matches = sorted(k for k, words in tokens.items() if path.lower().lstrip("/") in words)
        candidates = sorted(k for k, words in tokens.items() if basename in words)
        entry = {"path_sha256": hashlib.sha256(path.encode()).hexdigest(), "size": size,
                 "exact_sources": matches, "basename_sources": candidates}
        if evidence is not None:
            if not candidates:
                raise ObbXrefError(f"{basename}: hardcoded evidence but no basename token match")
            entry["reference"] = "found"
            entry["evidence"] = evidence
        else:
            entry["reference"] = "unresolved"
        entries.append(entry)
    return entries


def build(obb_path=obb.OBB, elf_path=ELF, root=ROOT):
    if hashlib.sha256(elf_path.read_bytes()).hexdigest() != ELF_SHA256:
        raise ObbXrefError("unexpected ELF sha256")
    elf_evidence = verify_elf_evidence(elf_path)
    smali_evidence = verify_smali_evidence()
    with obb_path.open("rb") as stream:
        if obb.os.fstat(stream.fileno()).st_size != obb.SIZE:
            raise ObbXrefError("OBB size mismatch")
        if hashlib.file_digest(stream, "sha256").hexdigest() != obb.SHA:
            raise ObbXrefError("OBB sha256 mismatch")
        files, directories, clusters = obb.inventory(stream)
    tokens = obb.references(root)
    entries = classify(files, tokens)
    found = sum(e["reference"] == "found" for e in entries)
    return {
        "schema": 1, "issue": 733, "stage": "B01",
        "elf_sha256": ELF_SHA256, "obb_sha256": obb.SHA,
        "entry_count": len(entries), "found": found, "unresolved": len(entries) - found,
        "elf_evidence": elf_evidence, "smali_evidence": smali_evidence,
        "entries": entries,
        "acceptance": {
            "promoted_by_name_match_alone": False,
            "reason": (f"{found} of {len(entries)} entries have a proven xref (relocation-backed "
                       "filename table for the 3 *.dat siblings, an already-#464-proven JNI chain "
                       "for fftpack.bin, and a Smali invoke-chain for the one movie regex match); "
                       f"the remaining {len(entries) - found} have no ELF/Smali token match at all "
                       "and stay unresolved, not promoted by assumption."),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    result = build()
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.write_text(text)
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
