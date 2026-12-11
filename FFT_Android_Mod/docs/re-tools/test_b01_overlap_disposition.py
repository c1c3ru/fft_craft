#!/usr/bin/env python3
"""Tests for the B01 overlap disposition (issue #478).

Three kinds of evidence, kept apart on purpose:
  * RealElfTests        - facts about the pinned original ELF (real bytes);
  * ValidatorNegativeTests - mutations of the real report must be rejected;
  * ClassifierSyntheticTests - hand-assembled A32 exercising the classifier
    logic (harness coverage only, NOT evidence about the original ELF).
"""
import copy
import json
import struct
import unittest
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM

import b01_inventory_audit as audit
import b01_overlap_disposition as disp
import b01_overlap_elf_evidence as baseline

ROOT = Path(__file__).resolve().parents[2]
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"
INVENTORY = ROOT / "docs/RE_FUNCTION_INVENTORY.csv"
ARTIFACT = ROOT / "docs/re-results/B01_OVERLAP_DISPOSITION.json"

FALL = "internal_entrypoint_fallthrough"
TO_START = "internal_entrypoint_branch_to_start"
INTO_BODY = "internal_entrypoint_branch_into_body"

# Pinned from the disassembly of the original ELF (see the spec, section 2).
# pair -> (classification, branch target or None)
EXPECTED = {
    ("002ca8a0", "002ca8a4"): (FALL, None),
    ("002cabdc", "002cabf0"): (INTO_BODY, "002cac0c"),
    ("002cb0c0", "002cb0c8"): (INTO_BODY, "002cb0d4"),
    ("002cb0c0", "002cb0d0"): (INTO_BODY, "002cb0d4"),
    ("002cb0c8", "002cb0d0"): (INTO_BODY, "002cb0d4"),
    ("002cb158", "002cb174"): (TO_START, "002cb174"),
    ("002cb2e8", "002cb2f0"): (INTO_BODY, "002cb2f4"),
    ("002cb2e8", "002cb2f4"): (TO_START, "002cb2f4"),
    ("002cb2f0", "002cb2f4"): (FALL, None),
    ("002cb484", "002cb48c"): (INTO_BODY, "002cb494"),
    ("002cb4ac", "002cb4bc"): (INTO_BODY, "002cb4d4"),
    ("002cb830", "002cb838"): (INTO_BODY, "002cb844"),
    ("002cb830", "002cb840"): (INTO_BODY, "002cb844"),
    ("002cb838", "002cb840"): (INTO_BODY, "002cb844"),
    ("002cb8a4", "002cb8b4"): (TO_START, "002cb8b4"),
}


class RealElfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = disp.build_report(ELF, INVENTORY)

    def pair(self, first, second):
        found = [p for p in self.report["pairs"]
                 if (p["first"], p["second"]) == (first, second)]
        self.assertEqual(len(found), 1)
        return found[0]

    def test_real_pairs_match_pinned_classification(self):  # A1
        self.assertEqual(self.report["pair_count"], 15)
        self.assertEqual(self.report["group_count"], 9)
        got = {(p["first"], p["second"]): (p["classification"], p["transfer_target"])
               for p in self.report["pairs"]}
        self.assertEqual(got, EXPECTED)
        self.assertEqual(self.report["class_counts"],
                         {FALL: 2, TO_START: 3, INTO_BODY: 10})
        self.assertEqual(self.report["unresolved_pairs"], 0)
        for p in self.report["pairs"]:
            self.assertEqual(p["source_elf_sha256"], baseline.PINNED_ELF_SHA)
            self.assertFalse(p["needs_review"])
            for flag in ("treated_as_complete_function",
                         "semantic_equivalence_proven", "reachability_proven"):
                self.assertIs(p[flag], False)

    def test_real_witness_bytes(self):  # A2
        gt = self.pair("002cb0c0", "002cb0c8")
        self.assertEqual([(i["address"], i["bytes"]) for i in gt["prefix"]],
                         [("002cb0c0", "00c0e0e3"), ("002cb0c4", "020000ea")])
        self.assertEqual(gt["transfer"]["at"], "002cb0c4")
        fall = self.pair("002ca8a0", "002ca8a4")
        self.assertEqual([(i["mnemonic"], i["operands"]) for i in fall["prefix"]],
                         [("eor", "r3, r3, #0x80000000")])
        self.assertIsNone(fall["transfer"])
        # conditional early return is recorded as a side exit, not as the end
        fu = self.pair("002cabdc", "002cabf0")
        self.assertEqual([e["kind"] for e in fu["side_exits"]], ["conditional_bx"])

    def test_real_byte_accounting(self):  # A3
        # Independent of the new tool: recompute from the inventory auditor.
        stats, entries = audit.canonicalize(audit.csv_rows(INVENTORY))
        in_pairs = {a for p in stats["overlap_pairs"] for a in (p["first"], p["second"])}
        relevant = [e for e in entries if e["address"] in in_pairs]
        expected_sum = sum(e["size"] for e in relevant)
        merged = []
        for e in sorted(relevant, key=lambda x: x["start"]):
            end = e["start"] + e["size"]
            if merged and e["start"] <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([e["start"], end])
        expected_union = sum(b - a for a, b in merged)
        acc = self.report["byte_accounting"]
        self.assertEqual(acc["declared_sum_bytes"], expected_sum)
        self.assertEqual(acc["declared_union_bytes"], expected_union)
        self.assertEqual(acc["double_counted_bytes"], expected_sum - expected_union)
        self.assertGreater(acc["double_counted_bytes"], 0)
        self.assertLessEqual(acc["static_decoded_from_entries_bytes"], expected_union)
        self.assertEqual(acc["unreached_declared_bytes"],
                         expected_union - acc["static_decoded_from_entries_bytes"])
        self.assertEqual(sum(g["declared_union_bytes"] for g in self.report["groups"]),
                         expected_union)
        self.assertEqual(sum(g["declared_sum_bytes"] for g in self.report["groups"]),
                         expected_sum)
        self.assertEqual(len(self.report["groups"]), 9)

    def test_committed_artifact_matches_regeneration(self):  # A4
        self.assertTrue(ARTIFACT.is_file(), "B01_OVERLAP_DISPOSITION.json is not committed")
        committed = json.loads(ARTIFACT.read_text(encoding="utf-8"))
        self.assertEqual(committed, self.report)
        self.assertEqual(ARTIFACT.read_text(encoding="utf-8"), disp.dumps(self.report))

    def test_validator_accepts_the_real_report(self):
        entries = baseline.get_entries(INVENTORY)
        disp.validate_disposition(self.report, entries=entries,
                                  inventory_sha256=baseline.sha256(INVENTORY))
        disp.validate_disposition(json.loads(ARTIFACT.read_text(encoding="utf-8")),
                                  entries=entries)

    def test_no_semantic_or_completion_claims(self):
        self.assertEqual(self.report["semantic_certificates_issued"], 0)
        self.assertIs(self.report["B01_done"], False)
        self.assertIs(self.report["runtime_reachability_proven"], False)


class ValidatorNegativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.good = disp.build_report(ELF, INVENTORY)
        cls.entries = baseline.get_entries(INVENTORY)

    def rejects(self, mutate, entries=True, message=None):
        report = copy.deepcopy(self.good)
        mutate(report)
        with self.assertRaises(disp.DispositionError) as ctx:
            disp.validate_disposition(report, entries=self.entries if entries else None)
        if message:
            self.assertIn(message, str(ctx.exception))

    def test_missing_pair(self):  # A5
        def mutate(r):
            r["pairs"].pop()
            r["pair_count"] = 14
        self.rejects(mutate, message="pair")

    def test_missing_pair_without_inventory(self):  # A5
        def mutate(r):
            r["pairs"].pop()
            r["pair_count"] = 14
        self.rejects(mutate, entries=False)

    def test_duplicate_pair(self):  # A5
        def mutate(r):
            r["pairs"][1] = copy.deepcopy(r["pairs"][0])
        self.rejects(mutate, message="duplicate")

    def test_extra_pair(self):  # A5
        def mutate(r):
            extra = copy.deepcopy(r["pairs"][0])
            extra["second"] = "002ca8ff"
            r["pairs"].append(extra)
            r["pair_count"] = 16
        self.rejects(mutate)

    def test_pair_not_an_overlap_of_the_inventory(self):  # A5
        def mutate(r):
            r["pairs"][0]["first"], r["pairs"][0]["second"] = "00000010", "00000020"
        self.rejects(mutate)

    def test_wrong_global_sha(self):  # A5
        self.rejects(lambda r: r.update(source_elf_sha256="0" * 64), message="SHA")

    def test_wrong_pair_sha(self):  # A5
        def mutate(r):
            r["pairs"][3]["source_elf_sha256"] = "f" * 64
        self.rejects(mutate, message="SHA")

    def test_wrong_inventory_hash(self):  # A5
        with self.assertRaises(disp.DispositionError):
            disp.validate_disposition(self.good, entries=self.entries,
                                      inventory_sha256="1" * 64)

    def test_unknown_class(self):  # A5
        def mutate(r):
            r["pairs"][0]["classification"] = "intentional_alias"
        self.rejects(mutate, message="classification")

    def test_unresolved_without_review(self):  # A5
        def mutate(r):
            r["pairs"][0]["classification"] = "unresolved"
            r["pairs"][0]["needs_review"] = False
        self.rejects(mutate, message="needs_review")

    def test_missing_field(self):  # A5
        def mutate(r):
            del r["pairs"][5]["evidence"]
        self.rejects(mutate, message="evidence")

    def test_forbidden_claims(self):  # A5
        for field in ("treated_as_complete_function", "semantic_equivalence_proven",
                      "reachability_proven"):
            with self.subTest(field=field):
                self.rejects(lambda r, f=field: r["pairs"][2].__setitem__(f, True),
                             message=field)

    def test_global_forbidden_claims(self):  # A5
        self.rejects(lambda r: r.update(B01_done=True))
        self.rejects(lambda r: r.update(semantic_certificates_issued=1))
        self.rejects(lambda r: r.update(runtime_reachability_proven=True))

    def test_inconsistent_counts(self):  # A5
        self.rejects(lambda r: r.update(pair_count=16), message="count")
        self.rejects(lambda r: r.update(group_count=8), message="count")
        self.rejects(lambda r: r.update(unresolved_pairs=1), message="count")
        self.rejects(lambda r: r["class_counts"].update({FALL: 3}), message="count")

    def test_inconsistent_byte_accounting(self):  # A5
        self.rejects(lambda r: r["byte_accounting"].update(declared_union_bytes=1),
                     message="byte")
        self.rejects(lambda r: r["byte_accounting"].update(double_counted_bytes=0),
                     message="byte")
        self.rejects(lambda r: r["byte_accounting"].update(
            static_decoded_from_entries_bytes=10 ** 9), message="byte")

    def test_not_a_dict(self):  # A5
        for bad in (None, [], "x", 3):
            with self.assertRaises(disp.DispositionError):
                disp.validate_disposition(bad)


# ---- synthetic A32 (harness coverage only) ---------------------------------

def word(value):
    return struct.pack("<I", value)


def b(pc, target, cond=0xE):
    offset = ((target - (pc + 8)) >> 2) & 0xFFFFFF
    return word((cond << 28) | (0xA << 24) | offset)


def bl(pc, target):
    offset = ((target - (pc + 8)) >> 2) & 0xFFFFFF
    return word((0xE << 28) | (0xB << 24) | offset)


NOP = word(0xE1A00000)          # mov r0, r0
BX_LR = word(0xE12FFF1E)        # bx lr
BXEQ_LR = word(0x012FFF1E)      # bxeq lr
POP_PC = word(0xE49DF004)       # pop {pc}
LDM_PC = word(0xE8BD8000)       # ldm sp!, {pc} (stack return, LDM form)
POP_R4_PC = word(0xE8BD8010)    # pop {r4, pc}
MOV_PC_R3 = word(0xE1A0F003)    # mov pc, r3


class ClassifierSyntheticTests(unittest.TestCase):
    BASE = 0x1000

    def run_case(self, program, second_at, end=None, size_after=16, unmapped=()):
        """program: list of 4-byte words laid out from BASE."""
        memory = {}
        for i, blob in enumerate(program):
            memory[self.BASE + 4 * i] = blob
        first = {"start": self.BASE, "size": 4 * len(program) + size_after}
        first["end"] = first["start"] + first["size"]
        second = {"start": second_at, "size": first["end"] - second_at}
        second["end"] = first["end"]

        def read_word(pc):
            if pc in unmapped:
                return None
            return memory.get(pc, NOP)

        md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        md.detail = True
        return disp.classify_pair(read_word, first, second, md)

    def test_fallthrough(self):  # A6
        result = self.run_case([NOP, NOP], self.BASE + 8)
        self.assertEqual(result["classification"], FALL)
        self.assertIsNone(result["transfer"])
        self.assertEqual(len(result["prefix"]), 2)

    def test_branch_to_start(self):  # A6
        second = self.BASE + 8
        result = self.run_case([NOP, b(self.BASE + 4, second)], second)
        self.assertEqual(result["classification"], TO_START)
        self.assertEqual(result["transfer_target"], f"{second:08x}")

    def test_branch_into_body(self):  # A6
        second = self.BASE + 8
        result = self.run_case([NOP, b(self.BASE + 4, second + 8)], second)
        self.assertEqual(result["classification"], INTO_BODY)

    def test_conditional_side_exit_does_not_end_the_path(self):  # A6
        second = self.BASE + 12
        result = self.run_case(
            [BXEQ_LR, b(self.BASE + 4, self.BASE + 64, cond=0x0), NOP], second)
        self.assertEqual(result["classification"], FALL)
        self.assertEqual([e["kind"] for e in result["side_exits"]],
                         ["conditional_bx", "conditional_branch"])

    def test_unresolved_reasons(self):  # A6
        second = self.BASE + 8
        # (program, extra run_case kwargs, expected unresolved_reason)
        cases = {
            "bx lr": ([NOP, BX_LR], {}, "unconditional_bx"),
            "pop {pc}": ([NOP, POP_PC], {}, "stack_return"),
            "ldm sp!, {pc}": ([NOP, LDM_PC], {}, "stack_return"),
            "pop {r4, pc}": ([NOP, POP_R4_PC], {}, "stack_return"),
            "mov pc, r3": ([NOP, MOV_PC_R3], {}, "indirect_pc_write"),
            "bl": ([NOP, bl(self.BASE + 4, self.BASE + 100)], {}, "unconditional_call"),
            "branch back to entry": ([NOP, b(self.BASE + 4, self.BASE)], {},
                                     "backward_branch_in_prefix"),
            "branch far outside": ([NOP, b(self.BASE + 4, self.BASE + 400)], {},
                                   "branch_leaves_shared_body"),
            "unmapped word": ([NOP, NOP], {"unmapped": (self.BASE + 4,)},
                              "unmapped_or_undecodable"),
        }
        for label, (program, extra, reason) in cases.items():
            with self.subTest(case=label):
                result = self.run_case(program, second, **extra)
                self.assertEqual(result["classification"], "unresolved")
                self.assertEqual(result["unresolved_reason"], reason)
                self.assertTrue(result["needs_review"])

    def test_unaligned_entry_is_unresolved(self):  # A6
        first = {"start": self.BASE + 2, "size": 32, "end": self.BASE + 34}
        second = {"start": self.BASE + 10, "size": 24, "end": self.BASE + 34}
        md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        md.detail = True
        result = disp.classify_pair(lambda pc: NOP, first, second, md)
        self.assertEqual(result["unresolved_reason"], "unaligned_entry")

    def test_non_co_terminal_pair_is_rejected(self):  # A6
        first = {"start": self.BASE, "size": 32, "end": self.BASE + 32}
        second = {"start": self.BASE + 8, "size": 8, "end": self.BASE + 16}
        md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        md.detail = True
        with self.assertRaises(disp.DispositionError):
            disp.classify_pair(lambda pc: NOP, first, second, md)

    def test_prefix_step_budget(self):  # A6
        second = self.BASE + 4 * (disp.MAX_PREFIX_SLOTS + 8)
        first = {"start": self.BASE, "size": second - self.BASE + 16}
        first["end"] = first["start"] + first["size"]
        sec = {"start": second, "size": 16, "end": first["end"]}
        md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        md.detail = True
        result = disp.classify_pair(lambda pc: NOP, first, sec, md)
        self.assertEqual(result["unresolved_reason"], "prefix_step_budget_exceeded")


if __name__ == "__main__":
    unittest.main()
