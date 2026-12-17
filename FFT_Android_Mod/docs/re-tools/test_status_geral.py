"""Central status report must never equate ARM coverage and semantic proof."""
import json
import tempfile
import unittest
from pathlib import Path

import status_geral as status


SHA = "a" * 64


def metrics(**overrides):
    data = {
        "digest": SHA, "rows": 6455, "checkpoints": 3002,
        "accepted_count": 2913, "review_count": 89,
        "pending_count": 0, "core_review": 73,
        "core_checkpointed": 2345, "historical_count": 5932,
    }
    data.update(overrides)
    return data


class StatusGeralTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.results = Path(self.temp.name)
        (self.results / "RE_COMPLETION_TRACKER.json").write_text(json.dumps({
            "schema": 1,
            "project": "FFT test",
            "scope": "end_to_end_android_app",
            "elf_sha256": SHA,
            "phases": [{"id": f"F{i}", "title": f"Etapa {i}",
                        "exit_gate": f"Entrega de etapa {i}"} for i in range(7)],
            "tasks": [
                {"id": "A01", "phase": "F0", "priority": 1,
                 "title": "Map original", "status": "in_progress",
                 "depends_on": [], "evidence": [],
                 "next_action": "Mapear o ELF real",
                 "acceptance": "Inventario rastreavel"},
                {"id": "B01", "phase": "F1", "priority": 1,
                 "title": "Expand ARM", "status": "planned",
                 "depends_on": ["A01"], "evidence": [],
                 "next_action": "Expandir contratos ARM",
                 "acceptance": "Comparar efeitos em Unicorn"},
            ],
        }), encoding="utf-8")
        (self.results / "SEMANTIC_EVIDENCE_INDEX.md").write_text(
            f"ELF SHA-256: `{SHA}`\nEvidence collected: **89/89** pending functions.\n",
            encoding="utf-8")
        (self.results / "SEMANTIC_LOOP_250.md").write_text("ELF SHA-256: `" + SHA + "`\n", encoding="utf-8")
        (self.results / "SEMANTIC_REMAINING_34.md").write_text(
            "ELF SHA-256: " + SHA + "\n", encoding="utf-8")
        (self.results / "SEMANTIC_LOOP_250_FULL.md").write_text(
            "ELF SHA-256: `" + SHA + "`\n", encoding="utf-8")
        (self.results / "SEMANTIC_SOUND_ICON_MICROEXEC.md").write_text(
            "Sound dispatcher microexecutions: 10/10 PASS.", encoding="utf-8")
        # T06.701 (D2): the fixture queue has 8 rows on purpose -- more
        # than the old 6-row display limit -- so a silent truncation is
        # caught by test_queue_table_shows_every_row_without_truncation.
        (self.results / "REVIEW_QUEUE.csv").write_text(
            "address,name,coverage_pct,review_reason\n"
            "0025a228,houkoku_okng(CTLINFO*),93.7,coverage_below_95\n"
            "0025a22c,houkoku_okng_2(CTLINFO*),93.7,coverage_below_95\n"
            "0025a230,houkoku_okng_3(CTLINFO*),93.7,coverage_below_95\n"
            "0025a234,houkoku_okng_4(CTLINFO*),93.7,coverage_below_95\n"
            "0025a238,houkoku_okng_5(CTLINFO*),93.7,coverage_below_95\n"
            "0025a23c,houkoku_okng_6(CTLINFO*),93.7,coverage_below_95\n"
            "0025a240,houkoku_okng_7(CTLINFO*),93.7,coverage_below_95\n"
            "0025a244,houkoku_okng_8(CTLINFO*),93.7,coverage_below_95\n",
            encoding="utf-8")
        for name, value in (("00001000", {
            "address": "00001000", "binary_sha256": SHA,
            "pipeline_version": 2, "status": "auto_structural",
            "structural_version": 3}),
            ("00001004", {
                "address": "00001004", "binary_sha256": SHA,
                "pipeline_version": 2, "status": "needs_review",
                "structural_version": 3}),
            ("00001008", {
                "address": "00001008", "binary_sha256": "f" * 64,
                "pipeline_version": 2, "status": "auto_structural",
                "structural_version": 3})):
            (self.results / f"{name}.json").write_text(json.dumps(value))

    def tearDown(self):
        self.temp.cleanup()

    def test_structural_percent_is_not_semantic_percent(self):
        report = status.render(metrics(), self.results)
        self.assertIn("2,913", report)
        self.assertIn("**97.0%**", report)
        self.assertIn("89", report)
        self.assertIn("não mensurada", report)
        self.assertIn("Não somamos esses conjuntos", report)
        self.assertIn("89/89 relatórios estáticos", report)
        self.assertIn("0025a228", report)
        self.assertIn("(SEMANTIC_LOOP_250.md)", report)
        self.assertIn("(SEMANTIC_LOOP_250_FULL.md)", report)
        self.assertIn("(SEMANTIC_REMAINING_34.md)", report)

    def test_queue_table_shows_every_row_without_truncation(self):
        # T06.701 (D2): the panel once rendered only the first 6 queue
        # rows while the core-review indicator counted all of them.
        # Every queue row must appear in the rendered table.
        report = status.render(metrics(), self.results)
        for addr in ("0025a228", "0025a22c", "0025a230", "0025a234",
                     "0025a238", "0025a23c", "0025a240", "0025a244"):
            self.assertIn(f"`{addr}`", report)
        self.assertIn("(../RE_COMPLETION_PLAN.md)", report)
        self.assertIn("(RE_COMPLETION_TRACKER.json)", report)
        self.assertIn("A01", report)
        self.assertIn("B01", report)
        self.assertIn("aguarda A01", report)
        self.assertIn("0 concluídas com evidência", report)

    def test_semantic_headline_matches_detailed_dashboard(self):
        semantic = {
            "symbols": 6455, "unique": 6329, "certified": 2,
            "certified_bytes": 120, "total_bytes": 1500000,
            "partial_certificate_records": 3, "partial_evidence_unique": 7,
            "static_reports": 5, "unicorn_reports": 2,
            "dynamic_samples": 168,
            "assigned": 5, "pending": [],
        }
        report = status.render(metrics(), self.results, semantic=semantic)
        self.assertIn("Equivalência semântica integral registrada | **2**", report)
        self.assertIn("Certificados semânticos registrados | 2", report)
        self.assertEqual(report.count("## Cobertura semântica e execução paralela"), 1)
        self.assertLess(report.index("## Evidência e testes semânticos"),
                        report.index("## Cobertura semântica e execução paralela"))
        self.assertLess(report.index("## Cobertura semântica e execução paralela"),
                        report.index("## Próximas prioridades"))

    def test_completion_tracker_rejects_stale_elf(self):
        tracker_path = self.results / "RE_COMPLETION_TRACKER.json"
        obj = json.loads(tracker_path.read_text())
        obj["elf_sha256"] = "b" * 64
        tracker_path.write_text(json.dumps(obj))
        with self.assertRaisesRegex(ValueError, "ELF"):
            status.render(metrics(), self.results)

    def test_v3_only_accepts_same_binary_records(self):
        counts = status.current_v3(self.results, SHA)
        self.assertEqual(counts["v3"], 2)
        self.assertEqual(counts["auto_structural"], 1)
        self.assertEqual(counts["needs_review"], 1)

    def test_v3_skips_list_rooted_artifact_instead_of_crashing(self):
        (self.results / "B01_SOME_LIST_ARTIFACT.json").write_text(
            json.dumps([{"record": 1}, {"record": 2}]))
        counts = status.current_v3(self.results, SHA)
        self.assertEqual(counts["v3"], 2)

    def test_stale_evidence_is_flagged(self):
        report = status.render(metrics(review_count=88), self.results)
        self.assertIn("desatualizado perante 88", report)
        (self.results / "SEMANTIC_EVIDENCE_INDEX.md").write_text(
            "ELF SHA-256: `" + ("b" * 64) +
            "`\nEvidence collected: **89/89** pending functions.\n")
        self.assertIn("outro binário", status.render(metrics(), self.results))

    def test_only_github_merged_prs_are_displayed(self):
        pull_metadata = [
            {"number": 291, "title": "Análise ARM", "merged_at": "2026-10-25T23:20:00Z"},
            {"number": 293, "title": "Relatório", "merged_at": "2026-10-25T23:30:00Z"},
            {"number": 299, "title": "Ainda aberto", "merged_at": None},
        ]
        report = status.render(metrics(), self.results, pull_metadata)
        self.assertIn("PR #293", report)
        self.assertIn("PR #291", report)
        self.assertNotIn("PR #299", report)
        self.assertLess(report.index("PR #293"), report.index("PR #291"))
        self.assertIn("/pull/293", report)
        self.assertIn("Metadados dos PRs", status.render(metrics(), self.results))

    def test_real_overlap_summary_in_report(self):
        docs = status.ROOT / "docs"
        import b01_inventory_audit as audit
        line = status.overlap_summary(docs / "RE_FUNCTION_INVENTORY.csv", docs / "re-results",
                                      audit.ELF_SHA256)
        self.assertIn("15 pares", line)
        self.assertIn("1748 bytes", line)
        self.assertIn(line, status.render(metrics(overlap_summary=line), self.results))

    def test_impossible_checkpoint_count_is_error(self):
        with self.assertRaisesRegex(ValueError, "status accounting"):
            status.render(metrics(review_count=100), self.results)

    def test_optional_metrics_source_is_robust(self):
        self.assertEqual(status.percent(0, 0), "não mensurável")
        self.assertEqual(status.percent(2913, 3002), "97.0%")


if __name__ == "__main__":
    unittest.main()
