"""#570: run the original wrappers and callees up to the unresolved libc dispatch."""
import struct
import unittest
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import (Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_MEM_READ,
                     UC_HOOK_MEM_WRITE, UC_PROT_EXEC, UC_PROT_READ, UC_PROT_WRITE)
from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC,
                               UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_R12)

import b01_overlap_elf_evidence as original

BINARY = Path(__file__).resolve().parents[2] / "src/lib/armeabi/libgl2jni.so"
SP, RETURN = 0x700800, 0x710000
DELETE, NEW_ARRAY = 0x2c9114, 0x2c9a24
# Wrapper, real operator new, interworking veneers with literals and PLT entries.
REGIONS = ((DELETE, 12), (NEW_ARRAY, 8), (0x2c99b4, 76),
           (0x2ce06c, 16), (0x2ce07c, 16), (0x714dc, 12), (0x714e8, 12))


class OriginalAllocatorBoundaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if original.sha256(BINARY) != original.PINNED_ELF_SHA:
            raise ValueError("Unexpected original ELF")
        with BINARY.open("rb") as stream:
            elf = ELFFile(stream)
            cls.code = {a: original.read_executable(elf, stream, a, n)[0] for a, n in REGIONS}
            rel = elf.get_section_by_name(".rel.plt")
            symbols = elf.get_section(rel["sh_link"])
            cls.slots = {r["r_offset"]: symbols.get_symbol(r["r_info_sym"]).name
                         for r in rel.iter_relocations() if r["r_info_type"] == 22}  # R_ARM_JUMP_SLOT

    def execute(self, start, arg, flags, path, end, stack_words, reads):
        u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        for page in {a & ~4095 for a in (*self.code, RETURN)}:
            u.mem_map(page, 4096, UC_PROT_READ | UC_PROT_EXEC)
        for addr, code in self.code.items():
            u.mem_write(addr, code)
        u.mem_map(SP-2048, 4096, UC_PROT_READ | UC_PROT_WRITE)
        stack = bytearray([0xa5] * 4096)
        u.mem_write(SP-2048, bytes(stack))
        u.reg_write(UC_ARM_REG_CPSR, flags | 0x30)
        u.reg_write(UC_ARM_REG_SP, SP)
        u.reg_write(UC_ARM_REG_LR, RETURN | 1)
        regs = [arg] + [0x11220000 + i for i in range(1, 13)]
        for i, value in enumerate(regs):
            u.reg_write(UC_ARM_REG_R0+i, value)
        trace, loads, stores = [], [], []

        def check_pc(cpu, pc, size, _):
            if len(trace) >= len(path) or path[len(trace)] != pc:
                cpu.emu_stop()
                return
            trace.append(pc)
            self.assertEqual(bool(cpu.reg_read(UC_ARM_REG_CPSR) & 32),
                             pc not in (0x2ce070, 0x2ce074, 0x2ce080, 0x2ce084, 0x714dc,
                                        0x714e0, 0x714e8, 0x714ec))

        u.hook_add(UC_HOOK_CODE, check_pc)
        u.hook_add(UC_HOOK_MEM_READ, lambda c, k, a, n, v, d: loads.append((a, n)))
        u.hook_add(UC_HOOK_MEM_WRITE, lambda c, k, a, n, v, d: stores.append((a, n)))
        # No GOT or allocator mapping. Stop before LDR PC or at the null return.
        u.emu_start(start | 1, end, timeout=500000, count=len(path))
        self.assertEqual(trace, path)
        self.assertEqual(u.reg_read(UC_ARM_REG_PC), end)
        self.assertEqual(u.reg_read(UC_ARM_REG_R0), arg)
        # CMP R0,#0 sets C for delete. ADDS R0,R4,#0 clears C for new[].
        nzcv = (arg & 0x80000000) | (int(arg == 0) << 30) | (int(start == DELETE) << 29)
        self.assertEqual(u.reg_read(UC_ARM_REG_CPSR) & 0xf0000000, nzcv)
        self.assertEqual(loads, [(a, 4) for a in reads])
        self.assertEqual(stores, [(a, 4) for a in stack_words])
        for a, value in stack_words.items():
            struct.pack_into("<I", stack, a-SP+2048, value)
        self.assertEqual(u.mem_read(SP-2048, 4096), stack)
        for i in range(1, 12):
            expected = arg if i == 4 and start == NEW_ARRAY else regs[i]
            self.assertEqual(u.reg_read(UC_ARM_REG_R0+i), expected)
        return u

    def check_dispatch(self, u, plt, symbol, slot, lr, depth):
        self.assertEqual(u.reg_read(UC_ARM_REG_SP), SP-depth)
        self.assertEqual(u.reg_read(UC_ARM_REG_LR), lr)
        self.assertFalse(u.reg_read(UC_ARM_REG_CPSR) & 32)
        # A32 LDR pc,[ip,#imm12]! at the stop PC. Verify the effective slot
        # against the original relocation without dereferencing the pointer.
        word = struct.unpack_from("<I", self.code[plt], 8)[0]
        self.assertEqual(word >> 12, 0xe5bcf)
        self.assertEqual(u.reg_read(UC_ARM_REG_R12) + (word & 4095), slot)
        self.assertEqual(self.slots[slot], symbol)

    def test_delete_null_returns_without_libc(self):
        u = self.execute(DELETE, 0, 0, [DELETE, DELETE+2, DELETE+4, DELETE+10],
                         RETURN, {SP-8: 0x11220003, SP-4: RETURN | 1}, [SP-8, SP-4])
        self.assertEqual(u.reg_read(UC_ARM_REG_SP), SP)
        self.assertEqual(u.reg_read(UC_ARM_REG_LR), RETURN | 1)
        self.assertTrue(u.reg_read(UC_ARM_REG_CPSR) & 32)

    def test_delete_nonnull_to_free(self):
        path = [DELETE, DELETE+2, DELETE+4, DELETE+6, 0x2ce07c, 0x2ce080,
                0x2ce084, 0x714dc, 0x714e0]
        for arg in (0x600000, 0x600100):
            for flags in (0, 0xf0000000):
                with self.subTest(arg=arg, flags=flags):
                    u = self.execute(DELETE, arg, flags, path, 0x714e4,
                                     {SP-8: 0x11220003, SP-4: RETURN | 1}, [0x2ce088])
                    self.check_dispatch(u, 0x714dc, "free", 0x347d84, 0x2c911f, 8)

    def test_new_array_to_first_malloc(self):
        path = [NEW_ARRAY, NEW_ARRAY+2, 0x2c99b4, 0x2c99b6, 0x2c99b8, 0x2c99c4,
                0x2c99c6, 0x2ce06c, 0x2ce070, 0x2ce074, 0x714e8, 0x714ec]
        for arg in (0, 1, 0x10c, 0x7fffffff, 0x80000000, 0xffffffff):
            for flags in (0, 0xf0000000):
                with self.subTest(arg=arg, flags=flags):
                    u = self.execute(NEW_ARRAY, arg, flags, path, 0x714f0,
                                     {SP-8: 0x11220003, SP-4: RETURN | 1,
                                      SP-16: 0x11220004, SP-12: 0x2c9a2b}, [0x2ce078])
                    self.check_dispatch(u, 0x714e8, "malloc", 0x347d88, 0x2c99cb, 16)
