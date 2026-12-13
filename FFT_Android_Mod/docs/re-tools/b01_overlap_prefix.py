"""#489. Compare the first two instructions of each eligible A32 overlap."""
import ctypes
import struct
import subprocess
import tempfile
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_MEM_READ,
                     UC_HOOK_MEM_WRITE, UC_PROT_READ, UC_PROT_WRITE, UC_PROT_EXEC)
from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_CPSR

import b01_overlap_elf_evidence as original
import b01_safe_alu_differential as alu

STACK = 0x700800
REGS = (*alu.REGS, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_CPSR)


def compare(model, addr, raw, seed, flags):
    initial = [(seed ^ (i * 0x11111111)) & 0xffffffff for i in range(13)]
    initial += [STACK, 0x710000, addr, flags | 0x10]
    stack = [0xa5a50000 + i for i in range(8)]
    expected = (ctypes.c_uint32 * 25)(*initial, *stack)
    if model(expected):
        raise ValueError("Unmodeled entry")
    u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    u.mem_map(addr & ~4095, 4096, UC_PROT_READ | UC_PROT_EXEC)
    u.mem_write(addr, raw)
    u.mem_map(STACK & ~4095, 4096, UC_PROT_READ | UC_PROT_WRITE)
    u.mem_write(STACK-16, struct.pack("<8I", *stack))
    for reg, value in reversed(list(zip(REGS, initial))):
        u.reg_write(reg, value)
    trace, writes, reads = [], [], []
    u.hook_add(UC_HOOK_CODE, lambda u, pc, size, _: trace.append((pc, size)))
    u.hook_add(UC_HOOK_MEM_READ, lambda u, k, a, n, v, _: reads.append(a))
    u.hook_add(UC_HOOK_MEM_WRITE, lambda u, k, a, n, v, _: writes.append((a, n)))
    u.emu_start(addr, expected[15], timeout=500000, count=2)
    if trace != [(addr, 4), (addr+4, 4)] or reads:
        raise AssertionError("Unexpected instruction or read")
    if writes != [(a, 4) for a in range(expected[13], STACK, 4)]:
        raise AssertionError("Stack write footprint differs")
    actual = [u.reg_read(r) for r in REGS]
    actual.extend(struct.unpack("<8I", u.mem_read(STACK-16, 32)))
    if actual != list(expected):
        raise AssertionError(f"State or stack mismatch at {addr:08x}")


def audit(binary, inventory):
    eligible = alu.audit(binary, inventory)
    entries = [int(r["entry"], 16) for r in eligible["entries"] if r["safe_alu_contract"]]
    if len(set(entries)) != 10 or len(entries) != 10:
        raise ValueError("Review changed ALU prefix set")
    with tempfile.TemporaryDirectory() as tmp, binary.open("rb") as stream:
        lib = Path(tmp) / "prefix.so"
        source = Path(__file__).parent / "c-models/b01_overlap_prefix.c"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-fPIC",
                        "-shared", str(source), "-o", str(lib)], check=True)
        model = ctypes.CDLL(str(lib)).prefix
        model.argtypes = [ctypes.POINTER(ctypes.c_uint32)]
        elf = ELFFile(stream)
        for addr in entries:
            raw, _ = original.read_executable(elf, stream, addr, 8)
            for seed in (0, 1, 0x7fffffff, 0x80000000, 0xffffffff):
                for flags in (0, 0xf0000000):
                    compare(model, addr, raw, seed, flags)
    return entries
