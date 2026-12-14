"""#489: EHABI owners of the current unresolved inventory-gap sources without a direct path."""
import copy
import json
import struct
import tempfile
import unittest
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from elftools.elf.elffile import ELFFile

import b01_gap_exidx_owners as gx
import b01_source_classification as sc

ROOT = Path(__file__).resolve().parents[2]
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"
INVENTORY = ROOT / "docs/RE_FUNCTION_INVENTORY.csv"
CLASSIFICATION = ROOT / "docs/re-results/B01_SOURCE_CLASSIFICATION.json"
ARTIFACT = ROOT / "docs/re-results/B01_GAP_EXIDX_OWNERS.json"


def index_row(place, start, word1):
    return struct.pack("<II", (start - place) & 0x7fffffff, word1)


class ExidxSyntheticTests(unittest.TestCase):
    def test_prel31_signed(self):
        self.assertEqual(gx.prel31(0x1000, 0x10), 0x1010)
        self.assertEqual(gx.prel31(0x1000, 0x7ffffff0), 0x0ff0)

    def test_repeated_start_keeps_unwind_row_and_ends_at_next_distinct_start(self):
        base = 0x8000
        data = (index_row(base, 0x100, gx.EXIDX_CANTUNWIND)
                + index_row(base + 8, 0x100, 0x8001b0b0)
                + index_row(base + 16, 0x180, 0x80b0b0b0)
                + index_row(base + 24, 0x200, gx.EXIDX_CANTUNWIND))
        self.assertEqual(gx.exidx_intervals(base, data),
                         [(0x100, 0x180, 0x8001b0b0), (0x180, 0x200, 0x80b0b0b0)])

    def test_rejects_malformed_tables(self):
        base = 0x8000
        with self.assertRaises(gx.GapOwnerError):
            gx.exidx_intervals(base, index_row(base, 0x200, 1) + index_row(base + 8, 0x100, 1))
        with self.assertRaises(gx.GapOwnerError):
            gx.exidx_intervals(base, struct.pack("<II", 0x80000000, 1))
        with self.assertRaises(gx.GapOwnerError):
            gx.exidx_intervals(base, b"\0" * 12)

    def test_unwind_kind(self):
        self.assertEqual(gx.unwind_kind(1), "cantunwind")
        self.assertEqual(gx.unwind_kind(0x8001b0b0), "inline")
        self.assertEqual(gx.unwind_kind(0x00001234), "extab")


class RealElfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = gx.build_report(ELF, INVENTORY, CLASSIFICATION)
        with ELF.open("rb") as stream:
            text = ELFFile(stream).get_section_by_name(".text")
            cls.base, cls.data = text["sh_addr"], text.data()
        cls.md = Cs(CS_ARCH_ARM, CS_MODE_ARM)

    def ins(self, pc):
        offset = pc - self.base
        return next(self.md.disasm(self.data[offset:offset + 4], pc), None)

    def test_counts(self):
        self.assertEqual(self.report["total_sources"], 33)
        self.assertEqual(self.report["class_counts"], {
            gx.CANTUNWIND: 1, gx.ASSUMED: 30, gx.DIRECT: 2})
        gx.validate(self.report, upstream=gx.load_gap(CLASSIFICATION, INVENTORY))

    def test_three_owners_outside_the_inventory_start_with_push_lr(self):
        owners = [o for o in self.report["owners"] if o["accepted"]]
        self.assertEqual([(o["start"], o["sources"]) for o in owners],
                         [("00088d70", 4), ("000890ec", 8), ("0008e634", 20)])
        self.assertEqual(sum(o["sources"] for o in self.report["owners"]), 33)
        for owner in owners:
            self.assertFalse(owner["inventory_overlap"])
            self.assertEqual(owner["unwind"], "inline")
            ins = self.ins(int(owner["start"], 16))
            self.assertEqual(ins.mnemonic, "push")
            self.assertTrue(ins.op_str.endswith("lr}"), owner["start"])

    def test_cantunwind_libgcc_interval_is_not_an_owner(self):
        rejected = [o for o in self.report["owners"] if not o["accepted"]]
        self.assertEqual([(o["start"], o["unwind"], o["inventory_overlap"]) for o in rejected],
                         [("002ca6d4", "cantunwind", True)])
        row = next(r for r in self.report["sources"] if r["classification"] == gx.CANTUNWIND)
        self.assertEqual(row["source_addr"], "002ca89c")

    def test_hidden_entries_follow_literal_words_in_merged_intervals(self):
        hidden = {h["start"]: h for h in self.report["hidden_entries"]}
        self.assertEqual(sorted(hidden), ["0008eb34"])
        self.assertEqual(hidden["0008eb34"]["relative_pointer_sites"], ["0034318c"])
        # Last code word before each pool: an unconditional B (0x8eb20 is a BL to the PLT).
        self.assertEqual(self.ins(0x8eb1c).mnemonic, "b")
        self.assertEqual(self.ins(0x2a8708).mnemonic, "b")
        for pc in (0x8eb28, 0x8eb2c, 0x8eb30, 0x2a8710, 0x2a8714):
            self.assertIsNone(self.ins(pc), hex(pc))
        for entry in hidden:
            self.assertEqual(self.ins(int(entry, 16)).mnemonic, "push")

    def test_every_hidden_entry_witnesses_sources(self):
        used = {r["witness_entry"] for r in self.report["sources"]
                if r["witness_entry_kind"] == "push_lr_inside_merged_interval"}
        self.assertEqual(used, {"0008eb34"})

    def test_committed_artifact_matches_regeneration(self):
        self.assertEqual(ARTIFACT.read_text(encoding="utf-8"), gx.dumps(self.report))

    def test_source_classification_must_match_the_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            stale = Path(tmp) / "classification.json"
            source = json.loads(CLASSIFICATION.read_text(encoding="utf-8"))
            source["inventory_sha256"] = "0" * 64
            stale.write_text(json.dumps(source), encoding="utf-8")
            with self.assertRaisesRegex(gx.GapOwnerError, "inventory SHA-256"):
                gx.build_report(ELF, INVENTORY, stale)
            source["runtime_proven"] = True
            source["confirmed_runtime_callers"] = 1
            stale.write_text(json.dumps(source), encoding="utf-8")
            with self.assertRaisesRegex(gx.GapOwnerError, "Invalid source classification"):
                gx.build_report(ELF, INVENTORY, stale)

    def test_rejects_other_elf(self):
        with self.assertRaises(gx.GapOwnerError):
            gx.build_report(INVENTORY, INVENTORY, CLASSIFICATION)


class ValidatorNegativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.good = json.loads(ARTIFACT.read_text(encoding="utf-8"))
        cls.upstream = gx.load_gap(CLASSIFICATION, INVENTORY)

    def mutated(self, change):
        report = copy.deepcopy(self.good)
        change(report)
        return report

    def assertRejects(self, change):
        with self.assertRaises(gx.GapOwnerError):
            gx.validate(self.mutated(change), upstream=self.upstream)

    def test_accepts_committed(self):
        gx.validate(self.good, upstream=self.upstream)

    def test_rejects_mutations(self):
        def first(r):
            return r["sources"][0]
        self.assertRejects(lambda r: r["sources"].pop())
        self.assertRejects(lambda r: r["sources"].__setitem__(1, r["sources"][0]))
        self.assertRejects(lambda r: first(r).__setitem__("runtime_proven", True))
        self.assertRejects(lambda r: first(r).__setitem__("classification", "called"))
        self.assertRejects(lambda r: first(r).__setitem__("witness_entry", None))
        self.assertRejects(lambda r: first(r).__setitem__("exidx_end", first(r)["source_addr"]))
        self.assertRejects(lambda r: first(r).__setitem__("extra", 1))
        self.assertRejects(lambda r: r["class_counts"].__setitem__(gx.DIRECT, 3))
        self.assertRejects(lambda r: r["owners"][-1].__setitem__("accepted", True))
        self.assertRejects(lambda r: r.__setitem__("B01_done", True))
        self.assertRejects(lambda r: r.__setitem__("semantic_certificates_issued", 1))
        self.assertRejects(lambda r: r.__setitem__("source_elf_sha256", "0" * 64))

    def test_rejects_internally_consistent_subset_and_stale_provenance(self):
        omitted = self.good["sources"][-1]["classification"]

        def subset(report):
            report["sources"].pop()
            report["total_sources"] -= 1
            if report["class_counts"][omitted] == 1:
                del report["class_counts"][omitted]
            else:
                report["class_counts"][omitted] -= 1

        with self.assertRaisesRegex(gx.GapOwnerError, "exact current residual set"):
            gx.validate(self.mutated(subset), upstream=self.upstream)
        for key in ("inventory_sha256", "classification_sha256"):
            with self.subTest(key=key):
                with self.assertRaisesRegex(gx.GapOwnerError, f"{key} mismatch"):
                    gx.validate(self.mutated(lambda r: r.__setitem__(key, "0" * 64)),
                                upstream=self.upstream)

    def test_owned_class_needs_accepted_owner(self):
        def drop_owner(r):
            start = r["sources"][0]["exidx_owner"]
            for owner in r["owners"]:
                if owner["start"] == start:
                    owner["accepted"] = False
        self.assertRejects(drop_owner)


if __name__ == "__main__":
    unittest.main()
