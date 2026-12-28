"""Harness de scripts/install.sh e da resolução de ferramentas em scripts/env.sh.

O adb é falso (só registra os argumentos); ANDROID_SERIAL inexistente garante que, mesmo que
o adb falso fosse ignorado, nenhum aparelho real seria alcançado. Isto testa a lógica dos
scripts, não a instalação de verdade.
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INSTALL = ROOT / "scripts" / "install.sh"
ENV = ROOT / "scripts" / "env.sh"
SIGNED = ROOT / "build" / "FFT_Android_Mod-signed.apk"


class InstallAndEnv(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.log = self.dir / "adb.log"
        self.adb = self.dir / "adb"
        self.adb.write_text(f'#!/bin/sh\necho "$@" >> "{self.log}"\n')
        self.adb.chmod(0o755)
        self.env = {**os.environ, "ANDROID_SERIAL": "serial-de-teste-inexistente"}

    def tearDown(self):
        self.tmp.cleanup()

    def test_env_resolves_adb_from_variable(self):
        result = subprocess.run(["bash", "-c", f'source "{ENV}"; resolve_adb && echo "$ADB"'],
                                capture_output=True, text=True, env={**self.env, "ADB": str(self.adb)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(self.adb))

    def test_env_reports_missing_adb(self):
        result = subprocess.run(["bash", "-c", f'source "{ENV}"; resolve_adb'],
                                capture_output=True, text=True,
                                env={**self.env, "ADB": str(self.dir / "inexistente")})
        self.assertEqual(result.returncode, 1)
        self.assertIn("adb não encontrado", result.stderr)

    @unittest.skipUnless(shutil.which("zipalign") and shutil.which("apksigner"), "zipalign/apksigner fora do PATH")
    def test_env_falls_back_to_path_for_build_tools(self):
        result = subprocess.run(["bash", "-c", f'source "{ENV}"; echo "$ZIPALIGN"; echo "$APKSIGNER"'],
                                capture_output=True, text=True,
                                env={**self.env, "BUILD_TOOLS": str(self.dir / "sem-build-tools")})
        self.assertEqual(result.returncode, 0, result.stderr)
        zipalign, apksigner = result.stdout.split()
        self.assertEqual(zipalign, shutil.which("zipalign"))
        self.assertEqual(apksigner, shutil.which("apksigner"))

    @unittest.skipUnless(SIGNED.exists(), "APK assinado ausente em build/")
    def test_install_uses_resolved_adb_and_launches(self):
        result = subprocess.run(["bash", str(INSTALL), "--launch"], capture_output=True, text=True,
                                env={**self.env, "ADB": str(self.adb)})
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.log.read_text().splitlines()
        self.assertIn(f"install -r {SIGNED}", calls)
        self.assertTrue(any(c.startswith("shell am start -n") for c in calls))
        self.assertIn("main.202000", result.stdout)  # lembrete com o nome atual do OBB

    @unittest.skipUnless(SIGNED.exists(), "APK assinado ausente em build/")
    def test_install_fails_without_adb(self):
        result = subprocess.run(["bash", str(INSTALL)], capture_output=True, text=True,
                                env={**self.env, "ADB": str(self.dir / "inexistente")})
        self.assertEqual(result.returncode, 1)
        self.assertFalse(self.log.exists())


if __name__ == "__main__":
    unittest.main()
