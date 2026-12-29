"""Host contract tests of the actual experimental RAW file/decoder adapter.

JNI, logging and the legacy decoder are stubs; no game execution is claimed.
The sparse DAT has the pinned layout but synthetic compressed payloads.
"""
import ctypes as c
import os
from pathlib import Path
import random
import struct
import subprocess
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[2]
CAPACITY = 131072


class RawAdapter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        tmp = Path(cls.directory.name)
        (tmp / "android").mkdir()
        (tmp / "android/log.h").write_text(
            '#define ANDROID_LOG_INFO 4\n'
            'int __android_log_print(int, const char *, const char *, ...);\n')
        (tmp / "jni.h").write_text(
            '#include <stdint.h>\n'
            'typedef int32_t jint; typedef void JavaVM;\n'
            '#define JNIEXPORT\n#define JNICALL\n'
            '#define JNI_ERR (-1)\n#define JNI_VERSION_1_6 0x10006\n')
        source = tmp / "adapter.c"
        source.write_text(r'''
#include "dat_android.c"
struct work_memory m_WorkMem;
int32_t m_iMode;
int original_get_device_type(void *s) { (void)s; return 0; }
int original_decode(void *d, int i, void *p, unsigned m) {
    (void)d; (void)i; (void)p; (void)m; return -777;
}
int original_sprite(void *s, char *n, unsigned char *d, unsigned a, unsigned b, int v) {
    (void)s; (void)n; (void)d; (void)a; (void)b; (void)v; return 0;
}
int original_load_end(void *s, int a, int b) {
    (void)s; (void)a; (void)b; return 0;
}
void original_error_set(int c, char *m) { (void)c; (void)m; }
void original_clear_backdrop(void *s, float r, float g, float b) {
    (void)s; (void)r; (void)g; (void)b;
}
void original_sprite_set_alpha(void *s, unsigned char a) {
    (void)s; (void)a;
}
void original_set_v2icon(int icon, int v) { (void)icon; (void)v; }
int __android_log_print(int l, const char *t, const char *f, ...) {
    (void)l; (void)t; (void)f; return 0;
}
int fft_splice_patch_bl(uintptr_t s, uintptr_t o, uintptr_t h) {
    (void)s; (void)o; (void)h; return 0;
}
uintptr_t fft_splice_resolve_image_base(const void *s) { (void)s; return 0; }
void fft_diag_install(uintptr_t b) { (void)b; }
int fft_music_install(uintptr_t b) { (void)b; return 0; }
''')
        library = tmp / "adapter.so"
        subprocess.run([
            os.environ.get("CC", "cc"), "-std=gnu11", "-O2", "-Wall", "-Wextra",
            "-Werror", "-shared", "-fPIC", "-DFFT_DIAG", "-DFFT_RAW_BOUNDED",
            "-I", str(tmp), "-I", str(ROOT / "native/jni"),
            "-I", str(ROOT / "native/decoder"), str(source),
            str(ROOT / "native/decoder/decode_record.c"), "-lz", "-o", str(library)
        ], check=True)
        cls.library = c.CDLL(str(library))
        cls.decode = cls.library.fft_dat_decode_raw
        cls.decode.argtypes = [c.c_void_p, c.c_int, c.c_void_p, c.c_uint, c.c_size_t]
        cls.decode.restype = c.c_int

    def setUp(self):
        self.fixture = tempfile.TemporaryDirectory()
        self.addCleanup(self.fixture.cleanup)
        self.path = Path(self.fixture.name) / "base/g2d.dat"
        self.path.parent.mkdir()
        self.plain = random.Random(720).randbytes(CAPACITY)
        self.write_dat(self.plain)
        self.dat = c.create_string_buffer(24 + 256)
        c.memmove(c.byref(self.dat, 24), os.fsencode(self.path), len(os.fsencode(self.path)))
        self.guard = b"RAWGUARD"
        self.dst = c.create_string_buffer(self.guard + b"\xa5" * CAPACITY + self.guard,
                                         CAPACITY + 2 * len(self.guard))

    def write_dat(self, plain):
        record = struct.pack("<4I", 0, 2, len(plain), 0) + zlib.compress(plain)
        with self.path.open("wb") as stream:
            stream.truncate(22024016)
            stream.write(struct.pack("<8I", 0, 0, 32, 1269, 0, 0, 0, 0))
            stream.seek(65536)
            stream.write(record)
            for index in (845, 897, 975, 827, 1268):
                stream.seek(32 + index * 16)
                stream.write(struct.pack("<4I", 65536, len(record), 0, 0))

    def call(self, index=860, caller=0x2AFEEC, mode=0, dat=None):
        result = self.decode(self.dat if dat is None else dat, index,
                             c.byref(self.dst, len(self.guard)), mode, caller)
        self.assertEqual(self.dst.raw[:len(self.guard)], self.guard)
        self.assertEqual(self.dst.raw[-len(self.guard):], self.guard)
        return result

    def test_exact_capacity_both_sites_translated_and_identity_indices(self):
        for caller in (0x2AFEEC, 0x2AFF7C):
            for index in (860, 912, 990, 827, 1283):
                with self.subTest(caller=hex(caller), index=index):
                    self.assertEqual(self.call(index, caller), CAPACITY)
                    self.assertEqual(self.dst.raw[8:-8], self.plain)

    def test_gap_1130_1143_uses_minus_15_record_not_identity(self):
        # Live (28/12/2026, battle vs Bomb): index 1132 reached the RAW site
        # and was served record 1132 (an NPC sheet) instead of record 1117
        # (the monster sheet). Here record index-15 holds self.plain and the
        # identity record holds different bytes, so serving the wrong one is
        # detectable.
        wrong = random.Random(1132).randbytes(CAPACITY)
        good = struct.pack("<4I", 0, 2, CAPACITY, 0) + zlib.compress(self.plain)
        bad = struct.pack("<4I", 0, 2, CAPACITY, 0) + zlib.compress(wrong)
        good_at, bad_at = 65536, 65536 + 262144
        indices = [1129, *range(1130, 1144), 1144]
        with self.path.open("wb") as stream:
            stream.truncate(22024016)
            stream.write(struct.pack("<8I", 0, 0, 32, 1269, 0, 0, 0, 0))
            stream.seek(good_at)
            stream.write(good)
            stream.seek(bad_at)
            stream.write(bad)
            for index in indices:
                stream.seek(32 + (index - 15) * 16)
                stream.write(struct.pack("<4I", good_at, len(good), 0, 0))
                stream.seek(32 + index * 16)
                stream.write(struct.pack("<4I", bad_at, len(bad), 0, 0))
        for caller in (0x2AFEEC, 0x2AFF7C):
            for index in indices:
                with self.subTest(caller=hex(caller), index=index):
                    self.assertEqual(self.call(index, caller), CAPACITY)
                    self.assertEqual(self.dst.raw[8:-8], self.plain)

    def test_one_byte_short_preserves_error_and_destination(self):
        self.write_dat(self.plain + b"x")
        before = self.dst.raw
        for caller in (0x2AFEEC, 0x2AFF7C):
            with self.subTest(caller=hex(caller)):
                self.assertEqual(self.call(caller=caller), -1)
                self.assertEqual(self.dst.raw, before)

    def test_unverified_caller_and_mode_use_legacy(self):
        self.assertEqual(self.call(caller=0x2B00C4), -777)
        self.assertEqual(self.call(mode=10), -777)

    def test_other_path_uses_legacy(self):
        other = c.create_string_buffer(24 + 256)
        c.memmove(c.byref(other, 24), b"/base/autosave.dat", 18)
        self.assertEqual(self.call(dat=other), -777)

    def test_bad_index_and_truncated_file_fail(self):
        self.assertEqual(self.call(index=-1), -1)
        self.assertEqual(self.call(index=1269), -1)
        self.assertEqual(self.call(index=1284), -1)
        self.path.write_bytes(b"short")
        self.assertEqual(self.call(), -1)

    def test_invalid_table_and_record_extents_leave_destination_untouched(self):
        """Reject malformed metadata even when the backing file size is valid."""
        extent = self.path.stat().st_size
        before = self.dst.raw
        fields = [
            (8, (31, 1269)),             # table overlaps header
            (8, (extent - 16, 1269)),    # table extends beyond file
            (8, (32, 0xffffffff)),       # excessive entry count
            (32 + 845 * 16, (31, 16)),   # record starts inside header
            (32 + 845 * 16, (65536, 15)), # shorter than record header
            (32 + 845 * 16, (extent, 16)), # starts at EOF
            (32 + 845 * 16, (extent - 15, 16)), # one byte beyond EOF
            (32 + 845 * 16, (65536, 0xffffffff)), # huge field
            (32 + 845 * 16, (32, 16)),   # overlaps index table
        ]
        for position, values in fields:
            with self.subTest(position=position, values=values):
                self.write_dat(self.plain)
                with self.path.open("r+b") as stream:
                    stream.seek(position)
                    stream.write(struct.pack("<2I", *values))
                self.assertEqual(self.path.stat().st_size, extent)
                self.assertEqual(self.call(), -1)
                self.assertEqual(self.dst.raw, before)
        self.write_dat(self.plain)
        self.assertEqual(self.call(), CAPACITY)
        self.assertEqual(self.dst.raw[8:-8], self.plain)

    def test_record_ending_exactly_at_file_extent_is_accepted(self):
        """An exact boundary is valid; one byte beyond it is not."""
        record = struct.pack("<4I", 0, 2, len(self.plain), 0) + zlib.compress(self.plain)
        extent = self.path.stat().st_size
        with self.path.open("r+b") as stream:
            stream.seek(extent - len(record))
            stream.write(record)
            stream.seek(32 + 845 * 16)
            stream.write(struct.pack("<2I", extent - len(record), len(record)))
        self.assertEqual(self.path.stat().st_size, extent)
        self.assertEqual(self.call(), CAPACITY)
        self.assertEqual(self.dst.raw[8:-8], self.plain)
        before = self.dst.raw
        with self.path.open("r+b") as stream:
            stream.seek(32 + 845 * 16 + 4)
            stream.write(struct.pack("<I", len(record) + 1))
        self.assertEqual(self.call(), -1)
        self.assertEqual(self.dst.raw, before)

    def test_oversized_sparse_file_rejected_before_size_narrowing(self):
        """A file whose low 32 size bits match the fixture is still invalid."""
        expected_size = self.path.stat().st_size
        before = self.dst.raw
        with self.path.open("r+b") as stream:
            stream.truncate(expected_size + (1 << 32))
        self.assertEqual(self.path.stat().st_size, expected_size + (1 << 32))
        self.assertEqual(self.call(), -1)
        self.assertEqual(self.dst.raw, before)
        # Rejecting a malformed file must not poison a later valid read.
        self.write_dat(self.plain)
        self.assertEqual(self.call(), CAPACITY)
        self.assertEqual(self.dst.raw[8:-8], self.plain)


if __name__ == "__main__":
    unittest.main()
