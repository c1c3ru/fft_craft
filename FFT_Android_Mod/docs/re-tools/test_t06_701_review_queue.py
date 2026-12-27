"""T06.701 / issue #701: verify the 16-checkpoint review-queue classifier."""
import json
import struct
import tempfile
import unittest
from pathlib import Path

import t06_701_review_queue as m

ROOT = Path(__file__).resolve().parents[2]
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"
DOCS = ROOT / "docs"

EXPECTED_DECISIONS = {
    0x2c9b11: "thumb_literal_pool_tail_verified",
    0x27fe84: "literal_pool_proven_stack_chk_fail_tail",
    0x2b3464: "literal_pool_proven_stack_chk_fail_tail",
    0x2cb0c0: "sibling_overlap_proven",
    0x2cb4ac: "sibling_overlap_proven",
    0x2cabdc: "sibling_overlap_proven",
    0x2c9a25: "thumb_decodable_code_no_entry_edge",
    0x2c9115: "thumb_structurally_complete_policy_blocked",
    0x2c9121: "thumb_structurally_complete_policy_blocked",
    0x2cb830: "sibling_overlap_proven",
    0x2cb484: "sibling_overlap_proven",
    0xab4b0: "literal_pool_proven_stack_chk_fail_tail",
    0x2ca215: "thumb_literal_pool_tail_verified",
    0x2ca125: "thumb_literal_pool_tail_verified",
    0x2c99b5: "thumb_literal_pool_tail_verified",
    0x2ca195: "thumb_literal_pool_tail_verified",
}


def thumb_bytes(*halfwords):
    return b"".join(struct.pack("<H", h) for h in halfwords)


class WalkThumbTests(unittest.TestCase):
    def test_walk_follows_branch_target_and_stops_at_pop_pc(self):
        # push {r3,lr}; beq +2; bl; pop {r3,pc}; <gap: 2 pad + pool word>
        data = thumb_bytes(0xb508, 0xd001, 0xf000, 0xf800, 0xbd08,
                           0x46c0, 0x0000, 0x0000)
        visited = m.walk_thumb_cfg(data, 0x1000)
        self.assertEqual(sorted(visited), [0x1000, 0x1002, 0x1004, 0x1008])
        code = set()
        for a, i in visited.items():
            code.update(range(a, a + i.size))
        gap = sorted(set(range(0x1000, 0x1010)) - code)
        self.assertEqual(gap, [0x100a, 0x100b, 0x100c, 0x100d, 0x100e, 0x100f])

    def test_ldr_literal_target_uses_thumb_pc_base(self):
        # ldr r1, [pc, #0x18] at 0x1000 -> ((0x1000+4) & ~3) + 0x18 = 0x101c
        data = thumb_bytes(0x4906, 0xbd08)
        visited = m.walk_thumb_cfg(data, 0x1000)
        refs = m.thumb_ldr_literal_targets(visited)
        self.assertEqual(refs, {0x101c: [0x1000]})


class SiblingSyntheticTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.results = Path(self.tmp.name)
        # .text base 0x1000: owner at 0x1000 (8 bytes), sibling at 0x1008.
        # sibling bytes: orrs r2, r0, r1 (0xe1902001); bxeq lr (0x012fff1e)
        self.text = bytes(8) + struct.pack("<II", 0xe1902001, 0x012fff1e)
        self.base = 0x1000
        owner = {"address": "00001000", "binary_sha256": m.ELF_SHA256,
                 "structural_v3": {"status": "needs_review",
                                   "reason": "unexplained_code_slots",
                                   "unexplained_slots": ["0x1008"]}}
        sibling = {"address": "00001008", "binary_sha256": m.ELF_SHA256,
                   "status": "auto_structural"}
        (self.results / "00001000.json").write_text(json.dumps(owner))
        (self.results / "00001008.json").write_text(json.dumps(sibling))
        self.symbols = [(0x1000, 8, "owner"), (0x1008, 8, "sibling")]

    def test_sibling_covering_all_slots_is_proven(self):
        record = json.loads((self.results / "00001000.json").read_text())
        decision, evidence = m.classify_sibling(
            record, self.symbols, self.results, self.text, self.base)
        self.assertEqual(decision, "sibling_overlap_proven")
        self.assertEqual(evidence["sibling"], "sibling")
        self.assertEqual(evidence["slot_instructions"],
                         {"0x1008": "orrs r2, r0, r1"})

    def test_sibling_not_auto_structural_is_unresolved(self):
        sibling = {"address": "00001008", "binary_sha256": m.ELF_SHA256,
                   "status": "needs_review"}
        (self.results / "00001008.json").write_text(json.dumps(sibling))
        record = json.loads((self.results / "00001000.json").read_text())
        decision, _ = m.classify_sibling(
            record, self.symbols, self.results, self.text, self.base)
        self.assertEqual(decision, "unresolved")

    def test_no_symbol_at_first_slot_is_unresolved(self):
        record = json.loads((self.results / "00001000.json").read_text())
        decision, _ = m.classify_sibling(
            record, [(0x1000, 16, "owner")], self.results, self.text, self.base)
        self.assertEqual(decision, "unresolved")

    def test_sibling_range_not_covering_every_slot_is_unresolved(self):
        owner = {"address": "00001000", "binary_sha256": m.ELF_SHA256,
                 "structural_v3": {"status": "needs_review",
                                   "reason": "unexplained_code_slots",
                                   "unexplained_slots": ["0x1008", "0x1010"]}}
        (self.results / "00001000.json").write_text(json.dumps(owner))
        decision, _ = m.classify_sibling(
            owner, self.symbols, self.results, self.text, self.base)
        self.assertEqual(decision, "unresolved")


class ConflictSyntheticTests(unittest.TestCase):
    def test_branch_target_into_pool_is_unresolved(self):
        # 0x1000: ldr r0, [pc, #0x10]  -> pool word 0x1018
        # 0x1004: b 0x1018 (branch target lands in the pool)
        # 0x1018: pool word 0x00000000 (plus 4 trailing bytes so the word
        # is inside [start, end-4] as pc_relative_literals requires)
        data = struct.pack("<II", 0xe59f0010, 0xea000003) + bytes(12) \
            + struct.pack("<II", 0, 0)
        record = {"address": "00001000", "size": len(data),
                  "binary_sha256": m.ELF_SHA256}
        # classify_conflict needs an ELF for PLT resolution, but the
        # branch-into-pool check runs before any ELF use that matters:
        # pass None and expect the pool check to fail first.
        decision, evidence = m.classify_conflict(
            record, data, 0x1000, None)
        self.assertEqual(decision, "unresolved")
        self.assertIn("targets_in_pool", evidence)


class D2SyntheticTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "re-results").mkdir()
        (self.root / "re-tools").mkdir()
        (self.root / "alvos_prioritarios_nucleo.csv").write_text(
            "address,size,mangled,demangled,status,section_ref\n"
            "00001000,16,foo,foo,read_full,\n"
            "00002000,16,bar,bar,read_full,\n", encoding="utf-8")
        (self.root / "re-results" / "REVIEW_QUEUE.csv").write_text(
            "address,name,size,core_priority,coverage_pct,review_reason\n"
            "00001000,foo,16,1,90.0,coverage_below_95\n"
            "00002000,bar,16,1,90.0,coverage_below_95\n", encoding="utf-8")
        (self.root / "re-tools" / "status_geral.py").write_text(
            "for item in open_rows[:6]:\n", encoding="utf-8")
        self.records = {
            0x1000: {"address": "00001000"},
            0x2000: {"address": "00002000"},
        }

    def write_panel(self, rows):
        body = "\n".join(
            "| `%s` | fn | 90.0%% | coverage_below_95 |" % a for a in rows)
        (self.root / "re-results" / "STATUS_GERAL.md").write_text(
            "### Revisão estrutural — fila atual do núcleo\n\n"
            "| Endereço | Função | Cobertura | Motivo |\n"
            "|---|---|---:|---|\n" + body + "\n\n## Pull requests recentes\n",
            encoding="utf-8")

    def test_full_table_is_display_limit_not_divergence(self):
        self.write_panel(["00001000", "00002000"])
        d2 = m.reconcile_d2(self.root / "re-results", self.root, self.records)
        self.assertEqual(d2["verdict"], "display_limit")
        self.assertEqual(d2["core_review_recomputed"], 2)
        self.assertEqual(d2["panel_table_rows"], 2)

    def test_short_table_is_unresolved(self):
        self.write_panel(["00001000"])
        d2 = m.reconcile_d2(self.root / "re-results", self.root, self.records)
        self.assertEqual(d2["verdict"], "unresolved")

    def test_fixed_generator_with_full_table_is_display_limit_fixed(self):
        (self.root / "re-tools" / "status_geral.py").write_text(
            "for item in open_rows:\n", encoding="utf-8")
        self.write_panel(["00001000", "00002000"])
        d2 = m.reconcile_d2(self.root / "re-results", self.root, self.records)
        self.assertEqual(d2["verdict"], "display_limit_fixed")
        self.assertIsNone(d2["generator_display_limit"]["line"])

    def test_fixed_generator_with_stale_panel_is_pending_regen(self):
        # A pending-regen panel only differs from a fixed one when the
        # queue has more than 6 rows: rebuild the fixture with 8.
        addrs = ["0000100%d" % i for i in range(8)]
        (self.root / "alvos_prioritarios_nucleo.csv").write_text(
            "address,size,mangled,demangled,status,section_ref\n"
            + "".join(f"{a},16,f{i},f{i},read_full,\n" for i, a in enumerate(addrs)),
            encoding="utf-8")
        (self.root / "re-results" / "REVIEW_QUEUE.csv").write_text(
            "address,name,size,core_priority,coverage_pct,review_reason\n"
            + "".join(f"{a},f{i},16,1,90.0,coverage_below_95\n"
                      for i, a in enumerate(addrs)), encoding="utf-8")
        (self.root / "re-tools" / "status_geral.py").write_text(
            "for item in open_rows:\n", encoding="utf-8")
        self.write_panel(addrs[:6])
        records = {int(a, 16): {"address": a} for a in addrs}
        d2 = m.reconcile_d2(self.root / "re-results", self.root, records)
        self.assertEqual(d2["verdict"], "display_limit_fixed_pending_panel_regen")


class ApprovedPromotionTests(unittest.TestCase):
    def load(self, marked, status, v3_status=None):
        with tempfile.TemporaryDirectory() as tmp:
            record = {"address": "%08x" % marked, "status": status,
                      "binary_sha256": m.ELF_SHA256,
                      "structural_v3": {"status": v3_status or status}}
            (Path(tmp) / ("%08x.json" % marked)).write_text(
                json.dumps(record), encoding="utf-8")
            return m.load_checkpoint(Path(tmp), marked)

    def test_only_the_three_conflicts_are_approved(self):
        self.assertEqual(
            m.APPROVED_PROMOTIONS,
            {a for a, _name, kind in m.TARGETS if kind == "instruction_conflict"})
        self.assertEqual(len(m.APPROVED_PROMOTIONS), 3)

    def test_each_target_accepts_only_its_expected_status(self):
        for marked, _name, _kind in m.TARGETS:
            good, bad = "needs_review", "auto_structural"
            if marked in m.APPROVED_PROMOTIONS:
                good, bad = bad, good
            with self.subTest(address=hex(marked)):
                self.assertEqual(self.load(marked, good)["status"], good)
                with self.assertRaises(m.ReviewQueueError):
                    self.load(marked, bad)
                with self.assertRaises(m.ReviewQueueError):
                    self.load(marked, bad, v3_status=good)


class RealElfTests(unittest.TestCase):
    def test_build_rejects_wrong_elf_sha(self):
        with self.assertRaises(m.ReviewQueueError):
            m.build(elf_path=Path(__file__), docs_dir=DOCS)

    def test_all_16_decisions_match_expected(self):
        result = m.build(ELF, DOCS)
        self.assertEqual(len(result["decisions"]), 16)
        got = {int(d["address"], 16): d["decision"] for d in result["decisions"]}
        self.assertEqual(got, EXPECTED_DECISIONS)

    def test_d2_is_display_limit_with_9_core_pending(self):
        result = m.build(ELF, DOCS)
        d2 = result["d2"]
        # On the base tree the limit is present (display_limit, 6 rows);
        # once the generator fix is applied the same check reports
        # display_limit_fixed (full table) or
        # display_limit_fixed_pending_panel_regen (fix applied, committed
        # panel not yet regenerated by re-batches.yml). Any reconciles D2.
        self.assertIn(d2["verdict"], (
            "display_limit", "display_limit_fixed",
            "display_limit_fixed_pending_panel_regen"))
        self.assertEqual(d2["core_review_recomputed"], 9)
        self.assertEqual(d2["queue_rows"], 13)
        self.assertEqual(d2["queue_core_priority_1_rows"], 9)
        if d2["verdict"] == "display_limit":
            self.assertEqual(d2["panel_table_rows"], 6)
            self.assertEqual(d2["panel_table_addresses"],
                             ["002c9b11", "002cb0c0", "002cb4ac",
                              "002cabdc", "002c9a25", "002c9115"])
            self.assertEqual(d2["generator_display_limit"]["slice"], "open_rows[:6]")
            self.assertIsNotNone(d2["generator_display_limit"]["line"])
        elif d2["verdict"] == "display_limit_fixed":
            self.assertEqual(d2["panel_table_rows"], 13)
            self.assertIsNone(d2["generator_display_limit"]["line"])
        else:
            self.assertEqual(d2["panel_table_rows"], 6)
            self.assertIsNone(d2["generator_display_limit"]["line"])

    def test_acceptance_flags(self):
        result = m.build(ELF, DOCS)
        self.assertTrue(result["acceptance"]["all_16_classified_not_unresolved"])
        self.assertTrue(result["acceptance"]["only_approved_promotions"])
        self.assertEqual(result["acceptance"]["approved_promotions"],
                         ["0xab4b0", "0x27fe84", "0x2b3464"])
        self.assertTrue(result["acceptance"]["no_gate_changed"])
        self.assertTrue(result["acceptance"]["d2_reconciled"])

    def test_no_decision_promotes_a_checkpoint(self):
        # The classifier only reads: no decision may claim a promotion.
        result = m.build(ELF, DOCS)
        for d in result["decisions"]:
            self.assertNotIn("promot", d["decision"])


if __name__ == "__main__":
    unittest.main()
