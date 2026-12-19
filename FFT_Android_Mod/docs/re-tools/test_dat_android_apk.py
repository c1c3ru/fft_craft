"""Run with FFT_DAT_APK set to the path printed by scripts/build-dat-test.sh."""
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SHA = "bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc"


class DatAndroidTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("FFT_DAT_APK"), "requires built test APK")
    def test_staged_apk(self):
        with zipfile.ZipFile(os.environ["FFT_DAT_APK"]) as apk:
            libraries = {name for name in apk.namelist() if name.startswith("lib/")}
            self.assertEqual(libraries, {"lib/armeabi/lib" + name + ".so"
                                         for name in ("fftdat", "fftloader", "gl2jni")})
            game = apk.read("lib/armeabi/libgl2jni.so")
            self.assertEqual(hashlib.sha256(game).hexdigest(), SHA)
            self.assertIn(b"fft_decode_record", apk.read("lib/armeabi/libfftdat.so"))
            self.assertIn(b"android_dlopen_ext", apk.read("lib/armeabi/libfftloader.so"))
            dex = apk.read("classes.dex")
            for name in (b"fftloader", b"fftdat", b"gl2jni"):
                self.assertIn(name + b"\0", dex)
        # Verify the compiled manifest, not the staging XML/YAML: apktool 2.x
        # previously raised targetSdk from 21 to 29 during resource compilation.
        aapt = os.environ.get("AAPT2") or shutil.which("aapt2") or shutil.which("aapt")
        self.assertIsNotNone(aapt, "aapt2/aapt required to check the built manifest")
        badging = subprocess.check_output(
            [aapt, "dump", "badging", os.environ["FFT_DAT_APK"]], text=True)
        self.assertRegex(badging, r"(?m)^(?:minSdkVersion|sdkVersion):'29'$")
        self.assertIn("targetSdkVersion:'21'", badging)

    def test_consumer_mapping(self):
        # Test actual C including unrelated consumers and interval edges.
        program = r"""
#include "dat_menu.h"
#include <assert.h>
int main(void) {
    for (int i = 0; i < 1269; ++i) {
        assert(menu_record(0x2b5658, i) == i);
        assert(menu_record(0x2b5f80, i) == ((i == 142 || i == 145 || i == 146) ? i-15 : i));
        assert(menu_record(0x2b6a28, i) == ((i == 143 || i == 147) ? i-15 : i));
        assert(menu_record(0x2bc240, i) == ((i == 144 || i == 148) ? i-15 : i));
        assert(menu_record(0x2c595c, i) == ((i == 9 || i == 29 || i == 30) ? i+3 : i));
        int group = (10 <= i && i <= 28) || (31 <= i && i <= 49);
        assert(menu_record(0x2c5a3c, i) == (group ? i+3 : i));
        assert(menu_record(0x2c75c4, i) == i);
        assert(menu_record(0x2afeec, i) == (i == 159 ? i-15 : i));
        assert(menu_record(0x2aff7c, i) == (i == 159 ? i-15 : i));
    }
}
"""
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory) / "menu"
            subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "-I",
                            str(ROOT / "native/jni"), "-x", "c", "-", "-o", str(binary)],
                           input=program, text=True, check=True)
            subprocess.run([str(binary)], check=True)

    def test_arm_calls(self):
        game = (ROOT / "src/lib/armeabi/libgl2jni.so").read_bytes()
        self.assertEqual(hashlib.sha256(game).hexdigest(), SHA)
        for address in (0x2af4ec, 0x2af6c4, 0x2afa70, 0x2b00c0, 0x2b3e28, 0x2b5654, 0x2b5f7c,
                        0x2b6a24, 0x2bc23c, 0x2c5958, 0x2c5a38, 0x2c75c0, 0x2b5f4c):
            with self.subTest(address=hex(address)):
                word, = struct.unpack_from("<I", game, address)
                self.assertEqual(word >> 24, 0xeb)
                displacement = ((word & 0xffffff) ^ 0x800000) - 0x800000
                self.assertEqual(address + 8 + displacement * 4,
                                 0xada14 if address == 0x2b5f4c else 0xb6e70)
