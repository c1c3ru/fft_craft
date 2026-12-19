"""Run with FFT_DAT_APK set to the path printed by scripts/build-dat-test.sh."""
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import b01_g2d_capacity_720 as g2d

ROOT = Path(__file__).resolve().parents[2]
SHA = "bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc"
# CI's regular unit-tests job checks out the OBB's Git LFS *pointer* file, not
# the real 815 MB object (`lfs: false` on every re-*.yml workflow; only the
# dedicated workflow_dispatch-only re-b01-obb-lfs-manual.yml materializes it).
# Skip the real-OBB test there instead of failing, same reasoning
# test_b01_obb_xref_733.py documents for its own OBB_MATERIALIZED checks.
OBB_MATERIALIZED = g2d.fat.OBB.is_file() and g2d.fat.OBB.stat().st_size == g2d.fat.SIZE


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
    for (int i = 0; i <= 1284; ++i) {
        assert(menu_record(0x2b5658, i) == i);
        assert(menu_record(0x2b5f80, i) == ((i == 142 || i == 145 || i == 146) ? i-15 : i));
        assert(menu_record(0x2b6a28, i) == ((i == 143 || i == 147) ? i-15 : i));
        assert(menu_record(0x2bc240, i) == ((i == 144 || i == 148) ? i-15 : i));
        assert(menu_record(0x2c595c, i) == ((i == 9 || i == 29 || i == 30) ? i+3 : i));
        int group = (10 <= i && i <= 28) || (31 <= i && i <= 49);
        assert(menu_record(0x2c5a3c, i) == (group ? i+3 : i));
        assert(menu_record(0x2c75c4, i) == i);
        int texture = i == 153 ? 138 : i == 160 ? 145 :
                      i == 161 ? 146 : i == 157 ? 142 : i;
        assert(menu_record(0x2af6c8, i) == texture);
        int palette = i == 155 ? 140 : (i >= 318 && i <= 819) ? i-15 : i;
        assert(menu_record(0x2af4f0, i) == palette);
        assert(menu_record(0x2afa74, i) == palette);
        int raw = ((i >= 152 && i <= 161 && i != 154 && i != 155) ||
                   (i >= 828 && i <= 1129) ||
                   (i >= 1145 && i <= 1283)) ? i-15 : i;
        assert(menu_record(0x2afeec, i) == raw);
        assert(menu_record(0x2aff7c, i) == raw);
    }
}
"""
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory) / "menu"
            subprocess.run(["cc", "-std=c11", "-Wall", "-Werror", "-I",
                            str(ROOT / "native/jni"), "-x", "c", "-", "-o", str(binary)],
                           input=program, text=True, check=True)
            subprocess.run([str(binary)], check=True)

    def test_battle_texture_tables(self):
        old = (ROOT / "src/lib/armeabi/libgl2jni.so").read_bytes()
        with zipfile.ZipFile(ROOT.parent / "com.square_enix.android_googleplay.FFT_en2_2.2.0-APK_Award-Mod.apk") as apk:
            new = apk.read("lib/armeabi-v7a/libgl2jni.so")
        self.assertEqual(hashlib.sha256(old).hexdigest(), SHA)
        self.assertEqual(hashlib.sha256(new).hexdigest(),
                         "67029c994d671c2ad573754f069c6bc8720344710eb61460b8d19a7877b30387")
        # ARM PC-relative literal loads followed by indexed loads, selector +0x44c.
        old_base = 0x2af668 + struct.unpack_from("<i", old, 0x2af920)[0] + 0x20c
        new_base = 0x330134 + struct.unpack_from("<i", new, 0x331020)[0]
        self.assertEqual(struct.unpack_from("<7I", old, old_base),
                         (153, 153, 153, 153, 160, 161, 157))
        self.assertEqual(struct.unpack_from("<7I", new, new_base),
                         (138, 138, 138, 138, 145, 146, 142))

        for src, dst, count in [(0x330e38, 0x10e85c, 206),
                                (0x331170, 0x10eb94, 169),
                                (0x331b7c, 0x10f4a8, 82),
                                (0x331cc4, 0x10f5f0, 143)]:
            with self.subTest(table=hex(src)):
                ids = struct.unpack_from(f"<{count}i", old, src)
                self.assertEqual(struct.unpack_from(f"<{count}i", new, dst),
                                 tuple(i - 15 if i != -1 else -1 for i in ids))

    @unittest.skipUnless(OBB_MATERIALIZED, "real OBB not materialized (Git LFS pointer only)")
    def test_tutorial_indexed_page(self):
        dat = g2d.read_g2d(g2d.fat.OBB)
        table, = struct.unpack_from("<I", dat, 8)

        def unpack(index):
            offset, size = struct.unpack_from("<II", dat, table + 16 * index)
            return zlib.decompress(dat[offset + 16:offset + size])

        # 0x2afc24 passes width and height 96 to the packed palette loop.
        self.assertEqual(len(unpack(140)), 96 * 96 // 2)
        self.assertEqual(len(unpack(155)), 1024 * 1024 * 4 + 44)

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
