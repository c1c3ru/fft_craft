"""#738: AppEngine_FrameStep's switch(m_iMode) (0x2b1790) reads m_iMode
(0x19db20c) at 0x2b1818 and dispatches through a 9-entry jump table
(0x2b1828, modes 0-8). Mode 7 has no case body, and any value outside 0-8
falls through to the very same default block (0x2b199c) that calls
exit(-1) at 0x2b19a0 -- confirmed by direct disassembly of the pinned
ELF (see docs/RE_BLUE_SCREEN_INVESTIGATION.md, addendum).

That exit call site cannot be hooked safely: the instruction right after
it (0x2b19a4) is the entry of an unrelated basic block reached only from
a separate branch, so a hook that merely "returns instead of exiting"
would fall into code built for different register state. dat_android.c
instead sanitizes m_iMode before the dispatch ever reads it, wrapping
CAPP_INFO::GetDeviceType (0x2b0424) -- the last call AppEngine_FrameStep
makes unconditionally before that point.

ElfGroundTruth cross-checks the three hard-coded addresses the hook
relies on against the real pinned ELF, independent of (not reusing) the
disassembly that originally found them. FrameModeGuard compiles the REAL
dat_android.c, exactly as test_dat_raw_adapter.py's RawAdapter does, and
calls frame_mode_guard directly through a tiny test-only exported
trampoline (the hook itself is `static`, like the project's other
wrappers). No device/emulator execution is claimed either way.
"""
import ctypes as c
import os
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[2]
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"
GET_DEVICE_TYPE_ADDR = 0x2B0424
GUARD_SITE_ADDR = 0x2B17E4
M_IMODE_ADDR = 0x19DB20C
# AppEngine_FrameStep itself (.dynsym size 604 = 0x25c); GetDeviceType is
# called from elsewhere too, so the "only call site" check below is scoped
# to this function, not the whole ELF.
FRAME_STEP_ADDR = 0x2B1790
FRAME_STEP_SIZE = 0x25C


def _dynsym_addr(name):
    with ELF.open("rb") as f:
        elf = ELFFile(f)
        dynsym = elf.get_section_by_name(".dynsym")
        for sym in dynsym.iter_symbols():
            if sym.name == name:
                return sym["st_value"]
    return None


def _bl_target(word_addr, data):
    word, = struct.unpack_from("<I", data, word_addr)
    if word >> 24 != 0xEB:
        return None
    offset = word & 0xFFFFFF
    if offset & 0x800000:
        offset -= 1 << 24
    return word_addr + 8 + offset * 4


class ElfGroundTruth(unittest.TestCase):
    def test_get_device_type_symbol_address(self):
        self.assertEqual(_dynsym_addr("_ZN9CAPP_INFO13GetDeviceTypeEv"),
                          GET_DEVICE_TYPE_ADDR)

    def test_m_imode_symbol_address(self):
        self.assertEqual(_dynsym_addr("m_iMode"), M_IMODE_ADDR)

    def test_get_device_type_symbol_size_matches_assumed_function_span(self):
        with ELF.open("rb") as f:
            elf = ELFFile(f)
            dynsym = elf.get_section_by_name(".dynsym")
            for sym in dynsym.iter_symbols():
                if sym.name == "_Z19AppEngine_FrameStepv":
                    self.assertEqual(sym["st_value"], FRAME_STEP_ADDR)
                    self.assertEqual(sym["st_size"], FRAME_STEP_SIZE)
                    return
        self.fail("_Z19AppEngine_FrameStepv not found in .dynsym")

    def test_guard_site_is_the_only_call_to_get_device_type_inside_frame_step(self):
        data = ELF.read_bytes()
        found = {at for at in range(FRAME_STEP_ADDR,
                                     FRAME_STEP_ADDR + FRAME_STEP_SIZE, 4)
                 if _bl_target(at, data) == GET_DEVICE_TYPE_ADDR}
        self.assertEqual(found, {GUARD_SITE_ADDR})


class FrameModeGuard(unittest.TestCase):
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
int get_device_type_calls;
int get_device_type_return;
int original_get_device_type(void *s) {
    (void)s; get_device_type_calls++; return get_device_type_return;
}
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
int test_frame_mode_guard(void *self) { return frame_mode_guard(self); }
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
        cls.guard = cls.library.test_frame_mode_guard
        cls.guard.argtypes = [c.c_void_p]
        cls.guard.restype = c.c_int
        cls.m_iMode = c.c_int32.in_dll(cls.library, "m_iMode")
        cls.calls = c.c_int.in_dll(cls.library, "get_device_type_calls")
        cls.ret = c.c_int.in_dll(cls.library, "get_device_type_return")

    def setUp(self):
        self.calls.value = 0
        self.ret.value = 0

    def test_valid_modes_are_left_unchanged(self):
        # 0-8 all have real case bodies except 7 (see dat_android.c comment).
        for mode in (0, 1, 2, 3, 4, 5, 6, 8):
            with self.subTest(mode=mode):
                self.m_iMode.value = mode
                self.guard(None)
                self.assertEqual(self.m_iMode.value, mode)

    def test_mode_seven_has_no_case_and_is_clamped_to_zero(self):
        self.m_iMode.value = 7
        self.guard(None)
        self.assertEqual(self.m_iMode.value, 0)

    def test_out_of_range_values_are_clamped_to_zero(self):
        for mode in (9, 100, -1, -100):
            with self.subTest(mode=mode):
                self.m_iMode.value = mode
                self.guard(None)
                self.assertEqual(self.m_iMode.value, 0)

    def test_original_get_device_type_is_always_called_once(self):
        self.m_iMode.value = 3
        self.guard(None)
        self.assertEqual(self.calls.value, 1)

    def test_original_return_value_is_preserved_regardless_of_m_imode(self):
        for mode, expected in ((3, 42), (7, 42), (100, 1)):
            with self.subTest(mode=mode):
                self.ret.value = expected
                self.m_iMode.value = mode
                self.assertEqual(self.guard(None), expected)


if __name__ == "__main__":
    unittest.main()
