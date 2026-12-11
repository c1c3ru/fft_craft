#!/usr/bin/env python3
"""Tests for the static stack-discipline analysis (issue #494).

  * SyntheticTests - hand-assembled A32 exercising the logic, including the cases
    that MUST be refused (harness coverage only, NOT evidence about the ELF);
  * RealElfTests   - static facts about the original ELF, cross-checked by running
    the same routines in the Unicorn emulator (independent of the static model).
"""
import collections
import random
import struct
import unittest
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from elftools.elf.elffile import ELFFile

import b01_overlap_elf_evidence as baseline
import b01_stack_discipline as sd

ROOT = Path(__file__).resolve().parents[2]
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"
INVENTORY = ROOT / "docs/RE_FUNCTION_INVENTORY.csv"


def md():
    d = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    d.detail = True
    return d


def w(value):
    return struct.pack("<I", value)


def b(pc, target, cond=0xE):
    return w((cond << 28) | (0xA << 24) | (((target - (pc + 8)) >> 2) & 0xFFFFFF))


def bl(pc, target):
    return w((0xE << 28) | (0xB << 24) | (((target - (pc + 8)) >> 2) & 0xFFFFFF))


PUSH_R4_LR = w(0xE92D4010)
PUSH_R4_R5_LR = w(0xE92D4030)
PUSH_LR = w(0xE52DE004)          # str lr, [sp, #-4]!
POP_R4_PC = w(0xE8BD8010)
POP_R4_R5_PC = w(0xE8BD8030)
POP_R4 = w(0xE49D4004)           # ldr r4, [sp], #4  (shown as pop {r4})
MOV_R4_2 = w(0xE3A04002)
POPEQ_R4_PC = w(0x08BD8010)
POP_PC = w(0xE49DF004)           # ldr pc, [sp], #4  (shown as pop {pc})
BX_LR = w(0xE12FFF1E)
BX_R3 = w(0xE12FFF13)
MOV_R4_1 = w(0xE3A04001)
MOV_R0_0 = w(0xE3A00000)
MOV_R4_R4 = w(0xE1A04004)
MOV_LR_R0 = w(0xE1A0E000)
MOV_SP_R0 = w(0xE1A0D000)
ADD_SP_4 = w(0xE28DD004)
SUB_SP_4 = w(0xE24DD004)
SUB_SP_8 = w(0xE24DD008)
ADD_SP_8 = w(0xE28DD008)
STR_IP_PRE = w(0xE52DC004)       # str ip, [sp, #-4]!
LDR_IP_POST = w(0xE49DC004)      # ldr ip, [sp], #4
LDR_R4_SP0 = w(0xE59D4000)       # ldr r4, [sp]
STR_R4_SP0 = w(0xE58D4000)       # str r4, [sp]
NOP = w(0xE1A00000)

BASE = 0x1000


def analyze(program, entry=BASE, windows=None, none_at=()):
    """program: list of 4-byte words laid out from BASE."""
    memory = {BASE + 4 * i: blob for i, blob in enumerate(program)}
    end = BASE + 4 * len(program)

    def read_word(pc):
        return None if pc in none_at else memory.get(pc)

    return sd.analyze_entry(read_word, windows or [(BASE, end)], entry, md())


def verdicts(result):
    return [(r["site"], r["kind"], r["verdict"], tuple(r["problems"])) for r in result["returns"]]


class SyntheticTests(unittest.TestCase):
    def test_push_pop_return_is_proven(self):
        r = analyze([PUSH_R4_LR, MOV_R4_1, POP_R4_PC])
        self.assertEqual(verdicts(r), [("00001008", "pop_pc", sd.PROVEN, ())])
        self.assertEqual(r["conflicts"], [])

    def test_leaf_function_returns_with_bx_lr(self):
        r = analyze([MOV_R0_0, BX_LR])
        self.assertEqual(verdicts(r), [("00001004", "bx_lr", sd.PROVEN, ())])

    def test_callee_saved_register_modified_and_not_restored_is_refused(self):
        r = analyze([MOV_R4_1, BX_LR])
        self.assertEqual(r["returns"][0]["verdict"], sd.UNRESOLVED)
        self.assertEqual(r["returns"][0]["problems"], ["callee_saved_not_restored"])
        self.assertEqual(r["returns"][0]["callee_saved_not_restored"], ["r4"])

    def test_bx_lr_after_a_call_clobbered_lr_is_refused(self):
        r = analyze([bl(BASE, BASE + 12), BX_LR, NOP, BX_LR])
        self.assertEqual(r["returns"][0]["problems"], ["return_address_not_entry_lr"])

    def test_call_between_push_and_pop_is_fine_because_lr_was_saved(self):
        r = analyze([PUSH_R4_LR, bl(BASE + 4, BASE + 16), POP_R4_PC, NOP, BX_LR])
        self.assertEqual([x["verdict"] for x in r["returns"] if x["kind"] == "pop_pc"], [sd.PROVEN])

    def test_restoring_the_wrong_slot_is_refused(self):
        # push {r4, lr}; pop {pc} reads the r4 slot, not the lr slot, and leaves sp unbalanced
        r = analyze([PUSH_R4_LR, POP_PC])
        self.assertEqual(r["returns"][0]["verdict"], sd.UNRESOLVED)
        self.assertEqual(r["returns"][0]["problems"],
                         ["return_address_not_entry_lr", "sp_not_balanced"])

    def test_unbalanced_stack_is_refused(self):
        r = analyze([SUB_SP_8, BX_LR])
        self.assertEqual(r["returns"][0]["problems"], ["sp_not_balanced"])
        self.assertEqual(r["returns"][0]["sp_at_return"], -8)

    def test_balanced_sub_add_is_proven(self):
        r = analyze([SUB_SP_8, ADD_SP_8, BX_LR])
        self.assertEqual(r["returns"][0]["verdict"], sd.PROVEN)

    def test_pre_and_post_indexed_single_register_push_pop_patterns(self):
        r = analyze([STR_IP_PRE, NOP, ADD_SP_4, BX_LR])                 # str ip,[sp,#-4]! ... add sp,#4
        self.assertEqual(r["returns"][0]["verdict"], sd.PROVEN)
        r = analyze([STR_IP_PRE, NOP, LDR_IP_POST, BX_LR])              # ... ldr ip,[sp],#4
        self.assertEqual(r["returns"][0]["verdict"], sd.PROVEN)
        r = analyze([STR_IP_PRE, BX_LR])                                # forgot to pop
        self.assertEqual(r["returns"][0]["problems"], ["sp_not_balanced"])

    def test_register_restored_from_a_stack_slot_counts_as_restored(self):
        r = analyze([PUSH_R4_LR, MOV_R4_1, LDR_R4_SP0, POP_R4_PC])
        self.assertEqual(r["returns"][0]["verdict"], sd.PROVEN)
        r = analyze([PUSH_R4_LR, MOV_R4_1, STR_R4_SP0, POP_R4_PC])      # overwrote the saved r4
        self.assertEqual(r["returns"][0]["problems"], ["callee_saved_not_restored"])

    def test_register_modified_before_the_push_is_not_restored_by_the_pop(self):
        # r4 is changed first, so the slot saves a value that is NOT the entry r4.
        r = analyze([MOV_R4_1, PUSH_R4_LR, MOV_R4_2, POP_R4_PC])
        self.assertEqual(r["returns"][0]["problems"], ["callee_saved_not_restored"])

    def test_pop_without_pc_restores_from_the_right_slot(self):
        r = analyze([PUSH_R4_LR, MOV_R4_1, POP_R4, POP_PC])
        self.assertEqual(r["returns"][0]["verdict"], sd.PROVEN)
        # popping the lr slot into r4 would leave r4 wrong and the pc slot empty
        r = analyze([PUSH_R4_LR, MOV_R4_1, ADD_SP_4, POP_R4, POP_PC])
        self.assertEqual(r["returns"][0]["verdict"], sd.UNRESOLVED)

    def test_conditional_pop_falls_through_to_the_next_return(self):
        r = analyze([PUSH_R4_LR, POPEQ_R4_PC, POP_R4_PC])
        self.assertEqual([(x["site"], x["conditional"], x["verdict"]) for x in r["returns"]],
                         [("00001004", True, sd.PROVEN), ("00001008", False, sd.PROVEN)])

    def test_loop_converges_and_does_not_report_a_spurious_conflict(self):
        program = [PUSH_R4_LR, MOV_R4_R4, b(BASE + 8, BASE + 4, cond=0x1), POP_R4_PC]
        r = analyze(program)
        self.assertEqual(r["conflicts"], [])
        self.assertEqual(r["returns"][0]["verdict"], sd.PROVEN)
        self.assertNotIn("r4", r["node_states"][BASE + 4][1])      # modified on the back edge

    def test_paths_joining_with_different_sp_are_a_real_conflict(self):
        program = [b(BASE, BASE + 16, cond=0x1), SUB_SP_4, b(BASE + 8, BASE + 16),
                   NOP, BX_LR]
        r = analyze(program)
        self.assertEqual([c["reason"] for c in r["conflicts"]], ["stack_pointer_differs_at_join"])
        self.assertIn("stack_pointer_conflict_at_a_join", r["returns"][0]["problems"])
        self.assertEqual(r["returns"][0]["verdict"], sd.UNRESOLVED)

    def test_unmodeled_effects_are_reported_not_assumed(self):
        cases = {"unmodeled_sp_write": [MOV_SP_R0, BX_LR],
                 "bx_indirect_unresolved": [BX_R3],
                 "undecodable_a32_slot": [NOP, NOP]}
        for reason, program in cases.items():
            with self.subTest(reason=reason):
                r = analyze(program, none_at=(BASE + 4,) if reason == "undecodable_a32_slot" else ())
                self.assertIn(reason, {u["reason"] for u in r["unresolved"]})
        self.assertEqual(analyze([MOV_SP_R0, BX_LR])["returns"], [])

    def test_edge_leaving_the_window_is_unresolved(self):
        r = analyze([b(BASE, BASE + 0x400)])
        self.assertEqual([(u["reason"], u["target"]) for u in r["unresolved"]],
                         [("edge_leaves_window", "00001400")])

    def test_edges_carry_the_final_stack_state(self):
        r = analyze([PUSH_R4_LR, bl(BASE + 4, BASE + 12), b(BASE + 8, BASE + 16), NOP, POP_R4_PC])
        edges = {(e["kind"], e["from"], e["to"]): e for e in r["edges"]}
        call = edges[("call", "00001004", "0000100c")]
        self.assertEqual((call["sp"], call["lr_unmodified"]), (-8, True))
        self.assertEqual(call["frame"], [(-8, "r4_0"), (-4, "lr_0")])
        branch = edges[("branch", "00001008", "00001010")]
        self.assertEqual((branch["sp"], branch["lr_unmodified"]), (-8, False))   # after the call

    def test_result_is_deterministic(self):
        program = [PUSH_R4_LR, MOV_R4_R4, b(BASE + 8, BASE + 4, cond=0x1), POP_R4_PC]
        self.assertEqual(analyze(program), analyze(program))


# ---- real ELF, cross-checked by emulation -------------------------------------

def groups_of_the_elf():
    entries = baseline.get_entries(INVENTORY)
    found = collections.defaultdict(set)
    for a, c in baseline.get_pairs(entries):
        found[a["end"]].update((a["start"], c["start"]))
    return found


class RealElfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.groups = groups_of_the_elf()
        with ELF.open("rb") as stream:
            text = ELFFile(stream).get_section_by_name(".text")
            cls.base, cls.data = int(text["sh_addr"]), text.data()
        cls.decoder = md()
        cls.analysis = {}
        for end, starts in sorted(cls.groups.items()):
            for start in sorted(starts):
                cls.analysis[start] = (end, sd.analyze_entry(
                    cls.read_word, [(min(starts), end)], start, cls.decoder))

    @classmethod
    def read_word(cls, pc):
        off = pc - cls.base
        return cls.data[off:off + 4] if 0 <= off <= len(cls.data) - 4 else None

    def test_all_80_returns_of_the_21_entries_are_proven_and_match_the_history(self):
        self.assertEqual(len(self.analysis), 21)
        kinds = collections.Counter()
        sites = set()
        for entry, (end, result) in self.analysis.items():
            self.assertEqual(result["conflicts"], [], f"{entry:08x}")
            for ret in result["returns"]:
                kinds[(ret["kind"], ret["verdict"])] += 1
                if ret["kind"] == "pop_pc":
                    sites.add(ret["site"])
        self.assertEqual(kinds, {("pop_pc", sd.PROVEN): 28, ("bx_lr", sd.PROVEN): 52})
        self.assertEqual(len(sites), 14)     # 28 occurrences = 14 unique pop {..., pc}

    def test_only_the_known_edges_leave_a_group(self):
        leaving = collections.Counter()
        for entry, (end, result) in self.analysis.items():
            lo = min(self.groups[end])
            for e in result["edges"]:
                to = int(e["to"], 16)
                if not (lo <= to < end):
                    leaving[(e["from"], e["to"], e["kind"])] += 1
        self.assertEqual(leaving, {
            ("002cac18", "002ca990", "branch"): 2, ("002cac4c", "002ca990", "branch"): 2,
            ("002cb4a8", "002cb4ec", "branch"): 2, ("002cb178", "002cb0d0", "call"): 2,
            ("002cb8b8", "002cb840", "call"): 2})

    def test_static_proof_agrees_with_execution_in_unicorn(self):
        """Independent of the static model: run the original bytes and observe."""
        from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_ARM
        from unicorn import arm_const as arm
        lo = min(min(s) for s in self.groups.values()) & ~0xFFF
        hi = (max(self.groups) + 0xFFF) & ~0xFFF
        code = bytes(self.data[lo - self.base:hi - self.base])
        sentinel, stack_top = 0x0F000000, 0x40010000
        canaries = {arm.UC_ARM_REG_R4 + i: 0xC0DE0000 + i for i in range(8)}   # r4..r11
        special = [0, 1, 0x80000000, 0x7FF00000, 0x7FF80000, 0xFFFFFFFF, 0x3FF00000, 0x000FFFFF]
        failures, runs = [], 0
        for entry in sorted(self.analysis):
            rng = random.Random(entry)
            for trial in range(40):
                regs = [rng.choice(special) if rng.random() < 0.5 else rng.getrandbits(32)
                        for _ in range(4)]
                uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
                uc.mem_map(lo, hi - lo)
                uc.mem_write(lo, code)
                uc.mem_map(stack_top - 0x1000, 0x1000)
                for reg, value in zip((arm.UC_ARM_REG_R0, arm.UC_ARM_REG_R1,
                                       arm.UC_ARM_REG_R2, arm.UC_ARM_REG_R3), regs):
                    uc.reg_write(reg, value)
                for reg, value in canaries.items():
                    uc.reg_write(reg, value)
                uc.reg_write(arm.UC_ARM_REG_SP, stack_top)
                uc.reg_write(arm.UC_ARM_REG_LR, sentinel)
                try:
                    uc.emu_start(entry, 0, count=20000)
                    ended = "step_limit"
                except UcError:
                    ended = "returned" if uc.reg_read(arm.UC_ARM_REG_PC) == sentinel else "fault"
                runs += 1
                problems = []
                if ended != "returned":
                    problems.append(ended)
                if uc.reg_read(arm.UC_ARM_REG_SP) != stack_top:
                    problems.append("sp")
                for reg, value in canaries.items():
                    if uc.reg_read(reg) != value:
                        problems.append(f"r{reg - arm.UC_ARM_REG_R4 + 4}")
                if problems:
                    failures.append((f"{entry:08x}", trial, problems))
        self.assertEqual(runs, 21 * 40)
        self.assertEqual(failures, [])


if __name__ == "__main__":
    unittest.main()
