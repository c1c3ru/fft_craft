#!/usr/bin/env python3
"""Tests for the re-batches queue preflight (issue #468).

The synthetic fixtures below exercise the DECISION LOGIC (harness coverage).
They are not evidence about the real ELF; the real-repository test only checks
that the measurement runs and returns a well-formed structure.
"""
import contextlib
import hashlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

import queue_preflight as qp

REPO_ROOT = qp.ROOT.parent
WORKFLOW = REPO_ROOT / ".github/workflows/re-batches.yml"

# Step names of the workflow BEFORE issue #468. None may be removed or renamed.
ORIGINAL_STEPS = [
    "Compile all ARM tools and run full regression suite",
    "Validate completion tracker before auto-generating dashboard",
    "Restore initial batch checkpoints",
    "Validate initial real ELF baseline",
    "Record starting checkpoint count",
    "Analyze next bounded batch",
    "Upgrade up to 100 stale review checkpoints with structural v3",
    "Summarize accepted vs review",
    "Generate progress and review queue",
    "Export prioritized manual review queue",
    "Collect next 8 pending ARM evidence reports",
    "Generate conservative ARM conditional-path contracts",
    "Verify real ELF bit-clearing by isolated ARM microexecution",
    "Audit unresolved houkoku ARM destinations",
    "Microexecute two original sound_request ARM branches",
    "Audit next sound_request target and all 3 ARM incoming entries",
    "Microexecute three ARM sound entry prefixes on original ELF",
    "Audit original SysSE_PlayDef A32 destination bytes",
    "Reconstruct verified sound prefix and compare original ARM to C",
    "Audit and safely microexecute original sound common body",
    "Reconstruct real sound common-body prologue and compare ARM to C",
    "Audit ELF global sound slot and test bounded indirect A32 LDR",
    "Publish v3 coverage diagnostics and migration counts",
    "Collect same-run semantic worker and Unicorn evidence",
    "Measure ledger growth and dependency bottlenecks",
    "Update central FFT Craft dashboard",
    "Count newly checkpointed functions",
    "Create checkpoint PR and merge automatically",
    "Start next batch after successful merge",
]

REQUIRED_CERT = {key: "x" for key in
                 ("contract", "preconditions", "postconditions", "control_flow",
                  "memory_effects", "reviewer")}
REQUIRED_CERT["test_evidence"] = ["t"]

FUNCS = [  # address, size, inventory status, checkpoint status
    ("00001000", 16, "read_structural", None),
    ("00002000", 32, "mentioned_unverified", "auto_structural"),
    ("00003000", 48, "mentioned_unverified", "needs_review"),
]


class Fixture:
    """A minimal, internally consistent repo whose four queues are all empty."""

    def __init__(self, base):
        self.repo = Path(base) / "repo"
        self.root = self.repo / "FFT_Android_Mod"
        self.tools = self.root / "docs/re-tools"
        self.results = self.root / "docs/re-results"
        self.elf = self.root / "src/lib/armeabi/libgl2jni.so"
        self.inventory = self.root / "docs/RE_FUNCTION_INVENTORY.csv"
        self.certs = self.results / "semantic-certificates.json"
        self.proof = self.results / qp.PROOF_NAME
        for folder in (self.tools, self.results / "semantic-evidence",
                       self.elf.parent, self.repo / ".github/ci"):
            folder.mkdir(parents=True, exist_ok=True)
        (self.repo / ".github/ci/requirements-arm-re.txt").write_text("capstone==5\n")
        (self.tools / "structural_v3.py").write_text("VERSION = 3\n")
        (self.tools / "jtable.py").write_text("# jtable\n")
        (self.tools / "semantic_evidence.py").write_text("EVIDENCE_VERSION = 2\n")
        (self.tools / "parallel_loop.py").write_text("# loop\n")
        (self.tools / "test_ignored.py").write_text("# tests never affect tools_sha256\n")
        self.elf.write_bytes(b"synthetic-elf-bytes")
        self.write_all()

    @property
    def sha(self):
        return hashlib.sha256(self.elf.read_bytes()).hexdigest()

    def write_all(self):
        sha = self.sha
        rows = ["address,size,mangled,demangled,status,section_ref"]
        certs, queue = {}, ["address,name,size"]
        fingerprint = qp.rules_fingerprint(self.tools)
        for address, size, inv_status, ck_status in FUNCS:
            rows.append(f"{address},{size},_Z{address},fn_{address}(),{inv_status},n")
            certs[address] = dict(REQUIRED_CERT, status="certified",
                                  binary_sha256=sha, size=size)
            if ck_status:
                (self.results / f"{address}.json").write_text(json.dumps({
                    "address": address, "size": size, "status": ck_status,
                    "binary_sha256": sha, "pipeline_version": 2,
                    "structural_version": 3, "structural_fingerprint": fingerprint}))
            if ck_status == "needs_review":
                queue.append(f"{address},fn_{address}(),{size}")
                (self.results / "semantic-evidence" / f"{address}.md").write_text(
                    f"ELF SHA-256: `{sha}`\n\nEvidence schema: v2\n")
        self.inventory.write_text("\n".join(rows) + "\n")
        (self.results / "REVIEW_QUEUE.csv").write_text("\n".join(queue) + "\n")
        self.certs.write_text(json.dumps(certs))

    def checkpoint(self, address):
        return self.results / f"{address}.json"

    def edit_json(self, path, **changes):
        data = json.loads(path.read_text())
        data.update(changes)
        path.write_text(json.dumps(data))


class QueuePreflightCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.fx = Fixture(self._tmp.name)

    def measure(self):
        return qp.measure(self.fx.root)

    def valid_proof(self):
        return qp.build_proof(self.measure())


class DecisionTests(QueuePreflightCase):
    def test_empty_queue_with_valid_proof_skips_on_schedule(self):  # A1
        measured = self.measure()
        self.assertEqual(measured["counts"], {
            "new_functions": 0, "stale_review_v3": 0,
            "evidence_pending": 0, "semantic_open": 0})
        decision = qp.decide("schedule", measured, self.valid_proof())
        self.assertTrue(decision.skip, decision.reasons)
        self.assertEqual(decision.reasons, ["justified_empty_queue"])

    def test_each_partial_queue_runs(self):  # A2
        def drop_checkpoint(fx):
            fx.checkpoint("00002000").unlink()

        def stale_review(fx):
            fx.edit_json(fx.checkpoint("00003000"), structural_fingerprint="old")

        def drop_evidence(fx):
            (fx.results / "semantic-evidence/00003000.md").unlink()

        def open_contract(fx):
            data = json.loads(fx.certs.read_text())
            data["00001000"]["status"] = "partial"
            fx.certs.write_text(json.dumps(data))

        cases = {"new_functions": drop_checkpoint, "stale_review_v3": stale_review,
                 "evidence_pending": drop_evidence, "semantic_open": open_contract}
        for queue_name, mutate in cases.items():
            with self.subTest(queue=queue_name):
                self.setUp()
                proof = self.valid_proof()
                mutate(self.fx)
                measured = self.measure()
                self.assertEqual(
                    {k for k, v in measured["counts"].items() if v}, {queue_name})
                decision = qp.decide("schedule", measured, proof)
                self.assertFalse(decision.skip)
                self.assertIn(f"queue:{queue_name}=1", decision.reasons)

    def test_stale_checkpoint_after_rules_change_runs(self):  # A3
        proof = self.valid_proof()
        (self.fx.tools / "structural_v3.py").write_text("VERSION = 4\n")
        measured = self.measure()
        self.assertEqual(measured["counts"]["stale_review_v3"], 1)
        decision = qp.decide("schedule", measured, proof)
        self.assertFalse(decision.skip)
        self.assertIn("queue:stale_review_v3=1", decision.reasons)
        self.assertIn("stale_binding:rules_version", decision.reasons)
        self.assertIn("stale_binding:rules_fingerprint", decision.reasons)

    def test_changed_elf_runs(self):  # A4
        # (a) ELF replaced, nothing regenerated: certificates/checkpoints no longer
        #     match it, measurement is impossible and the decision must be "run".
        self.fx.elf.write_bytes(b"a different elf")
        with self.assertRaises(ValueError):
            self.measure()
        decision = qp.run_decide(self.fx.root, "schedule", self.fx.proof)
        self.assertFalse(decision.skip)
        self.assertTrue(decision.reasons[0].startswith("error:"), decision.reasons)

    def test_changed_elf_with_regenerated_state_runs(self):  # A4
        # (b) ELF replaced AND every derived file regenerated: queues look empty,
        #     but the proof was produced for another ELF, so it must not be used.
        proof = self.valid_proof()
        self.fx.elf.write_bytes(b"a different elf")
        self.fx.write_all()
        measured = self.measure()
        self.assertFalse(any(measured["counts"].values()), measured["counts"])
        decision = qp.decide("schedule", measured, proof)
        self.assertFalse(decision.skip)
        self.assertIn("stale_binding:elf_sha256", decision.reasons)

    def test_changed_tools_or_inventory_invalidates_proof(self):
        for label, mutate in (
                ("tools_sha256", lambda fx: (fx.tools / "parallel_loop.py").write_text("# changed\n")),
                ("inventory_sha256", lambda fx: fx.inventory.write_text(
                    fx.inventory.read_text() + "00004000,8,_Z,x(),read_full,n\n")),
                ("review_queue_sha256", lambda fx: (fx.results / "REVIEW_QUEUE.csv").write_text(
                    (fx.results / "REVIEW_QUEUE.csv").read_text() + "\n"))):
            with self.subTest(binding=label):
                self.setUp()
                proof = self.valid_proof()
                mutate(self.fx)
                try:
                    measured = self.measure()
                except Exception:
                    continue  # unmeasurable state is covered by the fail-open test
                decision = qp.decide("schedule", measured, proof)
                self.assertFalse(decision.skip)
                self.assertIn(f"stale_binding:{label}", decision.reasons)

    def test_test_files_do_not_affect_tools_hash(self):
        before = self.measure()["bindings"]["tools_sha256"]
        (self.fx.tools / "test_ignored.py").write_text("# edited tests\n")
        self.assertEqual(self.measure()["bindings"]["tools_sha256"], before)

    def test_invalid_or_missing_proof_runs(self):  # A5
        measured = self.measure()
        good = self.valid_proof()
        bad = {
            "none": None,
            "not a dict": [],
            "wrong schema": dict(good, schema=2),
            "wrong kind": dict(good, kind="other"),
            "missing counts": {k: v for k, v in good.items() if k != "counts"},
            "nonzero counts": dict(good, counts=dict(good["counts"], semantic_open=1)),
            "missing binding": dict(good, bindings={
                k: v for k, v in good["bindings"].items() if k != "elf_sha256"}),
            "bool counts": dict(good, counts=dict.fromkeys(good["counts"], False)),
        }
        for label, proof in bad.items():
            with self.subTest(proof=label):
                decision = qp.decide("schedule", measured, proof)
                self.assertFalse(decision.skip)

    def test_invalid_proof_files_run(self):  # A5 (file level)
        for label, content in (("garbage", "{not json"), ("array", "[]"),
                               ("schema 2", json.dumps({"schema": 2})), ("missing", None)):
            with self.subTest(file=label):
                path = self.fx.proof
                if content is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_text(content)
                decision = qp.run_decide(self.fx.root, "schedule", path)
                self.assertFalse(decision.skip)

    def test_manual_and_push_events_never_skip(self):  # A6
        measured, proof = self.measure(), self.valid_proof()
        for event in ("workflow_dispatch", "push", "pull_request", "", None):
            with self.subTest(event=event):
                decision = qp.decide(event, measured, proof)
                self.assertFalse(decision.skip)
                self.assertIn("event_not_schedule", decision.reasons)

    def test_proof_alone_never_decides(self):  # A7
        proof = self.valid_proof()
        self.fx.checkpoint("00002000").unlink()  # not a bound input
        decision = qp.decide("schedule", self.measure(), proof)
        self.assertFalse(decision.skip)
        self.assertIn("queue:new_functions=1", decision.reasons)
        self.assertFalse([r for r in decision.reasons if r.startswith("stale_binding")])

    def test_roadmap_status_is_never_consulted(self):
        tracker = self.fx.results / "RE_COMPLETION_TRACKER.json"
        tracker.write_text(json.dumps({"tasks": [{"id": "A01", "status": "done"}]}))
        proof = self.valid_proof()
        self.fx.checkpoint("00002000").unlink()
        decision = qp.decide("schedule", self.measure(), proof)
        self.assertFalse(decision.skip)
        self.assertIn("queue:new_functions=1", decision.reasons)

    def test_corrupt_checkpoint_counts_as_pending(self):
        self.fx.checkpoint("00002000").write_text("{broken")
        self.assertEqual(self.measure()["counts"]["new_functions"], 1)

    def test_error_checkpoint_counts_as_pending(self):
        self.fx.edit_json(self.fx.checkpoint("00002000"), status="error")
        self.assertEqual(self.measure()["counts"]["new_functions"], 1)


class FailOpenTests(QueuePreflightCase):
    def test_internal_error_fails_open(self):  # A8
        self.fx.elf.unlink()
        decision = qp.run_decide(self.fx.root, "schedule", self.fx.proof)
        self.assertFalse(decision.skip)
        self.assertTrue(decision.reasons[0].startswith("error:"), decision.reasons)

    def test_stale_certificate_fails_open(self):
        data = json.loads(self.fx.certs.read_text())
        data["00001000"]["binary_sha256"] = "0" * 64
        self.fx.certs.write_text(json.dumps(data))
        decision = qp.run_decide(self.fx.root, "schedule", self.fx.proof)
        self.assertFalse(decision.skip)

    def test_cli_decide_never_fails_and_writes_outputs(self):
        self.fx.elf.unlink()  # force the internal-error path
        out, summary, report = (Path(self._tmp.name) / n for n in ("out", "sum", "rep"))
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = qp.main(["decide", "--root", str(self.fx.root), "--event", "schedule",
                            "--github-output", str(out), "--summary", str(summary),
                            "--report", str(report)])
        self.assertEqual(code, 0)
        self.assertIn("skip=false", out.read_text())
        data = json.loads(report.read_text())
        self.assertFalse(data["skip"])
        self.assertEqual(data["event"], "schedule")
        self.assertIn("Queue preflight", summary.read_text())

    def test_cli_decide_skip_is_reported(self):
        qp.write_proof(self.fx.proof, self.valid_proof())
        out, report = Path(self._tmp.name) / "out", Path(self._tmp.name) / "rep"
        with contextlib.redirect_stdout(io.StringIO()):
            code = qp.main(["decide", "--root", str(self.fx.root), "--event", "schedule",
                            "--github-output", str(out), "--report", str(report)])
        self.assertEqual(code, 0)
        self.assertIn("skip=true", out.read_text())
        self.assertTrue(json.loads(report.read_text())["skip"])


class EmitProofTests(QueuePreflightCase):
    def run_emit(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = qp.main(["emit-proof", "--root", str(self.fx.root)])
        return code, stdout.getvalue()

    def test_emit_proof_refuses_non_empty_queue(self):  # A9
        self.fx.checkpoint("00002000").unlink()
        code, output = self.run_emit()
        self.assertEqual(code, 0)
        self.assertIn("PROOF_EMITTED=false", output)
        self.assertFalse(self.fx.proof.exists())

    def test_build_proof_raises_for_non_empty_queue(self):
        self.fx.checkpoint("00002000").unlink()
        with self.assertRaises(ValueError):
            qp.build_proof(self.measure())

    def test_emit_proof_writes_deterministic_valid_proof(self):  # A9
        code, output = self.run_emit()
        self.assertEqual(code, 0)
        self.assertIn("PROOF_EMITTED=true", output)
        first = self.fx.proof.read_bytes()
        self.run_emit()
        self.assertEqual(self.fx.proof.read_bytes(), first)
        decision = qp.run_decide(self.fx.root, "schedule", self.fx.proof)
        self.assertTrue(decision.skip, decision.reasons)


class RealRepositoryTests(unittest.TestCase):
    def test_real_measurement_is_well_formed(self):
        measured = qp.measure(qp.ROOT)  # never asserts queue emptiness
        self.assertEqual(set(measured["counts"]), set(qp.QUEUES))
        self.assertTrue(all(type(v) is int and v >= 0 for v in measured["counts"].values()))
        self.assertRegex(measured["bindings"]["elf_sha256"], r"^[0-9a-f]{64}$")
        self.assertIsInstance(measured["bindings"]["rules_version"], int)
        self.assertIsInstance(measured["bindings"]["evidence_version"], int)

    def test_fingerprint_matches_structural_v3(self):  # A10
        try:
            import structural_v3
            import semantic_evidence
        except ImportError as error:  # capstone is optional for the preflight job
            self.skipTest(f"capstone not installed: {error}")
        self.assertEqual(qp.rules_fingerprint(qp.TOOLS), structural_v3.fingerprint())
        self.assertEqual(qp.read_int_constant(qp.TOOLS / "structural_v3.py", "VERSION"),
                         structural_v3.VERSION)
        self.assertEqual(
            qp.read_int_constant(qp.TOOLS / "semantic_evidence.py", "EVIDENCE_VERSION"),
            semantic_evidence.EVIDENCE_VERSION)

    def test_fingerprint_is_20_hex_chars_like_stored_checkpoints(self):
        # Regression for a real mistake: structural_v3 stores only the first 20
        # hex chars, so a 64-char value would flag every review checkpoint stale.
        self.assertRegex(qp.rules_fingerprint(qp.TOOLS), r"^[0-9a-f]{20}$")

    def test_preflight_is_standard_library_only(self):
        tree_imports = set(re.findall(r"^(?:from|import)\s+([A-Za-z_][\w]*)",
                                      (qp.TOOLS / "queue_preflight.py").read_text(),
                                      re.M))
        third_party = tree_imports - {
            "argparse", "ast", "csv", "hashlib", "json", "os", "sys", "pathlib",
            "dataclasses", "typing", "__future__", "semantic_coverage"}
        self.assertFalse(third_party, third_party)


class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = WORKFLOW.read_text(encoding="utf-8")

    def test_manual_trigger_and_cron_are_preserved(self):  # A11
        self.assertIn("workflow_dispatch:", self.text)
        self.assertIn("- cron: '17 3,7,11,15,19,23 * * *'", self.text)
        self.assertIn("concurrency:", self.text)
        self.assertIn("cancel-in-progress: false", self.text)

    def test_no_original_step_was_removed_or_renamed(self):  # A11
        names = set(re.findall(r"^\s+- name: (.+)$", self.text, re.M))
        self.assertFalse(set(ORIGINAL_STEPS) - names, set(ORIGINAL_STEPS) - names)

    def test_preflight_gates_the_batch_and_fails_open(self):  # A11
        self.assertRegex(self.text, r"(?m)^  preflight:")
        self.assertIn("needs: preflight", self.text)
        self.assertIn("!cancelled() && needs.preflight.outputs.skip != 'true'", self.text)
        self.assertIn("continue-on-error: true", self.text)
        self.assertIn("queue_preflight.py decide", self.text)
        self.assertNotIn("pip install", self.text.split("analyze-and-merge:")[0])

    def test_original_steps_remain_unconditional(self):  # A11
        # The only step-level `if:` conditions allowed are the original ones.
        conditions = re.findall(r"^\s+if: (.+)$", self.text, re.M)
        allowed = {"always()",
                   "${{ success() && steps.publish.outputs.published == 'true' && "
                   "(steps.progress.outputs.has_new == 'true' || "
                   "steps.evidence.outputs.has_new == 'true' || "
                   "steps.upgrade.outputs.has_new == 'true') }}",
                   "${{ !cancelled() && needs.preflight.outputs.skip != 'true' }}"}
        self.assertFalse(set(conditions) - allowed, set(conditions) - allowed)

    def test_proof_is_emitted_before_publishing(self):
        self.assertIn("queue_preflight.py emit-proof", self.text)
        emit = self.text.index("queue_preflight.py emit-proof")
        publish = self.text.index("Create checkpoint PR and merge automatically")
        count = self.text.index("Count newly checkpointed functions")
        self.assertLess(count, emit)
        self.assertLess(emit, publish)


if __name__ == "__main__":
    unittest.main()
