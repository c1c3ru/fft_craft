"""#489: bounded, independent evidence for the 34 owned sources reached only
through a bounded ARM branch table (``cmp``+conditional ``add pc,pc,rN,lsl#2``).

``b01_source_classification.descend`` now resolves this idiom itself (the 34
sources are ``code_reached_direct_cfg``/``code_reached_assuming_call_return``
in the committed artifact, not ``unreached_unresolved``). This file keeps the
independent, Unicorn-executed proof that the real ELF bytes/targets match."""
import csv
import json
import struct
import unittest
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_PROT_EXEC, UC_PROT_READ, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_CPSR

import b01_source_classification as sc

ROOT = Path(__file__).resolve().parents[2]
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"
INVENTORY = ROOT / "docs/RE_FUNCTION_INVENTORY.csv"
ARTIFACT = ROOT / "docs/re-results/B01_SOURCE_CLASSIFICATION.json"

# Owner -> (ADDLS address, index register, maximum unsigned index, source count).
TABLES = {
    0x087700: (0x087af4, 3, 7, 8),
    0x0bddd8: (0x0bde0c, 1, 5, 9),
    0x24265c: (0x242690, 3, 4, 2),
    0x28c32c: (0x28c3c0, 0, 5, 15),
}

# The 34 sources that were `unreached_unresolved` before b01_source_classification
# learned this guard+table idiom (owner -> its addresses, matching TABLES' counts).
GUARDED_SOURCES = {
    0x087700: (0x878fc, 0x87918, 0x87934, 0x87950, 0x87968, 0x8797c, 0x87990, 0x87bb4),
    0x0bddd8: (0xbdea8, 0xbdec8, 0xbdedc, 0xbdf0c, 0xbdf74, 0xbdfa0, 0xbdfbc, 0xbdff8, 0xbe00c),
    0x24265c: (0x242834, 0x242ec4),
    0x28c32c: (0x28c3f4, 0x28c410, 0x28c444, 0x28c458, 0x28c478, 0x28c48c, 0x28c4a8,
               0x28c4b4, 0x28c4cc, 0x28c4d8, 0x28c4f8, 0x28c504, 0x28c524, 0x28c54c, 0x28c558),
}


class GuardedSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sc.baseline.sha256(ELF) != sc.ELF_SHA256:
            raise ValueError("Unexpected ELF")
        with ELF.open("rb") as stream:
            text = ELFFile(stream).get_section_by_name(".text")
            cls.base, cls.data = text["sh_addr"], text.data()
        with INVENTORY.open(encoding="utf-8-sig") as stream:
            cls.sizes = {int(r["address"], 16): int(r["size"]) for r in csv.DictReader(stream)}
        report = json.loads(ARTIFACT.read_text(encoding="utf-8"))
        cls.all_rows = {int(r["source_addr"], 16): r for r in report["sources"]}
        cls.sources = {address: cls.all_rows[address]
                       for group in GUARDED_SOURCES.values() for address in group}

    def read(self, pc):
        offset = pc - self.base
        return self.data[offset:offset+4]

    def branch_target(self, pc, link=False):
        opcode, = struct.unpack("<I", self.read(pc))
        self.assertEqual(opcode >> 24, 0xeb if link else 0xea)
        delta = int.from_bytes(self.read(pc)[:3], "little", signed=True)
        return (pc + 8 + 4 * delta) & 0xffffffff

    def execute_branch(self, pcs, target, register=0, value=0):
        # Only place the instructions under test in memory. Never enter the callee.
        cpu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        for page in {pc & ~4095 for pc in [*pcs, target]}:
            cpu.mem_map(page, 4096, UC_PROT_EXEC | UC_PROT_READ)
        for pc in pcs:
            cpu.mem_write(pc, self.read(pc))
        cpu.reg_write(UC_ARM_REG_CPSR, 0x10)
        cpu.reg_write(UC_ARM_REG_R0 + register, value)
        trace = []
        cpu.hook_add(UC_HOOK_CODE, lambda u, a, size, ctx: trace.append(a))
        cpu.emu_start(pcs[0], target, timeout=500000, count=len(pcs))
        self.assertEqual(trace, pcs)
        self.assertEqual(cpu.reg_read(UC_ARM_REG_PC), target)
        return cpu.reg_read(UC_ARM_REG_LR)

    def test_original_guards_and_branch_tables(self):
        for owner, (site, reg, limit, _) in TABLES.items():
            # CMP Rn,#limit followed immediately by ADDLS PC,PC,Rn,LSL #2.
            self.assertEqual(self.read(site-4), struct.pack("<I", 0xe3500000 | reg << 16 | limit))
            self.assertEqual(self.read(site), struct.pack("<I", 0x908ff100 | reg))
            for index in (*range(limit+1), limit+1, 0xffffffff):
                with self.subTest(site=hex(site), index=index):
                    slot = site + 8 + 4 * index if index <= limit else site + 4
                    target = self.branch_target(slot)
                    self.assertTrue(owner <= target < owner + self.sizes[owner])
                    self.execute_branch([site-4, site, slot], target, reg, index)

    def test_owner_to_guard_and_slot_to_source(self):
        # b01_source_classification.descend now resolves the guard+table idiom
        # itself: starting only from the declared function entry (no manual
        # per-slot seeding) already reaches every guarded source.
        self.assertEqual(len(self.sources), 34)
        decoder = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        decoder.detail = True
        for owner, (site, _, limit, expected) in TABLES.items():
            sites = set(GUARDED_SOURCES[owner])
            self.assertEqual(len(sites), expected)
            for assume in (False, True):
                entry = sc.descend(self.read, owner, owner+self.sizes[owner],
                                   [{"start": owner}], decoder, assume)[0]
                covered = sites.intersection(entry)
                # Structural paths only. Register values at the guard, path
                # feasibility and any runtime return remain independent questions.
                self.assertEqual(covered, sites if assume or owner == 0x24265c else set())
                if site in entry:
                    self.assertEqual(entry[site], (owner, site-4))

    def test_sources_are_now_resolved_not_unreached(self):
        # b01_source_classification.descend now recognizes the guard+table
        # idiom itself: these 34 are DIRECT/ASSUMED in the committed artifact,
        # not unreached_unresolved (the state before this fix).
        self.assertEqual(len(self.sources), 34)
        for pc, row in self.sources.items():
            with self.subTest(source=hex(pc)):
                self.assertIn(row["classification"],
                              (sc.DIRECT, sc.ASSUMED), row["classification"])
                self.assertNotEqual(row["classification"], sc.UNREACHED)
                self.assertIsNotNone(row["witness_entry"])
                self.assertEqual(row["needs_review"], row["classification"] == sc.ASSUMED)

    def test_isolated_bl_destinations_and_return_addresses(self):
        self.assertEqual(len(self.sources), 34)
        for pc, row in self.sources.items():
            with self.subTest(source=hex(pc)):
                target = self.branch_target(pc, link=True)
                self.assertEqual(self.read(pc).hex(), row["opcode_hex"])
                self.assertEqual(target, int(row["target"], 16))
                self.assertEqual(self.execute_branch([pc], target), pc+4)
                self.assertFalse(row["runtime_proven"])
