#!/usr/bin/env python3
"""#720: per-entry decompressed size of base/g2d.dat vs. destination capacities.

Host-only. Reads base/g2d.dat out of the pinned FAT32 OBB (never exports
payload bytes; only numeric metadata is printed/written) and, for every table
entry, records: offset, record size, header flags, declared size (header word
2), actual zlib-inflated size, and whether it exceeds the nominal m_WorkMem
capacity 0x1001 KiB = 4,195,328 bytes usable (allocation is 4,195,392 before 64-byte alignment).

Entry layout (confirmed in docs/REVERSE_ENGINEERING_NOTES.md, "limites de
entrada e saida em g2d.dat"): table at header+8 (u32), count at header+12,
four u32 per row (offset, size, -, -); each record has a 16-byte header
`<I flags, declared, ?>` and, when flags & 2, a zlib stream from byte 16.

This is structural/host evidence only. It does NOT say which entries the game
decodes at run time, nor that the game's decoder (0xb6204) reads the same
extent; see FFT_Android_Mod/docs/re-baseline/G2D_ENTRY149_CAPACITY_720.md.
"""
import argparse
import json
import struct
import sys
import zlib
from pathlib import Path

import b01_obb_metadata as fat

WORKMEM_USABLE = 0x1001 << 10  # kib*1024 as observed on device (capacity=4195328)
WORKMEM_ALLOC = (0x1001 << 10) + 0x40  # New(0x1001) allocation before 64-byte alignment
WORKMEM_NOMINAL = WORKMEM_USABLE
RAW_GETBUF_CAPACITY = 0x20000  # malloc(0x20000) at 0xaf5b0, see G2D_ENTRY149_CAPACITY_720.md


def locate(stream, fatt, parent, wanted):
    parts = []
    for cluster in fat.chain(fatt, parent, set()):
        stream.seek(fat.DATA + (cluster - 2) * fat.CLUSTER)
        block = stream.read(fat.CLUSTER)
        for i in range(0, len(block), 32):
            row = block[i:i + 32]
            if not row[0]:
                raise ValueError(f"ausente: {wanted}")
            if row[0] == 229:
                parts.clear()
                continue
            if row[11] == 15:
                parts.append(row)
                continue
            if row[11] & 8 or row[0] == 46:
                parts.clear()
                continue
            name = fat.long_name(parts, row)
            parts.clear()
            if name == wanted:
                lo, size = struct.unpack_from("<HI", row, 26)
                hi = struct.unpack_from("<H", row, 20)[0]
                return lo | hi << 16, size
    raise ValueError(f"ausente: {wanted}")


def read_g2d(obb):
    with obb.open("rb") as s:
        s.seek(fat.RESERVED * 512)
        fatt = s.read(fat.FAT_SECTORS * 512)
        base, _ = locate(s, fatt, 2, "base")
        first, size = locate(s, fatt, base, "g2d.dat")
        out = bytearray()
        for c in fat.chain(fatt, first, set()):
            s.seek(fat.DATA + (c - 2) * fat.CLUSTER)
            out += s.read(fat.CLUSTER)
        return bytes(out[:size])


def analyze_dat(dat, capacity=WORKMEM_NOMINAL):
    table, count = struct.unpack_from("<II", dat, 8)
    rows = []
    for idx in range(count):
        off, size, _, _ = struct.unpack_from("<4I", dat, table + 16 * idx)
        r = {"index": idx, "offset": off, "size": size}
        if off < 32 or size < 16 or off + size > len(dat):
            r["status"] = "fora_do_arquivo"
            rows.append(r)
            continue
        rec = dat[off:off + size]
        _, flags, declared, _ = struct.unpack_from("<4I", rec)
        r.update(flags=flags, declared=declared)
        if flags & 2:
            d = zlib.decompressobj()
            try:
                out = d.decompress(rec[16:])
                r.update(inflated=len(out), eof=d.eof)
            except zlib.error:
                r["inflated"] = None
                r["status"] = "erro_zlib"
        else:
            r["inflated"] = max(0, size - 16)
        n = r.get("inflated")
        r["exceeds_capacity"] = bool(n is not None and n > capacity)
        r["declared_exceeds_capacity"] = declared > capacity
        rows.append(r)
    return {"count": count, "table": table, "dat_size": len(dat), "capacity": capacity, "entries": rows}


# Direct callers of the decode dispatcher (0xb6e70) and the getter that supplies
# r2 (destination) at each, from the exhaustive scan in b01_g2d_index149_736.py.
DISPATCH = 0xB6E70
WORKMEM_GET = 0xB9DD4   # ldr r0,[r0,#4]; bx lr  -> aligned base, offset 0
RAW_GETBUF = 0xAF118    # ldr r0,[r0,#0x588]; bx lr
SITES_WORKMEM = (0x2AF4EC, 0x2AF6C4, 0x2AFA70, 0x2B00C0, 0x2B3E28, 0x2B5654,
                 0x2B5F7C, 0x2B6A24, 0x2BC23C, 0x2C5958, 0x2C5A38, 0x2C75C0)
SITES_RAW = (0x2AFEE8, 0x2AFF78)
# 0x2b00c0 is the retry of 0x2af6c4 (beq 0x2b0094 from 0x2af6d0) and reuses r2=sl
# set once at 0x2af698/0x2af6a0 (bl 0xb9dd4; mov sl,r0). Inferred from the linear
# disassembly; not proven over the whole CFG. Maps site -> (getter call site, getter).
RETRY_OF = {0x2B00C0: (0x2AF698, WORKMEM_GET)}
# Words checked in the pinned ELF: (address, expected little-endian A32 word).
ELF_WORDS = {
    0xB9DD4: 0xE5900004,  # ldr r0, [r0, #4]
    0xAF118: 0xE5900588,  # ldr r0, [r0, #0x588]
    0xAF5B0: 0xE3A00802,  # mov r0, #0x20000
}
# Resource-version map copied from native/jni/dat_menu.h (ELF 1002 index ->
# OBB 202000 record). Identity everywhere else.
MENU_MAP = (
    (0x2B5F80, (142, 145, 146), -15), (0x2B6A28, (143, 147), -15),
    (0x2BC240, (144, 148), -15), (0x2C595C, (9, 29, 30), +3),
    (0x2C5A3C, tuple(range(10, 29)) + tuple(range(31, 50)), +3),
)


def bl_target(word, pc):
    if (word >> 24) & 0xF != 0xB:
        return None
    imm = word & 0xFFFFFF
    if imm & 0x800000:
        imm -= 1 << 24
    return pc + 8 + imm * 4


def site_destinations(elf_bytes):
    """For each dispatcher call site: which getter produced r2 (nearest preceding BL)."""
    out = {}
    for site in SITES_WORKMEM + SITES_RAW:
        found = None
        if site in RETRY_OF:
            at, getter = RETRY_OF[site]
            ok = bl_target(struct.unpack_from("<I", elf_bytes, at)[0], at) == getter
            out[site] = getter if ok else None
            continue
        for pc in range(site - 4, site - 0x40, -4):
            word = struct.unpack_from("<I", elf_bytes, pc)[0]
            tgt = bl_target(word, pc)
            if tgt in (WORKMEM_GET, RAW_GETBUF):
                found = tgt
                break
        out[site] = found
    return out


def elf_words_ok(elf_bytes):
    return {hex(a): struct.unpack_from("<I", elf_bytes, a)[0] == w for a, w in ELF_WORDS.items()}


def mapped_records():
    return sorted({(hex(c), i, i + d) for c, idx, d in MENU_MAP for i in idx})


def exposure(entries, capacity=WORKMEM_USABLE):
    """Mapped (caller, ELF index) -> OBB record -> fits m_WorkMem / RAW_GetBuf?"""
    by = {e["index"]: e for e in entries}
    rows = []
    for caller, idx, rec in mapped_records():
        n = by[rec]["inflated"]
        rows.append({"caller": caller, "elf_index": idx, "obb_record": rec, "inflated": n,
                     "fits_workmem": n <= capacity, "fits_raw_getbuf": n <= RAW_GETBUF_CAPACITY})
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("obb", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--elf", type=Path)
    a = p.parse_args()
    res = analyze_dat(read_g2d(a.obb))
    ex = [e["index"] for e in res["entries"] if e.get("exceeds_capacity")]
    dx = [e["index"] for e in res["entries"] if e.get("declared_exceeds_capacity")]
    res["summary"] = {"exceeding_inflated": ex, "exceeding_declared": dx}
    res["record_sizes_over_raw_getbuf"] = [e["index"] for e in res["entries"]
                                           if e.get("inflated", 0) > RAW_GETBUF_CAPACITY]
    res["mapped_exposure"] = exposure(res["entries"])
    if a.elf:
        eb = a.elf.read_bytes()
        res["elf_words_ok"] = elf_words_ok(eb)
        res["site_destination_getter"] = {hex(k): (hex(v) if v else None)
                                          for k, v in site_destinations(eb).items()}
    res["entries"] = [{k: e[k] for k in ("index", "inflated", "declared") if k in e}
                      for e in res["entries"] if e.get("exceeds_capacity")
                      or e["index"] in (133, 132, 148, 160)]
    text = json.dumps(res, indent=1, sort_keys=True)
    if a.out:
        a.out.write_text(text + "\n")
    print(json.dumps(res["summary"]), res["count"], file=sys.stderr)


if __name__ == "__main__":
    main()
