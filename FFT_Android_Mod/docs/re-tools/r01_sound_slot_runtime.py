#!/usr/bin/env python3
"""R01 (#702): runtime trace of sound slot 0x34615c and the BL at 0x2bf008.

Evidence classes (kept separate on purpose, see AGENTS.md):
  * REAL-LOADER: relocations of the original ELF applied by this tool exactly
    as the Android linker does for R_ARM_RELATIVE/ABS32/GLOB_DAT/JUMP_SLOT to
    DEFINED symbols; undefined imports are NOT resolved (no libc is loaded).
  * REAL-CODE: original ARM bytes of 0x2b2b7c / 0x28c320 / 0x2bf008 /
    0x2b7ccc executed in Unicorn over that relocated image.
  * SYNTHETIC: any state NOT produced by the loader (game state written by
    gameplay code) is injected by the tool and labelled synthetic.  These
    runs test the harness / branch structure, never prove runtime values.
  * STATIC: literal-pool cross references found by linear disassembly.
Not done: .init_array execution, libc/libstdc++ behaviour, ASLR base of a
real process, Java/JNI start-up that populates the game state.
"""
import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from capstone.arm_const import ARM_REG_PC
from elftools.elf.elffile import ELFFile
from elftools.elf.relocation import RelocationSection
from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE,
                     UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_PROT_ALL)
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
                               UC_ARM_REG_R1, UC_ARM_REG_R4, UC_ARM_REG_R5,
                               UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_SP)

ELF_SHA256 = "bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc"
SLOT = 0x34615C
G_FFTSTATE = 0x19DD0D0
G_FFTSTATE_SIZE = 1660
FIELD_BL_ARG = 0x28                   # R1 passed to 0x28c320 by 0x2b2b98
FIELD_OFFSET = (FIELD_BL_ARG + 0xE) * 4  # 0x28c320: r0[(r1+0xe)]
V2ICON_BASE = 0x19DBC80               # base resolved at 0x2b7cd0 (pc+literal)
V2ICON_ELEM_OFF = 0xD04
V2ICON_IDX_SOUND_DOUBLE = 0xC8
V2ICON_SLOT = V2ICON_BASE + V2ICON_ELEM_OFF + 4 * V2ICON_IDX_SOUND_DOUBLE
ENTRY = 0x2B2B7C
BL_CHKSEDOUBLE_SITE = 0x2B2BAC
CHKSEDOUBLE = 0x2BF008
BOUNDARY_NEXT_CALL = 0xB6CD8          # first callee after the guards
RET_SENTINEL = 0x7F000000
BASES = (0x40000000, 0x5A3C4000)


def read_elf(path):
    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != ELF_SHA256:
        raise ValueError("wrong libgl2jni.so armeabi (sha256 mismatch)")
    return data


def u32(data, off):
    return struct.unpack_from("<I", data, off)[0]


def elf_facts(path):
    data = read_elf(path)
    with open(path, "rb") as fh:
        elf = ELFFile(fh)
        loads = [dict(vaddr=s["p_vaddr"], off=s["p_offset"],
                      filesz=s["p_filesz"], memsz=s["p_memsz"],
                      flags=s["p_flags"])
                 for s in elf.iter_segments() if s["p_type"] == "PT_LOAD"]
        relro = [(s["p_vaddr"], s["p_vaddr"] + s["p_memsz"])
                 for s in elf.iter_segments() if s["p_type"] == "PT_GNU_RELRO"]
        sec = {s.name: s for s in elf.iter_sections()}
        init_array = [u32(data, sec[".init_array"]["sh_offset"] + 4 * i)
                      for i in range(sec[".init_array"]["sh_size"] // 4)]
        init_array = [v for v in init_array if v]
        sym = {}
        dynsym = sec[".dynsym"]
        for s in dynsym.iter_symbols():
            if s.name in ("g_FFTState",):
                sym[s.name] = (s["st_value"], s["st_size"],
                               s["st_info"]["type"], s["st_shndx"])
        relocs = []
        for s in elf.iter_sections():
            if isinstance(s, RelocationSection):
                symtab = elf.get_section(s["sh_link"])
                for r in s.iter_relocations():
                    si = r["r_info_sym"]
                    sy = symtab.get_symbol(si) if si else None
                    relocs.append(dict(
                        off=r["r_offset"], type=r["r_info_type"],
                        sec=s.name, sym=sy.name if sy else "",
                        defined=bool(sy and sy["st_shndx"] != "SHN_UNDEF"),
                        value=sy["st_value"] if sy else 0))
        exidx = sec[".ARM.exidx"]
        starts = set()
        for i in range(exidx["sh_size"] // 8):
            w = u32(data, exidx["sh_offset"] + 8 * i)
            if not w & 0x80000000:
                off = w - (1 << 31) if w & 0x40000000 else w
                starts.add((exidx["sh_addr"] + 8 * i + off) & 0x7FFFFFFF)
        text = (sec[".text"]["sh_addr"], sec[".text"]["sh_size"])
    return dict(data=data, loads=loads, relro=relro, init_array=init_array,
                sym=sym, relocs=relocs, func_starts=sorted(starts),
                text=text)


def load_image(facts, base):
    """Map PT_LOADs at `base` and apply the dynamic relocations."""
    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    end = max(s["vaddr"] + s["memsz"] for s in facts["loads"])
    size = (end + 0xFFF) & ~0xFFF
    uc.mem_map(base, size, UC_PROT_ALL)
    for s in facts["loads"]:
        uc.mem_write(base + s["vaddr"],
                     facts["data"][s["off"]:s["off"] + s["filesz"]])
    applied = {}
    skipped = {}
    for r in facts["relocs"]:
        place = base + r["off"]
        t = r["type"]
        cur = struct.unpack("<I", bytes(uc.mem_read(place, 4)))[0]
        if t == 23:                              # R_ARM_RELATIVE
            val = cur + base
        elif t in (21, 22) and r["defined"]:     # GLOB_DAT / JUMP_SLOT
            val = base + r["value"]
        elif t == 2 and r["defined"]:            # ABS32
            val = base + r["value"] + cur
        else:
            skipped[(t, r["sec"])] = skipped.get((t, r["sec"]), 0) + 1
            continue
        uc.mem_write(place, struct.pack("<I", val & 0xFFFFFFFF))
        applied[t] = applied.get(t, 0) + 1
    return uc, applied, skipped


def scenario(facts, base, r1, g_word=None, v2icon=None, until=None):
    uc, _, _ = load_image(facts, base)
    uc.mem_map(RET_SENTINEL & ~0xFFF, 0x1000, UC_PROT_ALL)
    # stack: use pages after image end (image is mapped to its page-rounded end)
    stack_page = base + ((max(s["vaddr"] + s["memsz"] for s in facts["loads"])
                          + 0xFFF) & ~0xFFF)
    uc.mem_map(stack_page, 0x4000, UC_PROT_ALL)
    uc.reg_write(UC_ARM_REG_SP, stack_page + 0x3000)
    if g_word is not None:                       # SYNTHETIC injection
        uc.mem_write(base + G_FFTSTATE + FIELD_OFFSET,
                     struct.pack("<I", g_word))
    if v2icon is not None:                       # SYNTHETIC injection
        uc.mem_write(base + V2ICON_SLOT, struct.pack("<I", v2icon))
    uc.reg_write(UC_ARM_REG_R0, 0x11110000)
    uc.reg_write(UC_ARM_REG_R1, r1)
    uc.reg_write(UC_ARM_REG_LR, RET_SENTINEL)
    pcs, reads, writes = [], [], []

    def on_code(_uc, addr, size, _ud):
        pcs.append(addr - base if addr != RET_SENTINEL else addr)
        if until is not None and addr == base + until:
            _uc.emu_stop()

    def on_read(_uc, access, addr, size, value, _ud):
        reads.append((addr - base, struct.unpack(
            "<I", bytes(_uc.mem_read(addr, 4)))[0]))

    def on_write(_uc, access, addr, size, value, _ud):
        if addr < stack_page:
            writes.append((addr - base, value & 0xFFFFFFFF))

    uc.hook_add(UC_HOOK_CODE, on_code)
    uc.hook_add(UC_HOOK_MEM_READ, on_read, begin=base, end=stack_page)
    uc.hook_add(UC_HOOK_MEM_WRITE, on_write, begin=base, end=stack_page + 0x4000)
    uc.emu_start(base + ENTRY, RET_SENTINEL, count=400)
    final = uc.reg_read(UC_ARM_REG_PC)
    return dict(pcs=pcs, reads=reads, writes=writes,
                final_pc=final - base if base <= final < stack_page else final,
                r0=uc.reg_read(UC_ARM_REG_R0), r7=uc.reg_read(UC_ARM_REG_R7),
                r4=uc.reg_read(UC_ARM_REG_R4))


def static_xrefs(facts):
    """Literal-pool xrefs: ldr rN,[pc,#x] ... add/ldr using pc and rN."""
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    md.detail = True
    md.skipdata = True
    data = facts["data"]
    t0, tsz = facts["text"]
    window = {}
    hits = []
    for ins in md.disasm(data[t0:t0 + tsz], t0):
        if ins.id == 0:
            continue
        ops = ins.operands
        if ins.mnemonic == "ldr" and len(ops) == 2 and ops[1].type == 3 \
                and ops[1].mem.base == ARM_REG_PC and ops[1].mem.index == 0:
            lit_addr = ins.address + 8 + ops[1].mem.disp
            if 0 <= lit_addr + 4 <= len(data):
                window[ops[0].reg] = (u32(data, lit_addr), ins.address)
            continue
        eff = None
        if ins.mnemonic == "ldr" and len(ops) == 2 and ops[1].type == 3 \
                and ops[1].mem.base == ARM_REG_PC and ops[1].mem.index in window:
            eff = (ins.address + 8 + window[ops[1].mem.index][0]) & 0xFFFFFFFF
        elif ins.mnemonic == "add" and len(ops) == 3 and ops[1].type == 1 \
                and ops[1].reg == ARM_REG_PC and ops[2].type == 1 \
                and ops[2].reg in window:
            eff = (ins.address + 8 + window[ops[2].reg][0]) & 0xFFFFFFFF
        if eff is not None:
            hits.append((ins.address, eff))
        if ops and ops[0].type == 1 and ins.mnemonic not in ("ldr",):
            window.pop(ops[0].reg, None) if ins.mnemonic not in (
                "cmp", "tst", "str", "bl", "b") else None
    return hits


def owner(starts, addr):
    lo = [s for s in starts if s <= addr]
    return lo[-1] if lo else None


def build_report(path):
    facts = elf_facts(path)
    rep = {"elf_sha256": ELF_SHA256}
    slot_rel = [r for r in facts["relocs"] if r["off"] == SLOT]
    off = next(s for s in facts["loads"]
               if s["vaddr"] <= SLOT < s["vaddr"] + s["filesz"])
    file_word = u32(facts["data"], off["off"] + SLOT - off["vaddr"])
    rep["slot"] = dict(
        addr=SLOT, file_word=file_word,
        relocs=[(r["type"], r["sec"], r["sym"]) for r in slot_rel],
        in_relro=any(a <= SLOT < b for a, b in facts["relro"]),
        g_FFTState=facts["sym"].get("g_FFTState"))
    rep["init_array"] = facts["init_array"]
    per_base = []
    for base in BASES:
        uc, applied, skipped = load_image(facts, base)
        val = struct.unpack("<I", bytes(uc.mem_read(base + SLOT, 4)))[0]
        per_base.append(dict(base=base, slot_runtime=val,
                             delta=val - base, applied=applied,
                             skipped={f"{k[0]}:{k[1]}": v
                                      for k, v in skipped.items()}))
    rep["per_base"] = per_base
    base = BASES[0]
    sc = {}
    for name, kw in {
        "A_pristine_bss_r1=1": dict(r1=1),
        "A_pristine_bss_r1=0": dict(r1=0),
        "S_gword=1_v2icon=1": dict(r1=1, g_word=1, v2icon=1),
        "S_gword=1_v2icon=0_r1=1": dict(r1=1, g_word=1, v2icon=0,
                                        until=BOUNDARY_NEXT_CALL),
        "S_gword=1_v2icon=0_r1=0x2a0": dict(r1=0x2A0, g_word=1, v2icon=0),
    }.items():
        sc[name] = scenario(facts, base, **kw)
    rep["scenarios"] = sc
    hits = static_xrefs(facts)
    starts = facts["func_starts"]
    rep["xref_slot_fn"] = sorted({owner(starts, a) for a, e in hits
                                  if e == SLOT})
    rep["xref_v2icon_base_fn"] = sorted({owner(starts, a) for a, e in hits
                                         if e == V2ICON_BASE})
    inits = {owner(starts, v & ~1) for v in facts["init_array"]}
    rep["init_fn_direct_hits"] = sorted(
        {owner(starts, a) for a, e in hits
         if e == SLOT or G_FFTSTATE <= e < G_FFTSTATE + G_FFTSTATE_SIZE
         or e == V2ICON_BASE} & inits)
    rep["n_xref_hits"] = len(hits)
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("elf")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    rep = build_report(args.elf)
    json.dump(rep, sys.stdout, indent=1, default=lambda o: hex(o)
              if isinstance(o, int) else str(o))
    print()


if __name__ == "__main__":
    main()
