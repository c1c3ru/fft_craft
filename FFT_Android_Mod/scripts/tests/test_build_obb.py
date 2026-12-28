"""Recusas de segurança de scripts/build-obb.sh.

Cobre só o harness do script (argumentos e saída); não gera OBB, não depende do
objeto Git LFS e não testa a cadeia de patches (ver docs/re-baseline/OBB_PIPELINE.md).
"""
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "build-obb.sh"


def run(*args):
    return subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, cwd=ROOT)


class BuildObbRefusals(unittest.TestCase):
    def test_refuses_output_inside_reference_dir(self):
        result = run("--verificar", str(ROOT / "obb-data" / "novo.obb"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("obb-data", result.stderr)

    def test_refuses_existing_output(self):
        with tempfile.NamedTemporaryFile(suffix=".obb") as existing:
            result = run("--verificar", existing.name)
        self.assertEqual(result.returncode, 1)
        self.assertIn("já existe", result.stderr)

    def test_rejects_unknown_option(self):
        result = run("--nao-existe")
        self.assertEqual(result.returncode, 2)

    def test_rejects_two_outputs(self):
        result = run("/tmp/a.obb", "/tmp/b.obb")
        self.assertEqual(result.returncode, 2)

    def test_help_exits_zero(self):
        result = run("--ajuda")
        self.assertEqual(result.returncode, 0)
        self.assertIn("--sem-videos", result.stdout)


if __name__ == "__main__":
    unittest.main()
