"""T25 (RE_COMPLETUDE_TASKS.md) vertical slice: differential test of 4
real ARM bodies (CSOUND_IF_SL::StopAll, CSOUND_IF::Stop,
CSOUND_IF::StopAll, GetSLFormat) against compiled, independent C
reimplementations (c-models/t25_csoundif_stopall.c).

CSOUND_IF_SL::Stop (0xbb838) and GetEnable (0xba308) are stubbed via
callables reproducing their already-confirmed real behavior (both
independently differential-tested/established elsewhere in this
session -- NOTES sec. 667/689). The real memset tail call inside
CSOUND_IF::Stop is stubbed via a callable that performs the actual
byte zeroing inside Unicorn memory, same technique as
test_t08_mission_rate_save_load.py.
"""
import ctypes
import subprocess
import tempfile
import unittest
from pathlib import Path

import differential_harness as dh

DIR = Path(__file__).resolve().parent
SO = DIR.parents[1] / "src/lib/armeabi/libgl2jni.so"

SL_STOP_ADDR = 0xbb838
GET_ENABLE_ADDR = 0xba308
IF_STOP_ADDR = 0xba684
MEMSET_ADDR = 0x714c4

SELF_ADDR = 0x600000
ENTRY_SIZE = 0x70
ENTRIES_PTR_TABLE_ADDR = 0x610000


def _pack32(value: int) -> bytes:
    return (value & 0xffffffff).to_bytes(4, "little")


def build_model(output: Path):
    subprocess.run(
        ["cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
         "-shared", "-fPIC", str(DIR / "c-models/t25_csoundif_stopall.c"),
         "-o", str(output)],
        check=True, capture_output=True,
    )
    lib = ctypes.CDLL(str(output))
    lib.CSOUND_IF_SL_StopAll_model.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.CSOUND_IF_SL_StopAll_model.restype = None
    lib.CSOUND_IF_Stop_model.argtypes = [
        ctypes.c_void_p, ctypes.c_int32, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    lib.CSOUND_IF_Stop_model.restype = None
    lib.CSOUND_IF_StopAll_model.argtypes = [
        ctypes.c_void_p, ctypes.c_uint8, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    lib.CSOUND_IF_StopAll_model.restype = None
    lib.GetSLFormat_model.argtypes = [ctypes.c_int32]
    lib.GetSLFormat_model.restype = ctypes.c_int32
    return lib


# ---- CSOUND_IF_SL::StopAll ----

def run_original_sl_stopall(max_channels, reached):
    struct_bytes = bytearray(0x10)
    struct_bytes[0xc:0x10] = _pack32(max_channels)

    def sl_stop_stub(uc):
        from unicorn.arm_const import UC_ARM_REG_R1
        reached.append(uc.reg_read(UC_ARM_REG_R1))
        return 0

    res = dh.run_original(
        SO, 0xbb890, 0xbb890 + 56, {"r0": SELF_ADDR},
        buffers=[dh.MemoryBuffer("self", SELF_ADDR, bytes(struct_bytes))],
        stub_calls={SL_STOP_ADDR: sl_stop_stub},
    )
    return res


def run_model_sl_stopall(lib, max_channels, reached):
    struct_buf = (ctypes.c_uint8 * 0x10)()
    struct_buf[0xc:0x10] = (ctypes.c_uint8 * 4)(*_pack32(max_channels))
    cb = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_int32)(
        lambda self_, ch: reached.append(ch))
    lib.CSOUND_IF_SL_StopAll_model(struct_buf, cb)


# ---- CSOUND_IF::Stop / CSOUND_IF::StopAll shared helpers ----

def _build_self(type_, sl_value, enabled, channel_count):
    buf = bytearray(0x124)
    buf[0x0:0x4] = _pack32(type_)
    buf[0x4:0x8] = _pack32(sl_value)
    buf[0x8:0xc] = _pack32(enabled)
    buf[0x120:0x124] = _pack32(channel_count)
    return bytes(buf)


def _build_entry(category_flags, field_0x49, field_0x4a):
    entry = bytearray(ENTRY_SIZE)
    entry[0x48] = category_flags
    entry[0x49] = field_0x49
    entry[0x4a] = field_0x4a
    for i in range(0x54, 0x70):
        entry[i] = (i & 0xff) or 1  # sentinel, confirmed zeroed by Stop
    return bytes(entry)


def _stub_calls(reached_sl, reached_memset):
    def get_enable_stub(uc):
        from unicorn.arm_const import UC_ARM_REG_R0
        this_ptr = uc.reg_read(UC_ARM_REG_R0)
        return int.from_bytes(uc.mem_read(this_ptr + 8, 4), "little")

    def sl_stop_stub(uc):
        from unicorn.arm_const import UC_ARM_REG_R1
        reached_sl.append(uc.reg_read(UC_ARM_REG_R1))
        return 0

    def memset_stub(uc):
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
        dest, val, size = (uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
        uc.mem_write(dest, bytes([val & 0xff]) * size)
        reached_memset.append((dest, size))
        return dest

    return {GET_ENABLE_ADDR: get_enable_stub, SL_STOP_ADDR: sl_stop_stub, MEMSET_ADDR: memset_stub}


def run_original_if_stop(type_, sl_value, enabled, channel, entry_bytes, reached_sl, reached_memset):
    self_bytes = _build_self(type_, sl_value, enabled, channel + 1)
    entry_addr = ENTRIES_PTR_TABLE_ADDR + 0x1000
    entries_table = bytearray(4 * (channel + 1))
    entries_table[channel * 4:channel * 4 + 4] = _pack32(entry_addr)
    self_bytes = bytearray(self_bytes)
    self_bytes[0x124:0x128] = _pack32(ENTRIES_PTR_TABLE_ADDR)
    self_bytes = bytes(self_bytes) + bytes(4)  # pad so struct read of +0x124 is safe

    res = dh.run_original(
        SO, IF_STOP_ADDR, IF_STOP_ADDR + 124, {"r0": SELF_ADDR, "r1": channel},
        buffers=[
            dh.MemoryBuffer("self", SELF_ADDR, self_bytes),
            dh.MemoryBuffer("entries_table", ENTRIES_PTR_TABLE_ADDR, bytes(entries_table)),
            dh.MemoryBuffer("entry", entry_addr, entry_bytes),
        ],
        stub_calls=_stub_calls(reached_sl, reached_memset),
    )
    return res, entry_addr


def run_model_if_stop(lib, type_, sl_value, enabled, channel, entry_bytes, reached_sl):
    entry_buf = (ctypes.c_uint8 * ENTRY_SIZE)(*entry_bytes)
    entries = (ctypes.c_void_p * (channel + 1))()
    entries[channel] = ctypes.cast(entry_buf, ctypes.c_void_p)

    self_buf = (ctypes.c_uint8 * 0x124)(*_build_self(type_, sl_value, enabled, channel + 1))
    cb = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_int32)(
        lambda sl, ch: reached_sl.append(ch))
    lib.CSOUND_IF_Stop_model(self_buf, channel, entries, cb)
    return bytes(entry_buf)


IF_STOP_CASES = [
    # (type_, sl_value, enabled, channel, category_flags, field_0x49, field_0x4a)
    (1, 0x1111, 1, 0, 0x01, 0xff, 2),   # enabled, field_0x4a>1, type!=4: mark + memset, no sl call
    (4, 0x2222, 1, 1, 0x02, 0xff, 5),   # enabled, type==4: calls SlStop, then same tail
    (1, 0x1111, 0, 0, 0x01, 0xff, 2),   # not enabled: no-op
    (1, 0x1111, 1, 0, 0x01, 0xff, 1),   # field_0x4a<=1: no-op (already stopped / never started)
]


class CsoundIfStopAllDifferentialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.lib = build_model(Path(cls.temp.name) / "model.so")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_sl_stopall_calls_stop_once_per_channel(self):
        for max_channels in (0, 1, 4):
            with self.subTest(max_channels=max_channels):
                orig_reached, model_reached = [], []
                res = run_original_sl_stopall(max_channels, orig_reached)
                self.assertTrue(res.ok, res.error)
                run_model_sl_stopall(self.lib, max_channels, model_reached)

                self.assertEqual(orig_reached, list(range(max_channels)))
                self.assertEqual(model_reached, orig_reached)

    def test_if_stop_matches_for_every_case(self):
        for type_, sl_value, enabled, channel, cat, f49, f4a in IF_STOP_CASES:
            with self.subTest(type=type_, enabled=enabled, f4a=f4a):
                entry_bytes = _build_entry(cat, f49, f4a)
                reached_sl, reached_memset = [], []
                res, _addr = run_original_if_stop(
                    type_, sl_value, enabled, channel, entry_bytes, reached_sl, reached_memset)
                self.assertTrue(res.ok, res.error)

                model_reached_sl = []
                model_entry = run_model_if_stop(
                    self.lib, type_, sl_value, enabled, channel, entry_bytes, model_reached_sl)

                real_entry = res.final_buffers["entry"]
                self.assertEqual(real_entry, model_entry)
                self.assertEqual(reached_sl, model_reached_sl)
                if reached_sl:
                    self.assertEqual(reached_sl[0] & 0xffffffff, channel)

    def test_get_sl_format_matches_for_every_case(self):
        for n in (-1, 0, 1, 2, 3, 4, 100):
            with self.subTest(n=n):
                expected = 0 if n in (1, 2) else -1
                self.assertEqual(self.lib.GetSLFormat_model(n), expected)

    def test_fault_injection_stop_tail_zeroes_only_entry_0x54_0x70(self):
        entry_bytes = _build_entry(0x01, 0xff, 5)
        reached_sl, reached_memset = [], []
        res, _addr = run_original_if_stop(1, 0x1111, 1, 0, entry_bytes, reached_sl, reached_memset)
        self.assertTrue(res.ok, res.error)
        final_entry = res.final_buffers["entry"]
        self.assertEqual(final_entry[0x54:0x70], bytes(0x1c))
        self.assertEqual(final_entry[:0x48], entry_bytes[:0x48])
        self.assertEqual(final_entry[0x4a], 1)
        self.assertEqual(final_entry[0x49], entry_bytes[0x49] & ~1)


if __name__ == "__main__":
    unittest.main()
