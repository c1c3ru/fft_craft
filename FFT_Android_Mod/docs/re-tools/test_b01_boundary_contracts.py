#!/usr/bin/env python3
"""Tests for the B01 boundary contracts (issue #494).

  * RealElfTests            - facts about the pinned ELF, cross-checked by emulating the
                              original bytes (independent of the static model);
  * ValidatorNegativeTests  - mutations of the real report must be rejected;
  * ClassifyBoundarySyntheticTests - plain dictionaries exercising the rules
    (harness coverage only, NOT evidence about the ELF).
"""
import copy
import json
import random
import unittest
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from capstone.arm import ARM_INS_B, ARM_INS_BL
from elftools.elf.elffile import ELFFile

import b01_boundary_contracts as bc
import b01_overlap_elf_evidence as baseline
import b01_stack_discipline as sd

ROOT = Path(__file__).resolve().parents[2]
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"
INVENTORY = ROOT / "docs/RE_FUNCTION_INVENTORY.csv"
ARTIFACT = ROOT / "docs/re-results/B01_BOUNDARY_CONTRACTS.json"

# (from, to, kind) -> (classification, target group end, target is a declared entry, entries)
EXPECTED = {
    ("002cac18", "002ca990", "branch"): (bc.BRANCH_PROVEN, "002cab50", False, ["002cabdc", "002cabf0"]),
    ("002cac4c", "002ca990", "branch"): (bc.BRANCH_PROVEN, "002cab50", False, ["002cabdc", "002cabf0"]),
    ("002cb4a8", "002cb4ec", "branch"): (bc.BRANCH_PROVEN, "002cb538", False, ["002cb484", "002cb48c"]),
    ("002cb178", "002cb0d0", "call"): (bc.CALL_PROVEN, "002cb158", True, ["002cb158", "002cb174"]),
    ("002cb8b8", "002cb840", "call"): (bc.CALL_PROVEN, "002cb8a4", True, ["002cb8a4", "002cb8b4"]),
}

_REPORT = []


def real_report():
    if not _REPORT:
        _REPORT.append(bc.build_report(ELF, INVENTORY))
    return _REPORT[0]


def md():
    d = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    d.detail = True
    return d


class RealElfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = real_report()
        with ELF.open("rb") as stream:
            text = ELFFile(stream).get_section_by_name(".text")
            cls.base, cls.data = int(text["sh_addr"]), text.data()

    def read_word(self, pc):
        off = pc - self.base
        return self.data[off:off + 4] if 0 <= off <= len(self.data) - 4 else None

    def test_stack_return_summary_matches_the_history(self):
        summary = self.report["return_summary"]
        self.assertEqual(summary["pop_pc"], {"occurrences": 28, "unique_sites": 14,
                                             "proven": 28, "unresolved": 0})
        self.assertEqual(summary["bx_lr"], {"occurrences": 52, "unique_sites": 21,
                                            "proven": 52, "unresolved": 0})
        self.assertEqual(len(self.report["entries"]), 21)
        for row in self.report["entries"]:
            self.assertEqual(row["conflicts"], [], row["entry"])

    def test_boundaries_match_the_pinned_table(self):
        got = {(b["from"], b["to"], b["kind"]): (
            b["classification"], b["target_group_end"], b["target_is_declared_entry"],
            [o["entry"] for o in b["occurrences"]]) for b in self.report["boundaries"]}
        self.assertEqual(got, EXPECTED)
        self.assertEqual(self.report["boundary_counts"],
                         {"unique": 5, "occurrences": 10,
                          "by_class": {bc.BRANCH_PROVEN: 3, bc.CALL_PROVEN: 2}})
        for b in self.report["boundaries"]:
            self.assertFalse(b["needs_review"])
            self.assertIs(b["callee_data_effects_proven"], False)
            self.assertIs(b["runtime_reachability_proven"], False)

    def test_boundary_instructions_are_what_the_report_says(self):
        """Independent re-read of the ELF bytes at every boundary source."""
        decoder = md()
        for (src, dst, kind) in EXPECTED:
            ins = next(decoder.disasm(self.read_word(int(src, 16)), int(src, 16)))
            self.assertEqual(ins.id, ARM_INS_BL if kind == "call" else ARM_INS_B, src)
            self.assertEqual(ins.operands[0].imm & 0xFFFFFFFF, int(dst, 16), src)

    def test_the_frame_at_each_branch_equals_the_target_groups_own_frame(self):
        """The frame handed over must equal the one the target group builds itself."""
        decoder = md()
        groups = bc._groups(baseline.get_entries(INVENTORY))
        for b in self.report["boundaries"]:
            if b["kind"] != "branch":
                continue
            end = int(b["target_group_end"], 16)
            lo, starts = groups[end]
            target = int(b["to"], 16)
            own = sd.analyze_entry(self.read_word, [(lo, end)], starts[-1], decoder)
            native_state = own["node_states"][target]
            native = sorted(native_state[2])
            for occurrence in b["occurrences"]:
                self.assertEqual(occurrence["sp"], native_state[0])
                self.assertEqual([tuple(s) for s in occurrence["frame"]], native)

    def test_every_boundary_occurrence_agrees_with_emulation_of_the_original_bytes(self):
        from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
        from unicorn import arm_const as arm
        lo, hi = 0x2CA000, 0x2CC000
        code = bytes(self.data[lo - self.base:hi - self.base])
        sentinel, top = 0x0F000000, 0x40010000
        canaries = {arm.UC_ARM_REG_R4 + i: 0xC0DE0000 + i for i in range(8)}
        special = [0, 1, 0x80000000, 0x7FF00000, 0x7FF80000, 0xFFFFFFFF, 0x3FF00000, 0x000FFFFF]
        failures, crossings = [], {}
        for boundary in self.report["boundaries"]:
            src, dst = int(boundary["from"], 16), int(boundary["to"], 16)
            for occurrence in boundary["occurrences"]:
                entry = int(occurrence["entry"], 16)
                rng = random.Random(entry)
                taken = 0
                for trial in range(80):
                    regs = [rng.choice(special) if rng.random() < 0.5 else rng.getrandbits(32)
                            for _ in range(4)]
                    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
                    uc.mem_map(lo, hi - lo)
                    uc.mem_write(lo, code)
                    uc.mem_map(top - 0x10000, 0x10000)
                    for reg, value in zip((arm.UC_ARM_REG_R0, arm.UC_ARM_REG_R1,
                                           arm.UC_ARM_REG_R2, arm.UC_ARM_REG_R3), regs):
                        uc.reg_write(reg, value)
                    for reg, value in canaries.items():
                        uc.reg_write(reg, value)
                    uc.reg_write(arm.UC_ARM_REG_SP, top - 0x10)
                    uc.reg_write(arm.UC_ARM_REG_LR, sentinel)
                    seq = []
                    uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: seq.append(a))
                    try:
                        uc.emu_start(entry, 0, count=20000)
                        ended = "step_limit"
                    except UcError:
                        ended = "returned" if uc.reg_read(arm.UC_ARM_REG_PC) == sentinel else "fault"
                    if not any(seq[i] == src and seq[i + 1] == dst for i in range(len(seq) - 1)):
                        continue
                    taken += 1
                    problems = [] if ended == "returned" else [ended]
                    if uc.reg_read(arm.UC_ARM_REG_SP) != top - 0x10:
                        problems.append("sp")
                    problems += [f"r{reg - arm.UC_ARM_REG_R4 + 4}" for reg, v in canaries.items()
                                 if uc.reg_read(reg) != v]
                    if problems:
                        failures.append((boundary["from"], occurrence["entry"], trial, problems))
                crossings[(boundary["from"], occurrence["entry"])] = taken
        self.assertEqual(failures, [])
        self.assertEqual(len(crossings), 10)
        self.assertTrue(all(n >= 1 for n in crossings.values()), crossings)   # never vacuous

    def test_committed_artifact_matches_regeneration(self):
        self.assertTrue(ARTIFACT.is_file(), "B01_BOUNDARY_CONTRACTS.json is not committed")
        self.assertEqual(json.loads(ARTIFACT.read_text(encoding="utf-8")), self.report)
        self.assertEqual(ARTIFACT.read_text(encoding="utf-8"), bc.dumps(self.report))

    def test_validator_accepts_the_real_report(self):
        bc.validate_contracts(self.report)
        bc.validate_contracts(json.loads(ARTIFACT.read_text(encoding="utf-8")))

    def test_no_semantic_or_runtime_claims(self):
        self.assertEqual(self.report["semantic_certificates_issued"], 0)
        self.assertEqual(self.report["confirmed_runtime_callers"], 0)
        self.assertIs(self.report["B01_done"], False)
        self.assertIs(self.report["assumptions"]["callee_data_effects_proven"], False)
        self.assertIs(self.report["assumptions"]["indirect_edges_followed"], False)


class ValidatorNegativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.good = real_report()

    def rejects(self, mutate, message=None):
        report = copy.deepcopy(self.good)
        mutate(report)
        with self.assertRaises(bc.ContractError) as ctx:
            bc.validate_contracts(report)
        if message:
            self.assertIn(message, str(ctx.exception))

    def test_not_a_dict(self):
        for bad in (None, [], "x", 3):
            with self.assertRaises(bc.ContractError):
                bc.validate_contracts(bad)

    def test_wrong_sha_and_global_claims(self):
        self.rejects(lambda r: r.update(source_elf_sha256="0" * 64), "SHA")
        self.rejects(lambda r: r.update(B01_done=True))
        self.rejects(lambda r: r.update(semantic_certificates_issued=1))
        self.rejects(lambda r: r.update(confirmed_runtime_callers=1))
        self.rejects(lambda r: r["assumptions"].update(callee_data_effects_proven=True))
        self.rejects(lambda r: r["assumptions"].update(indirect_edges_followed=True))

    def test_entry_set(self):
        self.rejects(lambda r: r["entries"].pop(), "entries")
        def duplicate(r):
            r["entries"][1]["entry"] = r["entries"][0]["entry"]
        self.rejects(duplicate, "duplicate")
        self.rejects(lambda r: r["entries"][0].pop("returns"), "field")

    def test_proven_return_must_carry_its_evidence(self):
        def sp(r):
            next(x for e in r["entries"] for x in e["returns"])["sp_at_return"] = 4
        self.rejects(sp, "without the evidence")
        def token(r):
            next(x for e in r["entries"] for x in e["returns"])["return_slot_token"] = "x"
        self.rejects(token, "without the evidence")
        def saved(r):
            next(x for e in r["entries"] for x in e["returns"])["callee_saved_not_restored"] = ["r4"]
        self.rejects(saved, "without the evidence")

    def test_verdict_must_match_problems(self):
        def mutate(r):
            next(x for e in r["entries"] for x in e["returns"])["problems"] = ["sp_not_balanced"]
        self.rejects(mutate, "verdict inconsistent")
        def unresolved(r):
            next(x for e in r["entries"] for x in e["returns"])["verdict"] = sd.UNRESOLVED
        self.rejects(unresolved, "verdict inconsistent")

    def test_summaries_must_match_the_rows(self):
        self.rejects(lambda r: r["return_summary"]["pop_pc"].update(proven=27), "return_summary")
        self.rejects(lambda r: r["boundary_counts"].update(unique=4), "boundary_counts")

    def test_boundary_rules(self):
        self.rejects(lambda r: r["boundaries"].pop(), "boundaries")
        self.rejects(lambda r: r["boundaries"][0].update(classification="is_safe"), "classification")
        self.rejects(lambda r: r["boundaries"][0].update(needs_review=True), "needs_review")
        self.rejects(lambda r: r["boundaries"][0].update(runtime_reachability_proven=True))
        self.rejects(lambda r: r["boundaries"][0].update(callee_data_effects_proven=True))
        def dup(r):
            r["boundaries"][1] = copy.deepcopy(r["boundaries"][0])
        self.rejects(dup, "duplicate")
        def wrong_kind(r):
            b = next(x for x in r["boundaries"] if x["classification"] == bc.CALL_PROVEN)
            b["kind"] = "branch"
        self.rejects(wrong_kind, "call class")
        def no_evidence(r):
            b = next(x for x in r["boundaries"] if x["classification"] == bc.BRANCH_PROVEN)
            b["evidence"]["every_return_reached_through_the_branch_is_proven"] = False
        self.rejects(no_evidence, "proven epilogue")


class ClassifyBoundarySyntheticTests(unittest.TestCase):
    GROUPS = {0x2000: (0x1000, [0x1000]), 0x4000: (0x3000, [0x3000, 0x3010])}

    def result(self, proven=True, calls=False, unresolved=False, conflicts=False, returns=1):
        return {"returns": [{"site": "00001004", "verdict": sd.PROVEN if proven else sd.UNRESOLVED}
                            for _ in range(returns)],
                "edges": [{"kind": "call"}] if calls else [], "unresolved": [{"x": 1}] if unresolved else [],
                "conflicts": [{"x": 1}] if conflicts else []}

    def classify(self, edge, own=None, extended=None, occurrences=None):
        occurrences = occurrences or [{"entry": "00003000"}]
        return bc.classify_boundary(edge, occurrences, own or {}, self.GROUPS,
                                    {0x1000, 0x3000, 0x3010}, extended or (lambda e, t: self.result()))

    def test_call_cases(self):
        call = {"from": "00003004", "to": "00001000", "kind": "call"}
        self.assertEqual(self.classify(call, own={0x1000: self.result()})[0], bc.CALL_PROVEN)
        for label, own in {"unproven": self.result(proven=False), "makes calls": self.result(calls=True),
                           "no returns": self.result(returns=0), "unresolved": self.result(unresolved=True),
                           "conflict": self.result(conflicts=True)}.items():
            with self.subTest(case=label):
                klass, _evidence, review = self.classify(call, own={0x1000: own})
                self.assertEqual((klass, review), (bc.UNRESOLVED, True))
        undeclared = {"from": "00003004", "to": "00001004", "kind": "call"}     # not an entry
        self.assertEqual(self.classify(undeclared, own={0x1000: self.result()})[0], bc.UNRESOLVED)
        outside = {"from": "00003004", "to": "00009000", "kind": "call"}
        self.assertEqual(self.classify(outside)[0], bc.UNRESOLVED)
        self.assertEqual(self.classify(call, own={})[0], bc.UNRESOLVED)          # callee not analysed

    def test_branch_cases(self):
        branch = {"from": "00003004", "to": "00001008", "kind": "branch"}
        self.assertEqual(self.classify(branch)[0], bc.BRANCH_PROVEN)
        outside = {"from": "00003004", "to": "00009000", "kind": "branch"}
        self.assertEqual(self.classify(outside)[0], bc.UNRESOLVED)
        self.assertEqual(self.classify(branch, extended=lambda e, t: self.result(returns=0))[0],
                         bc.UNRESOLVED)
        self.assertEqual(self.classify(branch, extended=lambda e, t: self.result(proven=False))[0],
                         bc.UNRESOLVED)
        self.assertEqual(self.classify(branch, extended=lambda e, t: self.result(conflicts=True))[0],
                         bc.UNRESOLVED)
        # a return outside the target group does not count as reaching the shared epilogue
        far = lambda e, t: {"returns": [{"site": "00007000", "verdict": sd.PROVEN}],
                            "edges": [], "unresolved": [], "conflicts": []}
        self.assertEqual(self.classify(branch, extended=far)[0], bc.UNRESOLVED)

    def test_every_occurrence_must_be_proven(self):
        branch = {"from": "00003004", "to": "00001008", "kind": "branch"}
        def mixed(entry, target_end):
            return self.result(proven=entry != 0x3010)
        klass = self.classify(branch, extended=mixed,
                              occurrences=[{"entry": "00003000"}, {"entry": "00003010"}])[0]
        self.assertEqual(klass, bc.UNRESOLVED)


if __name__ == "__main__":
    unittest.main()
