"""Harness de scripts/push-obb.sh com um adb falso.

O adb falso só registra os argumentos: isto testa a lógica do script (nome no destino,
recusas), não o envio real a um aparelho.
"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "push-obb.sh"
SIZE = 815622218
DEST = "/sdcard/Android/obb/com.square_enix.android_googleplay.FFT_en2"
NAME = "main.202000.com.square_enix.android_googleplay.FFT_en2.obb"


class PushObb(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.log = self.dir / "adb.log"
        self.adb = self.dir / "adb"
        self.adb.write_text(f'#!/bin/sh\necho "$@" >> "{self.log}"\n')
        self.adb.chmod(0o755)

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, *args, adb=True):
        # ANDROID_SERIAL inexistente: mesmo que o adb falso fosse ignorado, nenhum aparelho real seria alcançado.
        env = {**os.environ, "ANDROID_SERIAL": "serial-de-teste-inexistente",
               "ADB": str(self.adb) if adb else str(self.dir / "inexistente")}
        return subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, env=env)

    def obb(self, name, size):
        path = self.dir / name
        with path.open("wb") as f:
            f.truncate(size)  # arquivo esparso: não ocupa disco
        return path

    def test_pushes_custom_file_with_exact_device_name(self):
        path = self.obb("gerado.obb", SIZE)
        result = self.run_script(str(path))
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.log.read_text().splitlines()
        self.assertIn(f"push {path} {DEST}/{NAME}", calls)

    def test_refuses_wrong_size(self):
        result = self.run_script(str(self.obb("pequeno.obb", 1234)))
        self.assertEqual(result.returncode, 1)
        self.assertIn("Tamanho inesperado", result.stderr)
        self.assertFalse(self.log.exists())  # nada foi enviado

    def test_refuses_missing_file(self):
        result = self.run_script(str(self.dir / "nao-existe.obb"))
        self.assertEqual(result.returncode, 1)
        self.assertFalse(self.log.exists())

    def test_reports_missing_adb(self):
        result = self.run_script(str(self.obb("x.obb", SIZE)), adb=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("adb", result.stderr)


if __name__ == "__main__":
    unittest.main()
