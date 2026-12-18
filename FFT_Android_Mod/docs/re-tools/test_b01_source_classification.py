#!/usr/bin/env python3
"""Tests for the B01 source classification (issue #489).

Kept apart on purpose:
  * RealElfTests            - facts about the pinned original ELF (real bytes),
                              cross-checked by code that does not share the tool's path;
  * ValidatorNegativeTests  - mutations of the real report must be rejected;
  * DescentSyntheticTests / ClassifyRulesTests - hand-assembled A32 and plain
    sets exercising the logic (harness coverage only, NOT evidence on the ELF).
"""
import copy
import inspect
import json
import struct
import tempfile
import unittest
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from capstone.arm import ARM_INS_LDR, ARM_OP_MEM, ARM_REG_PC
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_MEM_READ
from unicorn.arm_const import UC_ARM_REG_SP, UC_ARM_REG_PC

import b01_overlap_elf_evidence as baseline
import b01_source_classification as sc
import b01_source_section_partition as partition

ROOT = Path(__file__).resolve().parents[2]
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"
INVENTORY = ROOT / "docs/RE_FUNCTION_INVENTORY.csv"
RESULTS = ROOT / "docs/re-results"
ARTIFACT = RESULTS / "B01_SOURCE_CLASSIFICATION.json"

DIRECT = "code_reached_direct_cfg"
ASSUMED = "code_reached_assuming_call_return"
LITERAL = "literal_pool_word"
CONFLICT = "conflict_code_reach_and_literal_load"
UNREACHED = "unreached_unresolved"


_REPORT = []


def real_report():
    """One shared build of the real report (about 25 s); treat as read-only."""
    if not _REPORT:
        _REPORT.append(sc.build_report(ELF, INVENTORY))
    return _REPORT[0]


def md():
    d = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    d.detail = True
    return d


# ---- real ELF ---------------------------------------------------------------

class RealElfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = real_report()
        cls.rows = {r["source_addr"]: r for r in cls.report["sources"]}

    def test_real_counts_after_indexed_load_review(self):  # A3
        # The seven previously conflicting sites are checked against actual
        # memory accesses below. The CFG and the 2,126 candidate pairs are unchanged.
        self.assertEqual(self.report["total_sources"], 2126)
        self.assertEqual(len(self.report["sources"]), 2126)
        self.assertEqual(self.report["class_counts"],
                         {DIRECT: 106, ASSUMED: 1987, sc.POINTER: 32, UNREACHED: 1})
        self.assertEqual(self.report["partition_counts"],
                         {"inventory_gap": 962, "inventory_owned": 1164})
        cross = self.report["partition_by_class"]
        self.assertEqual(cross["inventory_gap"][UNREACHED], 1)
        self.assertEqual(cross["inventory_gap"][sc.POINTER], 32)
        self.assertNotIn(UNREACHED, cross["inventory_owned"])
        self.assertEqual(sum(sum(v.values()) for v in cross.values()), 2126)

    def test_real_sources_are_unique_and_match_the_existing_partition_tool(self):
        # Cross-check against the earlier tool (#491): same (source, target) set and
        # the same gap/owned split, even though this tool ignores the checkpoints.
        candidates = partition.audit(ELF, INVENTORY, RESULTS)["candidates"]
        self.assertEqual({(c["source"], c["target"]) for c in candidates},
                         {(r["source_addr"], r["target"]) for r in self.report["sources"]})
        previous = {c["source"]: c["classification"] for c in candidates}
        gap = {a for a, k in previous.items() if k == "inventory_gap_unproven"}
        self.assertEqual({a for a, r in self.rows.items()
                          if r["inventory_partition"] == "inventory_gap"}, gap)
        self.assertEqual(len(self.rows), 2126)

    def test_report_does_not_depend_on_the_mutable_checkpoints(self):
        self.assertNotIn("checkpoints", inspect.signature(sc.build_report).parameters)
        self.assertEqual(sc.POINTER_PROOF.name, "B01_POINTER_TABLE_EDGES_731.json")
        with tempfile.TemporaryDirectory() as tmp:
            edited = Path(tmp) / sc.POINTER_PROOF.name
            edited.write_bytes(sc.POINTER_PROOF.read_bytes() + b" ")
            with self.assertRaisesRegex(sc.ClassificationError, "SHA-256 mismatch"):
                sc.pointer_witnesses(edited)

    def test_pointer_dispatch_pairs_have_separate_provenance_and_local_cfg(self):
        proofs = sc.pointer_witnesses()
        ehabi_report = json.loads((RESULTS / "B01_GAP_EXIDX_OWNERS.json").read_text())
        ehabi = {r["source_addr"]: r for r in ehabi_report["sources"]}
        self.assertEqual({(r["source_addr"], r["target"]) for r in self.rows.values()
                          if r["classification"] == sc.POINTER}, set(proofs))
        for (addr, _), witness in proofs.items():
            self.assertEqual(self.rows[addr]["pointer_dispatch_731"], witness)
            self.assertEqual(ehabi[addr]["witness_entry"], witness["function"])
            self.assertIn(ehabi[addr]["classification"], (
                "exidx_owner_reached_direct_cfg", "exidx_owner_reached_assuming_call_return"))
        self.assertEqual([a for a, r in self.rows.items() if r["classification"] == UNREACHED],
                         ["002ca89c"])

    def test_hidden_root_dispatch_uses_original_elf_relocations(self):
        from b01_vtable_group_731 import collect_r_arm_relative

        with ELF.open("rb") as stream:
            elf = ELFFile(stream)
            relocs = collect_r_arm_relative(elf, stream)
            self.assertEqual(relocs[0x345f18], 0x344920)
            self.assertEqual(relocs[0x344920], 0x343180)
            self.assertEqual(relocs[0x34318c], 0x8eb34)
            text = elf.get_section_by_name(".text")
            start = 0x845b0 - text["sh_addr"]
            ins = next(md().disasm(text.data()[start:start + 4], 0x845b0))
            self.assertEqual((ins.mnemonic, ins.op_str), ("blx", "r3"))
        counts = {}
        for w in sc.pointer_witnesses().values():
            counts[w["dispatch_site"]] = counts.get(w["dispatch_site"], 0) + 1
        self.assertEqual(counts, {"0009ce64": 4, "000845b0": 16,
                                  "0008e744": 4, "0008ea78": 8})

    def test_every_opcode_matches_the_elf_bytes(self):  # independent re-read
        with ELF.open("rb") as stream:
            text = ELFFile(stream).get_section_by_name(".text")
            base, data = text["sh_addr"], text.data()
        for addr, row in self.rows.items():
            off = int(addr, 16) - base
            self.assertEqual(data[off:off + 4].hex(), row["opcode_hex"], addr)

    def test_witnesses_are_declared_entries_and_flags_are_conservative(self):
        entries = {f"{e['start']:08x}" for e in baseline.get_entries(INVENTORY)
                   if e["start"] % 2 == 0}
        for row in self.rows.values():
            self.assertEqual(row["original_elf_sha256"], baseline.PINNED_ELF_SHA)
            self.assertIs(row["runtime_proven"], False)
            if row["classification"] in (DIRECT, ASSUMED, CONFLICT):
                self.assertIn(row["witness_entry"], entries)
            else:
                self.assertIsNone(row["witness_entry"])
        self.assertIs(self.report["assumptions"]["thumb_edges_modeled"], False)
        self.assertIs(self.report["assumptions"]["indirect_edges_resolved"], False)
        self.assertEqual(self.report["confirmed_runtime_callers"], 0)

    def test_indexed_loads_read_got_instead_of_branch_words(self):
        # Start at the original literal load defining Rn. Stop immediately
        # after LDR Rt,[PC,Rn], before dereferencing the unrelocated GOT.
        cases = (  # start, indexed load, index register, GOT slot, CFG class
            (0x2b36dc, 0x2b36e4, 3, 0x346944, DIRECT),
            (0x2b36f0, 0x2b36fc, 3, 0x346948, ASSUMED),
            (0x2b7960, 0x2b7968, 2, 0x3468c4, ASSUMED),
            (0x2c5340, 0x2c5348, 3, 0x346944, DIRECT),
            (0x2c5380, 0x2c5388, 3, 0x346948, DIRECT),
            (0x2c5434, 0x2c543c, 3, 0x346944, DIRECT),
            (0x2c5448, 0x2c5454, 3, 0x346948, ASSUMED),
        )
        with ELF.open("rb") as stream:
            elf = ELFFile(stream)
            sections = [elf.get_section_by_name(name) for name in (".text", ".got")]
            text, got = sections
            base, data = text["sh_addr"], text.data()
            pages = {}
            for section in sections:
                start = section["sh_addr"]
                pages[start] = section.data()
        decoder = md()
        for start, site, reg, slot, klass in cases:
            with self.subTest(site=hex(site)):
                source = site + 8
                row = self.rows[f"{source:08x}"]
                self.assertEqual(row["classification"], klass)
                self.assertIsNone(row["literal_load_site"])
                self.assertEqual(row["mnemonic"], "bl")
                ins = next(decoder.disasm(data[site-base:site-base+4], site))
                self.assertEqual(ins.id, ARM_INS_LDR)
                operand = ins.operands[1]
                self.assertEqual(operand.type, ARM_OP_MEM)
                self.assertEqual(operand.mem.base, ARM_REG_PC)
                self.assertEqual(ins.reg_name(operand.mem.index), f"r{reg}")
                self.assertEqual(operand.mem.disp, 0)
                self.assertTrue(got["sh_addr"] <= slot <= got["sh_addr"] + got["sh_size"] - 4)
                u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
                for addr, raw in pages.items():
                    page = addr & ~4095
                    u.mem_map(page, (addr-page+len(raw)+4095) & ~4095)
                    u.mem_write(addr, raw)
                u.mem_map(0x700000, 4096)
                u.reg_write(UC_ARM_REG_SP, 0x700800)
                reads = []
                u.hook_add(UC_HOOK_MEM_READ, lambda cpu, kind, a, n, v, ctx: reads.append((a, n)))
                u.emu_start(start, site+4, timeout=500000, count=(site-start)//4+1)
                self.assertEqual(u.reg_read(UC_ARM_REG_PC), site+4)
                self.assertEqual(reads[-1], (slot, 4))
                self.assertNotIn((source, 4), reads)

    def test_committed_artifact_matches_regeneration(self):  # A4
        self.assertTrue(ARTIFACT.is_file(), "B01_SOURCE_CLASSIFICATION.json is not committed")
        self.assertEqual(json.loads(ARTIFACT.read_text(encoding="utf-8")), self.report)
        self.assertEqual(ARTIFACT.read_text(encoding="utf-8"), sc.dumps(self.report))

    def test_validator_accepts_the_real_report(self):
        candidates = {(r["source_addr"], r["target"]) for r in self.report["sources"]}
        sc.validate_classification(self.report, candidates=candidates)
        sc.validate_classification(json.loads(ARTIFACT.read_text(encoding="utf-8")))


# ---- validator negatives -----------------------------------------------------

class ValidatorNegativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.good = real_report()
        cls.candidates = {(r["source_addr"], r["target"]) for r in cls.good["sources"]}

    def rejects(self, mutate, message=None, candidates=True):
        report = copy.deepcopy(self.good)
        mutate(report)
        with self.assertRaises(sc.ClassificationError) as ctx:
            sc.validate_classification(
                report, candidates=self.candidates if candidates else None)
        if message:
            self.assertIn(message, str(ctx.exception))

    def row_of(self, report, klass):
        return next(r for r in report["sources"] if r["classification"] == klass)

    def test_missing_row(self):  # A5
        def mutate(r):
            r["sources"].pop()
        self.rejects(mutate, message="total")

    def test_total_change_needs_a_justified_revision(self):  # A5
        def mutate(r):
            r["sources"].pop()
            r["total_sources"] = 2125
        self.rejects(mutate, message="2126")

    def test_duplicate_source(self):  # A5
        def mutate(r):
            r["sources"][1]["source_addr"] = r["sources"][0]["source_addr"]
        self.rejects(mutate, message="duplicate")

    def test_extra_or_missing_against_candidates(self):  # A5
        def mutate(r):
            r["sources"][0]["source_addr"] = "00000004"
            r["sources"][0]["target"] = "00000008"
        self.rejects(mutate)

    def test_forged_pointer_dispatch_witness(self):
        self.rejects(lambda r: self.row_of(r, sc.POINTER)["pointer_dispatch_731"].update(
            dispatch_site="00000000"), message="invalid #731 pointer proof")

    def test_wrong_hashes(self):  # A5
        self.rejects(lambda r: r.update(source_elf_sha256="0" * 64), message="SHA")
        self.rejects(lambda r: r["sources"][5].update(original_elf_sha256="f" * 64),
                     message="SHA")

    def test_unknown_class(self):  # A5
        self.rejects(lambda r: r["sources"][0].update(classification="is_code"),
                     message="classification")

    def test_missing_field(self):  # A5
        def mutate(r):
            del r["sources"][3]["proof_type"]
        self.rejects(mutate, message="proof_type")

    def test_code_row_without_witness(self):  # A5
        def mutate(r):
            self.row_of(r, DIRECT)["witness_entry"] = None
        self.rejects(mutate, message="witness")

    def test_unreached_row_with_witness(self):  # A5
        def mutate(r):
            self.row_of(r, UNREACHED)["witness_entry"] = "00084790"
        self.rejects(mutate, message="witness")

    def test_conflict_row_without_load_site(self):  # A5
        def mutate(r):
            # Keep the invalid-conflict check even with zero real conflicts.
            self.row_of(r, ASSUMED).update(sc.CLASS_RULES[CONFLICT],
                                           classification=CONFLICT, literal_load_site=None)
        self.rejects(mutate, message="literal_load_site")

    def test_needs_review_and_proof_type_must_match_the_class(self):  # A5
        self.rejects(lambda r: self.row_of(r, ASSUMED).update(needs_review=False),
                     message="needs_review")
        self.rejects(lambda r: self.row_of(r, DIRECT).update(needs_review=True),
                     message="needs_review")
        self.rejects(lambda r: self.row_of(r, DIRECT).update(proof_type="x"),
                     message="proof_type")

    def test_runtime_and_global_claims(self):  # A5
        self.rejects(lambda r: r["sources"][0].update(runtime_proven=True),
                     message="runtime_proven")
        self.rejects(lambda r: r.update(B01_done=True))
        self.rejects(lambda r: r.update(semantic_certificates_issued=1))
        self.rejects(lambda r: r.update(confirmed_runtime_callers=1))

    def test_inconsistent_counts(self):  # A5
        self.rejects(lambda r: r["class_counts"].update({DIRECT: 99}), message="count")
        self.rejects(lambda r: r["partition_counts"].update(
            {"inventory_gap": 1}), message="count")
        self.rejects(lambda r: r["partition_by_class"]["inventory_gap"].update(
            {UNREACHED: 2}), message="count")

    def test_bad_address_format(self):  # A5
        self.rejects(lambda r: r["sources"][0].update(source_addr="xyz"), message="address")
        self.rejects(lambda r: r["sources"][0].update(opcode_hex="zz"), message="opcode")

    def test_not_a_dict(self):  # A5
        for bad in (None, [], "x", 3):
            with self.assertRaises(sc.ClassificationError):
                sc.validate_classification(bad)

    def test_a_justified_count_revision_is_the_only_way_to_change_the_total(self):
        report = copy.deepcopy(self.good)
        report["sources"].pop()
        report["total_sources"] = 2125
        counts = {}
        for row in report["sources"]:
            counts[row["classification"]] = counts.get(row["classification"], 0) + 1
        report["class_counts"] = dict(sorted(counts.items()))
        cross = {}
        for row in report["sources"]:
            cell = cross.setdefault(row["inventory_partition"], {})
            cell[row["classification"]] = cell.get(row["classification"], 0) + 1
        report["partition_by_class"] = {k: dict(sorted(v.items())) for k, v in sorted(cross.items())}
        part = {}
        for row in report["sources"]:
            part[row["inventory_partition"]] = part.get(row["inventory_partition"], 0) + 1
        report["partition_counts"] = dict(sorted(part.items()))
        report["count_revision"] = {"expected": 2126, "actual": 2125, "justification": ""}
        with self.assertRaises(sc.ClassificationError):
            sc.validate_classification(report)
        report["count_revision"]["justification"] = "reviewed: one candidate retired"
        sc.validate_classification(report)


# ---- synthetic A32 (harness coverage only) -----------------------------------

def word(value):
    return struct.pack("<I", value)


def b(pc, target, cond=0xE):
    return word((cond << 28) | (0xA << 24) | (((target - (pc + 8)) >> 2) & 0xFFFFFF))


def bl(pc, target, cond=0xE):
    return word((cond << 28) | (0xB << 24) | (((target - (pc + 8)) >> 2) & 0xFFFFFF))


NOP = word(0xE1A00000)          # mov r0, r0
BX_LR = word(0xE12FFF1E)        # bx lr
BXNE_LR = word(0x112FFF1E)      # bxne lr
BLX_R3 = word(0xE12FFF33)       # blx r3
BLXNE_R3 = word(0x112FFF33)     # blxne r3
POP_PC = word(0xE49DF004)       # pop {pc}
LDM_PC = word(0xE8BD8000)       # ldm sp!, {pc}
POPNE_PC = word(0x149DF004)     # popne {pc}
MOV_PC_R3 = word(0xE1A0F003)    # mov pc, r3
LDR_PC_R0 = word(0xE59FF000)    # ldr pc, [pc]
LDR_R0_PC8 = word(0xE59F0008)   # ldr r0, [pc, #8]   (slot = pc + 16)
LDRB_R0_PC8 = word(0xE5DF0008)  # ldrb r0, [pc, #8]


class DescentSyntheticTests(unittest.TestCase):
    LO = 0x1000
    HI = 0x1100

    def descend(self, program, entries=(0x1000,), assume=False, lo=None, hi=None, none_at=()):
        def read_word(pc):
            if pc in none_at:
                return None
            return program.get(pc)

        return sc.descend(read_word, lo or self.LO, hi or self.HI,
                          [{"start": s} for s in entries], md(), assume)

    def test_sequence_stops_at_unconditional_return(self):  # A1
        reached, _ = self.descend({0x1000: NOP, 0x1004: NOP, 0x1008: BX_LR, 0x100C: NOP})
        self.assertEqual(sorted(reached), [0x1000, 0x1004, 0x1008])

    def test_unconditional_branch_is_followed_and_shadows_the_next_word(self):  # A1
        reached, _ = self.descend({0x1000: b(0x1000, 0x1010), 0x1004: NOP,
                                   0x1010: BX_LR})
        self.assertEqual(sorted(reached), [0x1000, 0x1010])

    def test_conditional_branch_follows_both_edges(self):  # A1
        reached, _ = self.descend({0x1000: b(0x1000, 0x1010, cond=0x1), 0x1004: BX_LR,
                                   0x1010: BX_LR})
        self.assertEqual(sorted(reached), [0x1000, 0x1004, 0x1010])

    def test_call_return_is_an_assumption(self):  # A1
        program = {0x1000: bl(0x1000, 0x1020), 0x1004: BX_LR, 0x1020: BX_LR}
        strict, _ = self.descend(program, assume=False)
        assumed, _ = self.descend(program, assume=True)
        self.assertEqual(sorted(strict), [0x1000, 0x1020])
        self.assertEqual(sorted(assumed), [0x1000, 0x1004, 0x1020])
        self.assertLessEqual(set(strict), set(assumed))

    def test_conditional_call_falls_through_even_in_strict_mode(self):  # A1
        reached, _ = self.descend({0x1000: bl(0x1000, 0x1020, cond=0x1), 0x1004: BX_LR,
                                   0x1020: BX_LR})
        self.assertEqual(sorted(reached), [0x1000, 0x1004, 0x1020])

    def test_indirect_call_continues_only_under_the_assumption(self):  # A1
        program = {0x1000: BLX_R3, 0x1004: BX_LR}
        self.assertEqual(sorted(self.descend(program, assume=False)[0]), [0x1000])
        self.assertEqual(sorted(self.descend(program, assume=True)[0]), [0x1000, 0x1004])

    def test_conditional_indirect_call_falls_through_even_in_strict_mode(self):  # A1
        reached, _ = self.descend({0x1000: BLXNE_R3, 0x1004: BX_LR})
        self.assertEqual(sorted(reached), [0x1000, 0x1004])

    def test_unconditional_pc_writes_end_the_path_conditional_ones_do_not(self):  # A1
        for ender in (BX_LR, POP_PC, LDM_PC, MOV_PC_R3, LDR_PC_R0):
            with self.subTest(ender=ender.hex()):
                reached, _ = self.descend({0x1000: ender, 0x1004: BX_LR})
                self.assertEqual(sorted(reached), [0x1000])
        for ender in (BXNE_LR, POPNE_PC):
            with self.subTest(ender=ender.hex()):
                reached, _ = self.descend({0x1000: ender, 0x1004: BX_LR})
                self.assertEqual(sorted(reached), [0x1000, 0x1004])

    def test_pc_relative_word_load_records_the_literal_slot(self):  # A1
        reached, literal = self.descend({0x1000: LDR_R0_PC8, 0x1004: BX_LR})
        self.assertEqual(literal, {0x1010: 0x1000})
        self.assertNotIn(0x1010, reached)

    def test_pc_index_is_not_an_immediate_zero(self):
        for opcode in (0xe79f0000, 0xe71f0003, 0xe79f0103):
            with self.subTest(opcode=hex(opcode)):
                reached, literal = self.descend({0x1000: word(opcode), 0x1004: BX_LR})
                self.assertIn(0x1004, reached)
                self.assertEqual(literal, {})

    def test_real_zero_displacement_can_still_conflict(self):
        program = {0x1000: word(0xe59f0000), 0x1004: NOP, 0x1008: BX_LR}
        reached, literal = self.descend(program)
        self.assertEqual(literal, {0x1008: 0x1000})
        self.assertEqual(sc.classify_source(0x1008, reached, reached, literal)[0], CONFLICT)

    def test_byte_loads_are_not_word_literals(self):  # A1
        _, literal = self.descend({0x1000: LDRB_R0_PC8, 0x1004: BX_LR})
        self.assertEqual(literal, {})

    def test_guarded_branch_table_slots_are_followed(self):  # A1, #489 (34 owned unreached)
        # cmp r3, #2 ; addls pc, pc, r3, lsl #2 ; b default ; b case0 ; b case1 ; b case2
        cmp_r3_2 = word(0xe3500000 | (3 << 16) | 2)
        addls_pc_r3 = word(0x908ff100 | 3)
        program = {
            0x1000: cmp_r3_2,
            0x1004: addls_pc_r3,
            0x1008: b(0x1008, 0x1030),   # default case (index > 2, condition fails)
            0x100C: b(0x100C, 0x1020),   # slot 0
            0x1010: b(0x1010, 0x1024),   # slot 1
            0x1014: b(0x1014, 0x1028),   # slot 2
            0x1020: BX_LR,
            0x1024: BX_LR,
            0x1028: BX_LR,
            0x1030: BX_LR,
        }
        reached, _ = self.descend(program)
        for case in (0x1008, 0x100C, 0x1010, 0x1014, 0x1020, 0x1024, 0x1028, 0x1030):
            self.assertIn(case, reached, hex(case))

    def test_guarded_branch_table_requires_the_exact_preceding_compare(self):  # A1
        # Same ADDLS, but the previous word is not "cmp r3, #imm": no table assumed,
        # only the unconditional fallthrough (pc+4) is taken.
        addls_pc_r3 = word(0x908ff100 | 3)
        program = {0x1000: NOP, 0x1004: addls_pc_r3, 0x1008: BX_LR,
                   0x100C: BX_LR, 0x1010: BX_LR, 0x1014: BX_LR}
        reached, _ = self.descend(program)
        self.assertEqual(sorted(reached), [0x1000, 0x1004, 0x1008])

    def test_thumb_and_out_of_range_entries_are_ignored(self):  # A1
        reached, _ = self.descend({0x1001: BX_LR, 0x0F00: BX_LR, 0x1000: BX_LR},
                                  entries=(0x1001, 0x0F00))
        self.assertEqual(reached, {})

    def test_edges_leaving_text_are_not_followed(self):  # A1
        reached, _ = self.descend({0x1000: b(0x1000, 0x2000), 0x2000: BX_LR})
        self.assertEqual(sorted(reached), [0x1000])

    def test_unreadable_word_stops_quietly(self):  # A1
        reached, _ = self.descend({0x1000: NOP, 0x1004: NOP}, none_at=(0x1004,))
        self.assertEqual(sorted(reached), [0x1000])

    def test_witness_records_root_entry_and_predecessor(self):  # A1
        reached, _ = self.descend({0x1000: b(0x1000, 0x1010), 0x1010: NOP, 0x1014: BX_LR})
        self.assertEqual(reached[0x1000], (0x1000, None))
        self.assertEqual(reached[0x1010], (0x1000, 0x1000))
        self.assertEqual(reached[0x1014], (0x1000, 0x1010))

    def test_result_does_not_depend_on_entry_order(self):  # A1
        program = {0x1000: b(0x1000, 0x1040), 0x1020: b(0x1020, 0x1040), 0x1040: BX_LR}
        one = self.descend(program, entries=(0x1000, 0x1020))
        two = self.descend(program, entries=(0x1020, 0x1000))
        self.assertEqual(one, two)


class ClassifyRulesTests(unittest.TestCase):
    def classify(self, addr, strict=(), assumed=(), literal=None):
        return sc.classify_source(
            addr, {a: (0x10, None) for a in strict}, {a: (0x10, None) for a in assumed},
            literal or {})

    def test_precedence_and_outputs(self):  # A2
        self.assertEqual(self.classify(4, strict=[4], assumed=[4])[0], DIRECT)
        self.assertEqual(self.classify(4, assumed=[4])[0], ASSUMED)
        self.assertEqual(self.classify(4, literal={4: 0x20})[0], LITERAL)
        self.assertEqual(self.classify(4, assumed=[4], literal={4: 0x20})[0], CONFLICT)
        self.assertEqual(self.classify(4, strict=[4], assumed=[4], literal={4: 0x20})[0], CONFLICT)
        self.assertEqual(self.classify(4)[0], UNREACHED)

    def test_proof_type_unknown_edge_and_review_per_class(self):  # A2
        cases = {DIRECT: (False, None), ASSUMED: (True, "call_return_assumed"),
                 LITERAL: (False, None),
                 CONFLICT: (True, "code_or_data_interpretation_unresolved"),
                 UNREACHED: (True, "indirect_thumb_or_data_unresolved"),
                 sc.POINTER: (True, "bounded_dispatch_valid_indices_and_call_return")}
        for klass, (review, unknown) in cases.items():
            self.assertEqual(sc.CLASS_RULES[klass]["needs_review"], review)
            self.assertEqual(sc.CLASS_RULES[klass]["unknown_edge"], unknown)
            self.assertTrue(sc.CLASS_RULES[klass]["proof_type"])
        self.assertEqual(len({v["proof_type"] for v in sc.CLASS_RULES.values()}), len(cases))


if __name__ == "__main__":
    unittest.main()
