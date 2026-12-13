"""Manual metadata audit for the pinned #482 FAT32 image. Never read file payloads after hashing."""
import argparse
import hashlib
import json
import os
import re
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OBB = ROOT / "obb-data/main.202000.com.square_enix.android_googleplay.FFT_en2.obb"
SIZE = 815622218
SHA = "ca56bc16ab20f0f395bf1bdb7651b0073698090d395ac76687dc1aabcca370e3"
ELF_SHA = "bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc"
SECTORS, RESERVED, FAT_SECTORS = 1593012, 32, 1560
DATA = (RESERVED + 2 * FAT_SECTORS) * 512
CLUSTER = 4096
LIMIT = 2 + (SECTORS * 512 - DATA) // CLUSTER
TOKEN = re.compile(rb"[a-zA-Z0-9_./-]+")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def chain(fat, index, used):
    while True:
        require(2 <= index < LIMIT and index not in used, "Invalid or shared cluster")
        used.add(index)
        yield index
        index = struct.unpack_from("<I", fat, 4 * index)[0] & 0x0fffffff
        if index >= 0x0ffffff8:
            return


def long_name(parts, short):
    # Every active entry in this particular volume has a VFAT name.
    checksum = 0
    for byte in short[:11]:
        checksum = (((checksum & 1) << 7) + (checksum >> 1) + byte) & 255
    require(1 <= len(parts) <= 20, "Missing or excessive VFAT records")
    units = bytearray()
    for i, part in enumerate(reversed(parts), 1):
        ordinal = i | (0x40 if i == len(parts) else 0)
        require(part[0] == ordinal and part[13] == checksum, "VFAT sequence or checksum mismatch")
        units += part[1:11] + part[14:26] + part[28:32]
    name = units.decode("utf-16le").split("\0", 1)[0]
    require(name and "/" not in name and name not in (".", ".."), "Invalid path component")
    return name


def inventory(stream):
    stream.seek(0)
    boot = stream.read(512)
    require(len(boot) == 512 and boot[510:] == b"\x55\xaa" and
            struct.unpack_from("<HBHBHH", boot, 11) == (512, 8, RESERVED, 2, 0, 0) and
            struct.unpack_from("<IIHHI", boot, 32) == (SECTORS, FAT_SECTORS, 0, 0, 2),
            "Unexpected FAT32 volume geometry")
    stream.seek(RESERVED * 512)
    fat = stream.read(FAT_SECTORS * 512)
    require(len(fat) == FAT_SECTORS * 512 and fat == stream.read(len(fat)), "FAT copies differ")
    used, files, directories = set(), {}, {""}
    todo = [(2, "")]
    while todo:
        start, parent = todo.pop()
        parts = []
        finished = False
        for cluster in chain(fat, start, used):
            if finished:
                continue
            stream.seek(DATA + (cluster - 2) * CLUSTER)
            block = stream.read(CLUSTER)
            require(len(block) == CLUSTER, "Truncated directory")
            for offset in range(0, CLUSTER, 32):
                row = block[offset:offset+32]
                if not row[0]:
                    finished = True
                    break
                if row[0] == 229:
                    parts.clear()
                    continue
                if row[11] == 15:
                    parts.append(row)
                    continue
                if row[11] & 8 or row[0] == 46:
                    parts.clear()
                    continue
                path = parent + "/" + long_name(parts, row)
                parts.clear()
                require(path not in files and path not in directories, "Duplicate directory entry")
                first, size = struct.unpack_from("<HI", row, 26)
                first |= struct.unpack_from("<H", row, 20)[0] << 16
                if row[11] & 16:
                    directories.add(path)
                    todo.append((first, path))
                else:
                    count = sum(1 for _ in chain(fat, first, used)) if first else 0
                    require(count == (size + CLUSTER - 1) // CLUSTER, "File chain size mismatch")
                    files[path] = size
        require(not parts, "Incomplete VFAT name")
    return files, len(directories), len(used)


def references(root):
    elf = (root / "src/lib/armeabi/libgl2jni.so").read_bytes()
    require(hashlib.sha256(elf).hexdigest() == ELF_SHA, "Unexpected ELF")
    smali = sorted((root / "src/smali").rglob("*.smali"))
    require(smali, "Missing Smali sources")
    tokens = {"elf": set(), "smali": set()}

    def collect(kind, data):
        for word in TOKEN.findall(data):
            if b"." in word:
                tokens[kind].add(word.decode("ascii").lower().lstrip("/"))

    collect("elf", elf)
    for path in smali:
        collect("smali", path.read_bytes())
    return tokens


def reports(files, directories, clusters, tokens):
    entries = []
    for path, size in sorted(files.items()):
        key = path.lower().lstrip("/")
        matches = sorted(k for k, words in tokens.items() if key in words)
        candidates = sorted(k for k, words in tokens.items() if key.rsplit("/", 1)[-1] in words)
        entries.append({"path_sha256": hashlib.sha256(path.encode()).hexdigest(), "size": size,
                        "reference": "found" if matches else "unresolved",
                        "exact_sources": matches, "basename_sources": candidates})
    found = sum(entry["reference"] == "found" for entry in entries)
    summary = {
        "schema": 2, "stage": "B01", "kind": "local_private_obb_integrity_probe",
        "expected_size_bytes": SIZE, "materialized_size_bytes": SIZE, "expected_sha256": SHA,
        "sha256_verified": True, "container": "fat32", "elf_sha256": ELF_SHA,
        "directory_count_including_root": directories, "entry_count": len(files),
        "file_bytes_declared": sum(files.values()), "clusters_visited": clusters,
        "trailing_bytes": SIZE - SECTORS * 512, "exact_path_matches": found,
        "basename_candidates": sum(bool(entry["basename_sources"]) for entry in entries),
        "unresolved": len(files) - found, "runtime_reachability_proven": False,
        "entries_extracted": False, "contains_binary_or_filenames": False,
        "crc_or_data_verified": False, "semantic_certificates_issued": 0, "B01_done": False,
    }
    return summary, {"schema": 2, "sha256": SHA, "elf_sha256": ELF_SHA, "files": entries}


def audit(path, root):
    with path.open("rb") as stream:
        require(os.fstat(stream.fileno()).st_size == SIZE, "OBB size mismatch")
        require(hashlib.file_digest(stream, "sha256").hexdigest() == SHA, "OBB SHA-256 mismatch")
        files, dirs, clusters = inventory(stream)
    return reports(files, dirs, clusters, references(root))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-manifest", type=Path, help="New private file outside the repository")
    args = parser.parse_args()
    summary, manifest = audit(OBB, ROOT)
    if args.private_manifest:
        path = args.private_manifest.resolve()
        require(not path.is_relative_to(ROOT.parent), "Keep private manifest outside repository")
        with open(path, "x", encoding="utf-8", opener=lambda p, flags: os.open(p, flags, 0o600)) as out:
            json.dump(manifest, out, sort_keys=True, indent=2)
            out.write("\n")
    print(json.dumps(summary, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
