"""Offline A32 trace of Options init; all external UI/IO calls are simulated."""
import argparse
import ctypes
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_ARM
from unicorn.arm_const import (UC_ARM_REG_FPEXC, UC_ARM_REG_LR, UC_ARM_REG_PC,
                               UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_SP)

VERSIONS = {
    "1002": ("bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc",
             0x2c562c, 0x2c718c, 0x84),
    "202000": ("67029c994d671c2ad573754f069c6bc8720344710eb61460b8d19a7877b30387",
               0x34ac70, 0x34c7a0, 0x9c),
}
STACK = 0x02000000
RETURN = 0x02200000
WORK = 0x03000000
REGS = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)


def word(value):
    return struct.pack("<I", value & 0xffffffff)


def fbits(value):
    return struct.unpack("<I", struct.pack("<f", float(value)))[0]


def floating(value):
    return struct.unpack("<f", word(value))[0]


def trace(path, version, window, scale, retina, device_type):
    digest, settings, secondary, stride = VERSIONS[version]
    with path.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != digest:
            raise ValueError(f"Unknown ELF for {version}")
        file.seek(0)
        elf = ELFFile(file)
        chunks = [(p["p_vaddr"], p.data(), p["p_memsz"])
                  for p in elf.iter_segments() if p["p_type"] == "PT_LOAD"]
        dyn = elf.get_section_by_name(".dynsym")
        names = {s["st_value"]: s.name for s in dyn.iter_symbols()
                 if s["st_info"]["type"] == "STT_FUNC" and s["st_value"]}
        relocations = []
        for rel in elf.iter_sections():
            if rel.name != ".rel.dyn":
                continue
            table = elf.get_section(rel["sh_link"])
            for r in rel.iter_relocations():
                if r["r_info_type"] == 21:  # R_ARM_GLOB_DAT
                    sym = table.get_symbol(r["r_info_sym"])
                    relocations.append((r["r_offset"], sym["st_value"]))
        if version == "202000":
            rel, plt = elf.get_section_by_name(".rel.plt"), elf.get_section_by_name(".plt")
            names.update({plt["sh_addr"]+32+16*i: dyn.get_symbol(r["r_info_sym"]).name
                          for i, r in enumerate(rel.iter_relocations())})
        else:
            names.update({0x714b8:"memcpy", 0x714c4:"memset",
                          0x2c54b0:"local_init", 0x2c6f08:"local_init"})
    selected = settings if window == "settings" else secondary
    end = selected + ({settings:1968, secondary:1864} if version == "1002"
                      else {settings:1828, secondary:1924})[selected]
    if version == "202000":
        names.update({0x34b394:"local_init", 0x34cf24:"local_init"})
    machine = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    machine.mem_map(0, ((max(a+n for a,_,n in chunks)+4095)//4096)*4096)
    for address, data, _ in chunks:
        machine.mem_write(address, data)
    machine.mem_map(STACK, 0x20000)
    machine.mem_map(0x02400000, 0x800000)
    for i, (address, value) in enumerate(relocations):
        machine.mem_write(address, word(value or (0x02400000 + i * 4096)))
    machine.reg_write(UC_ARM_REG_SP, STACK+0x1f000)
    machine.reg_write(UC_ARM_REG_LR, RETURN)
    machine.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
    result = {"load": [], "decode": [], "register": [], "scale_controls": [],
              "rect_updates": [], "reference": []}

    def read32(addr):
        return int.from_bytes(machine.mem_read(addr, 4), "little")

    def hook(uc, pc, _size, _data):
        if not selected <= pc < end:
            raise ValueError(f"unexpected execution {version}: {pc:#x}")
        instruction = read32(pc)
        if instruction >> 24 != 0xeb:
            return
        target = pc + 8 + (((instruction & 0xffffff) ^ 0x800000) - 0x800000)*4
        name = names.get(target, "")
        a, b, c, d = [uc.reg_read(reg) for reg in REGS]
        sp = uc.reg_read(UC_ARM_REG_SP)
        value = 0
        if name in ("memcpy", "__aeabi_memcpy8"):
            uc.mem_write(a, bytes(uc.mem_read(b, c)))
        elif name == "memset":
            uc.mem_write(a, bytes([b & 255])*c)
        elif name == "__aeabi_memclr8":
            uc.mem_write(a, bytes(b))
        elif "GetDeviceScale" in name:
            value = fbits(scale)
        elif "GetDeviceType" in name:
            value = device_type
        elif "IsDeviceiPhoneRetina4inch" in name:
            value = retina
        elif name == "__aeabi_fcmpge":
            value = int(floating(a) >= floating(b))
        elif name in ("__aeabi_f2iz","__fixsfsi"):
            value = int(floating(a))
        elif name in ("__aeabi_fmul","__mulsf3"):
            value = fbits(floating(a) * floating(b))
        elif "CRECT8Register" in name:
            result["register"] = [struct.unpack("<4i", uc.mem_read(b+i*stride, 16))
                                  for i in range(c)]
        elif "CGX_SCREEN_CORRECT4Init" in name:
            result["reference"] = [b,c]
        elif "CGX_SCREEN_CORRECT10GetCorrect" in name:
            for ptr, data in ((b,0), (c,0), (d,1)):
                uc.mem_write(ptr, word(fbits(data)))
        elif "Area_GetCorrect" in name:
            for ptr, data in ((c,0), (d,0), (read32(sp),1), (read32(sp+4),1)):
                uc.mem_write(ptr, word(fbits(data)))
        elif "CRECT7MulRect" in name:
            result["scale_controls"].append([b, floating(c)])
        elif "CRECT7GetRect" in name:
            rect = result["register"][b]
            uc.mem_write(c, struct.pack("<4i", *rect))
        elif "CRECT7SetRect" in name or "CRECT11SetDrawRect" in name:
            result["rect_updates"].append([pc, b])
        elif "GX_GetScreenW_1X" in name:
            value = 960
        elif "CFILE_DAT4Load" in name:
            result["load"].append([pc, b, c])
        elif "CFILE_DAT6Decode" in name:
            result["decode"].append([pc, b])
        elif "CWORK_MEM3Get" in name:
            value = WORK
        elif name == "local_init" or any(key in name for key in
                ("CRECT4Init", "CRECT12SetEnableAll", "CRECT15SetScreenOffset",
                 "CRECT14SetScreenScale", "CFILE_DAT6Unload", "CEGL2_SPRITE9LoadBegin",
                 "CEGL2_SPRITE7LoadEnd", "CSTEP_BATCH", "HomeIndicatorAutoHidden")):
            pass
        else:
            raise ValueError(f"Unmodeled call {version}: {pc:#x} -> {target:#x} {name}")
        uc.reg_write(UC_ARM_REG_R0, value & 0xffffffff)
        uc.reg_write(UC_ARM_REG_LR, pc+4)
        uc.reg_write(UC_ARM_REG_PC, pc+4)

    machine.hook_add(UC_HOOK_CODE, hook)
    machine.emu_start(selected, RETURN, count=20000)
    if machine.reg_read(UC_ARM_REG_PC) != RETURN or not result["decode"]:
        raise ValueError(f"Trace did not finish {version}/{window}")
    return result


def compare_mapping(result, root):
    source = '#include "dat_menu.h"\nint map(unsigned a, int i) { return menu_record(a, i); }'
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "map.so"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                        "-I", str(root/"native/jni"), "-x", "c", "-", "-o", str(path)],
                       input=source, text=True, check=True)
        lookup = ctypes.CDLL(str(path)).map
        lookup.argtypes = [ctypes.c_uint, ctypes.c_int]
        lookup.restype = ctypes.c_int
        for kind, old in result["1002"].items():
            new = result["202000"][kind]
            source_records = [i for _, i in old["decode"]]
            target_records = [i for _, i in new["decode"]]
            if len(source_records) != len(target_records):
                raise ValueError(f"{kind}: record counts differ")
            if [i+3 for i in source_records] != target_records:
                raise ValueError(f"{kind}: +3 is not equivalent to the selector")
            mapped = [lookup(pc+4, i) for pc, i in old["decode"]]
            expected = target_records if kind.startswith("settings-") else source_records
            if mapped != expected:
                raise ValueError(f"{kind}: adapter scope changed")


def audit_textures(obb, result, root):
    sys.path.insert(0, str(root/"native/decoder/tests"))
    from audit_obb import locate
    from test_decode_record import Decoder
    import b01_obb_metadata as fat
    selected = sorted({i for version in result.values() for variant in version.values()
                       for _, i in variant["decode"]})
    rows = {}
    Decoder.setUpClass()
    try:
        case = Decoder()
        with obb.open("rb") as stream:
            if (obb.stat().st_size != fat.SIZE or
                    hashlib.file_digest(stream, "sha256").hexdigest() != fat.SHA):
                raise ValueError("Unexpected OBB")
            files, _, _ = fat.inventory(stream)
            stream.seek(fat.RESERVED * 512)
            table_data = stream.read(fat.FAT_SECTORS * 512)
            base, _, is_dir = locate(stream, table_data, 2, "base")
            if not is_dir:
                raise ValueError("base is not a directory")
            start, size, is_dir = locate(stream, table_data, base, "g2d.dat")
            if is_dir or size != files["/base/g2d.dat"]:
                raise ValueError("Unexpected g2d.dat")
            chain = list(fat.chain(table_data, start, set()))
            if len(chain) != (size + fat.CLUSTER - 1) // fat.CLUSTER:
                raise ValueError("Unexpected g2d.dat cluster count")

            def read(offset, n):
                if not (0 <= offset <= size and 0 <= n <= size-offset):
                    raise ValueError("Invalid DAT extent")
                data = bytearray()
                while n:
                    cluster, inside = divmod(offset, fat.CLUSTER)
                    take = min(n, fat.CLUSTER-inside)
                    stream.seek(fat.DATA + (chain[cluster]-2)*fat.CLUSTER+inside)
                    block = stream.read(take)
                    if len(block) != take:
                        raise ValueError("Truncated OBB")
                    data += block
                    offset, n = offset+take, n-take
                return bytes(data)

            table, n = struct.unpack_from("<II", read(0, 32), 8)
            if n != 1269 or not 32 <= table <= size-n*16:
                raise ValueError("Unknown DAT table")
            for i in selected:
                if not 0 <= i < n:
                    raise ValueError(f"Index outside DAT: {i}")
                offset, count, _, _ = struct.unpack("<4I", read(table+i*16, 16))
                if count < 16 or offset < 32 or max(offset, table) < min(offset+count, table+n*16):
                    raise ValueError(f"Invalid record extent: {i}")
                record = read(offset, count)
                _, flags, expected, _ = struct.unpack_from("<4I", record)
                if not flags & 2 or not 18 <= expected <= 4_195_328:
                    raise ValueError(f"Unexpected record layout: {i}")
                decoder = zlib.decompressobj()
                plain = decoder.decompress(record[16:], expected+1)
                code, actual = case.call(record, expected)
                if (code or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail
                        or len(plain) != expected or actual != plain):
                    raise ValueError(f"Differential failure: {i}")
                code, _ = case.call(record, expected-1)
                if code != 3:
                    raise ValueError(f"Undersized destination accepted: {i}")
                w, h, bpp, descriptor = struct.unpack_from("<HHBB", plain, 12)
                if plain[:3] != b"\0\0\2" or bpp not in (24, 32) or not w or not h:
                    raise ValueError(f"Unexpected TGA header: {i}")
                if 18 + w*h*(bpp//8) > len(plain):
                    raise ValueError(f"Truncated TGA pixels: {i}")
                rows[i] = [w, h, bpp, descriptor]
    finally:
        Decoder.doClassCleanups()
    return {"unique_records": len(rows), "matched_zlib_and_rejected_short_output": len(rows),
            "tga_header_only": rows, "obb_sha256": fat.SHA}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("legacy", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--obb", type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    output = {}
    for v, path in zip(VERSIONS, (args.legacy, args.new)):
        output[v] = {}
        for kind in ("settings", "secondary"):
            for caption, scale, retina, device_type in [
                    ("1x", 1, 0, 0), ("2x", 2, 0, 0), ("2x-4inch", 2, 1, 0),
                    ("2x-device1", 2, 0, 1)]:
                output[v][f"{kind}-{caption}"] = trace(path, v, kind, scale, retina, device_type)
    compare_mapping(output, root)
    if args.obb:
        output["obb"] = audit_textures(args.obb, output, root)
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
