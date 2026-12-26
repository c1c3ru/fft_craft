"""#725 battle logs: every new hook's call sites in dat_android.c match the
BLs in the pinned ELF, every LOG line keeps the spec's exact format, and
every new wrapper calls its original and returns its result intact.

The RAW hook moved from dat_diag.c (FFT_DIAG only) to the default path in
dat_android.c; the diag file must no longer patch the RAW sites.
"""
import pathlib
import re
import struct
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"
SOURCE = ROOT / "native/jni/dat_android.c"
DIAG = ROOT / "native/jni/dat_diag.c"

LOAD_END = 0xADCD4
ERROR_SET = 0x2B376C
CLEAR = 0xA7E7C
DECODE = 0xB6E70

# (array name in dat_android.c, BL target, expected site count)
COVERAGE = (
    ("raw_sites", DECODE, 2),
    ("load_end_sites", LOAD_END, 22),
    ("error_sites", ERROR_SET, 3),
    ("clear_sites", CLEAR, 16),
)

# Exact LOG format strings from specs/logs-batalha.md §4 (plus the
# pre-existing Decode line, which no test verified before).
FORMATS = (
    "caller=%x index=%d record=%d capacity=%u result=%d",
    "raw caller=%x index=%d mode=%d result=%d over=%d",
    "sprite LoadBegin caller=%x result=%d",
    "sprite LoadEnd caller=%x result=%d",
    "error code=%d msg=%s caller=%x",
    "clearbackdrop r=%f g=%f b=%f caller=%x",
)

# (wrapper in dat_android.c, original it must call, returns int?)
WRAPPERS = (
    ("raw_decode", "original_decode", True),
    ("sprite", "original_sprite", True),
    ("sprite_end", "original_load_end", True),
    ("error_set", "original_error_set", False),
    ("clear_backdrop", "original_clear_backdrop", False),
)


def bl_callers(data, target):
    found = set()
    for at in range(0, len(data) - 3, 4):
        word = struct.unpack_from("<I", data, at)[0]
        if word >> 24 != 0xEB:
            continue
        offset = word & 0xFFFFFF
        if offset & 0x800000:
            offset -= 1 << 24
        if at + 8 + 4 * offset == target:
            found.add(at)
    return found


def array_sites(text, name):
    body = re.search(name + r"\[\]\s*=\s*\{(.*?)\}", text, re.S).group(1)
    return {int(value, 16) for value in re.findall(r"0x[0-9a-fA-F]+", body)}


def function_body(text, name):
    match = re.search(r"static \w+ " + name + r"\([^{]*\{(.*?)\n\}",
                      text, re.S)
    return match.group(1)


class BattleLogHooks(unittest.TestCase):
    def test_hook_sites_match_elf(self):
        source = SOURCE.read_text()
        data = ELF.read_bytes()
        for name, target, count in COVERAGE:
            with self.subTest(array=name):
                found = bl_callers(data, target)
                if name == "raw_sites":
                    # RAW sites are the Decode callers the adapter's
                    # sites[] does not cover (see test_dat_adapter_sites).
                    found = found - array_sites(source, "sites")
                self.assertEqual(len(found), count)
                self.assertEqual({hex(a) for a in array_sites(source, name)},
                                 {hex(a) for a in found})

    def test_raw_hook_left_diag(self):
        diag = DIAG.read_text()
        self.assertNotIn("patch(0x2afee8", diag)
        self.assertNotIn("patch(0x2aff78", diag)
        self.assertIsNone(re.search(r"static int raw_decode", diag))

    def test_diag_names_the_real_index_map(self):
        # RAW indices go through menu_record() (-15 inside the mapped
        # windows, identity outside), so the banner must not say identity.
        self.assertIn("index_map=menu_record", DIAG.read_text())
        self.assertIn("int record = menu_record(caller, index);",
                      SOURCE.read_text())

    def test_log_formats_exact(self):
        source = SOURCE.read_text()
        for fmt in FORMATS:
            with self.subTest(fmt=fmt):
                self.assertIn('LOG("' + fmt + '"', source)
        self.assertNotIn("main sprite LoadBegin result=%d", source)

    def test_wrappers_preserve_original(self):
        source = SOURCE.read_text()
        for name, original, returns_int in WRAPPERS:
            with self.subTest(wrapper=name):
                body = function_body(source, name)
                self.assertIn(original + "(", body)
                if returns_int:
                    self.assertIn("return result;", body)

    def test_error_framerender_tail_call_stays_unpatched(self):
        # 0x2b3748 calls ClearBackdrop with a tail-call `b`, not a `bl`,
        # so fft_splice_patch_bl cannot patch it; it is deliberately
        # absent from clear_sites[] (see the comment in dat_android.c).
        data = ELF.read_bytes()
        word, = struct.unpack_from("<I", data, 0x2B3748)
        self.assertEqual(word >> 24, 0xEA)
        displacement = ((word & 0xFFFFFF) ^ 0x800000) - 0x800000
        self.assertEqual(0x2B3748 + 8 + displacement * 4, CLEAR)
        self.assertNotIn(0x2B3748, array_sites(SOURCE.read_text(),
                                               "clear_sites"))


if __name__ == "__main__":
    unittest.main()
