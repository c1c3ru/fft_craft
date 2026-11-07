"""T25 (RE_COMPLETUDE_TASKS.md) vertical slice: differential test of the
real CSOUND_IF::SetEnable(int)/Suspend()/Resume() ARM bodies
(0xba39c/0xba310/0xba354) against compiled, independent C
reimplementations (c-models/t25_csoundif_suspend_resume.c).

Suspend/Resume's own `bl` to the unnamed "GetEnable" helper
(0xba308, `ldr r0,[r0,#8]; bx lr`) IS stubbed too -- the harness
requires an explicit stub_calls entry for ANY address outside the
declared [start,end) range, even a real one-line accessor inside the
same .text (confirmed by the same rule that applies to every other
slice in this project; a real `.text` address is never implicitly
allowed to execute just because its page happens to already be
mapped). The stub replicates its now-confirmed exact behavior
(return this+0x8) rather than treating it as an opaque unknown, since
this slice establishes that behavior itself. CSOUND_IF_SL::
EngineSuspend/EngineResume (the real sub-calls) are ALSO stubbed via
callables.
"""
import ctypes
import subprocess
import tempfile
import unittest
from pathlib import Path

import differential_harness as dh

DIR = Path(__file__).resolve().parent
SO = DIR.parents[1] / "src/lib/armeabi/libgl2jni.so"

GET_ENABLE_ADDR = 0xba308
ENGINE_SUSPEND_ADDR = 0xbb944
ENGINE_RESUME_ADDR = 0xbb97c

THIS_ADDR = 0x600000
STRUCT_SIZE = 0x120


def _pack32(value: int) -> bytes:
    return (value & 0xffffffff).to_bytes(4, "little")


def _build_this(type_, sl_value, enabled, suspend_state):
    buf = bytearray(STRUCT_SIZE)
    buf[0x0:0x4] = _pack32(type_)
    buf[0x4:0x8] = _pack32(sl_value)
    buf[0x8:0xc] = _pack32(enabled)
    buf[0x11c:0x120] = _pack32(suspend_state)
    return bytes(buf)


def build_model(output: Path):
    subprocess.run(
        ["cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
         "-shared", "-fPIC", str(DIR / "c-models/t25_csoundif_suspend_resume.c"),
         "-o", str(output)],
        check=True, capture_output=True,
    )
    lib = ctypes.CDLL(str(output))
    lib.CSOUND_IF_SetEnable_model.argtypes = [ctypes.c_void_p, ctypes.c_int32]
    lib.CSOUND_IF_SetEnable_model.restype = None
    lib.CSOUND_IF_Suspend_model.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.CSOUND_IF_Suspend_model.restype = None
    lib.CSOUND_IF_Resume_model.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.CSOUND_IF_Resume_model.restype = None
    return lib


def run_original_set_enable(initial_struct, flag):
    res = dh.run_original(
        SO, 0xba39c, 0xba39c + 8, {"r0": THIS_ADDR, "r1": flag},
        buffers=[dh.MemoryBuffer("this", THIS_ADDR, initial_struct)],
    )
    return res


def run_original_suspend_resume(start, size, struct_bytes, engine_addr, reached):
    def get_enable_stub(uc):
        from unicorn.arm_const import UC_ARM_REG_R0
        this_ptr = uc.reg_read(UC_ARM_REG_R0)
        return int.from_bytes(uc.mem_read(this_ptr + 8, 4), "little")

    def engine_stub(uc):
        from unicorn.arm_const import UC_ARM_REG_R0
        reached.append(uc.reg_read(UC_ARM_REG_R0))
        return 0

    res = dh.run_original(
        SO, start, start + size, {"r0": THIS_ADDR},
        buffers=[dh.MemoryBuffer("this", THIS_ADDR, struct_bytes)],
        stub_calls={GET_ENABLE_ADDR: get_enable_stub, engine_addr: engine_stub},
    )
    return res


SUSPEND_CASES = [
    # (type_, sl_value, enabled, suspend_state)
    (0, 0x12345678, 0, 0),          # not enabled -> early return, nothing changes
    (1, 0x12345678, 1, 0),          # enabled, type != 4 -> set suspend_state=1, no engine call
    (4, 0x87654321, 1, 0),          # enabled, type == 4 -> EngineSuspend called, suspend_state=1
    (4, 0x87654321, 1, 1),          # already suspended -> early return
]

RESUME_CASES = [
    (0, 0x12345678, 0, 1),          # not enabled -> early return
    (1, 0x12345678, 1, 0),          # enabled but suspend_state==0 -> early return (nothing to resume)
    (1, 0x12345678, 1, -1),         # enabled, suspend_state==-1 -> early return (unsigned boundary)
    (1, 0x12345678, 1, 1),          # enabled, suspend_state==1, type != 4 -> resume, no engine call
    (4, 0x87654321, 1, 1),          # enabled, type == 4 -> EngineResume called, suspend_state=0
]


class CsoundIfSuspendResumeDifferentialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.lib = build_model(Path(cls.temp.name) / "model.so")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_set_enable_writes_only_offset_0x8(self):
        for flag in (0, 1, -1, 0x7fffffff):
            with self.subTest(flag=flag):
                struct_bytes = _build_this(type_=4, sl_value=0x11112222, enabled=0xaaaaaaaa, suspend_state=5)
                res = run_original_set_enable(struct_bytes, flag)
                self.assertTrue(res.ok, res.error)
                final = res.final_buffers["this"]
                self.assertEqual(int.from_bytes(final[0x8:0xc], "little"), flag & 0xffffffff)
                self.assertEqual(final[:0x8], struct_bytes[:0x8])
                self.assertEqual(final[0xc:], struct_bytes[0xc:])

    def test_suspend_matches_for_every_case(self):
        for type_, sl_value, enabled, suspend_state in SUSPEND_CASES:
            with self.subTest(type=type_, enabled=enabled, suspend_state=suspend_state):
                struct_bytes = _build_this(type_, sl_value, enabled, suspend_state)
                reached = []
                res = run_original_suspend_resume(0xba310, 68, struct_bytes, ENGINE_SUSPEND_ADDR, reached)
                self.assertTrue(res.ok, res.error)

                model_struct = (ctypes.c_uint8 * STRUCT_SIZE)(*struct_bytes)
                model_reached = []
                cb = ctypes.CFUNCTYPE(None, ctypes.c_void_p)(
                    lambda sl: model_reached.append(ctypes.cast(sl, ctypes.c_void_p).value))
                self.lib.CSOUND_IF_Suspend_model(model_struct, cb)

                self.assertEqual(res.final_buffers["this"], bytes(model_struct))
                self.assertEqual(len(reached), len(model_reached))
                if reached:
                    self.assertEqual(reached[0] & 0xffffffff, sl_value & 0xffffffff)

    def test_resume_matches_for_every_case(self):
        for type_, sl_value, enabled, suspend_state in RESUME_CASES:
            with self.subTest(type=type_, enabled=enabled, suspend_state=suspend_state):
                struct_bytes = _build_this(type_, sl_value, enabled, suspend_state)
                reached = []
                res = run_original_suspend_resume(0xba354, 72, struct_bytes, ENGINE_RESUME_ADDR, reached)
                self.assertTrue(res.ok, res.error)

                model_struct = (ctypes.c_uint8 * STRUCT_SIZE)(*struct_bytes)
                model_reached = []
                cb = ctypes.CFUNCTYPE(None, ctypes.c_void_p)(
                    lambda sl: model_reached.append(ctypes.cast(sl, ctypes.c_void_p).value))
                self.lib.CSOUND_IF_Resume_model(model_struct, cb)

                self.assertEqual(res.final_buffers["this"], bytes(model_struct))
                self.assertEqual(len(reached), len(model_reached))

    def test_fault_injection_resume_boundary_is_unsigned(self):
        # suspend_state == -1 must ALSO early-return (not just 0),
        # confirming the real `bls` comparison is unsigned on
        # (suspend_state+1), not a simple "== 0" check. A model using
        # a signed `<= 0` check on the original value would wrongly
        # treat -1 as "not 0" and proceed.
        struct_bytes = _build_this(type_=4, sl_value=0x1, enabled=1, suspend_state=-1)
        reached = []
        res = run_original_suspend_resume(0xba354, 72, struct_bytes, ENGINE_RESUME_ADDR, reached)
        self.assertTrue(res.ok, res.error)
        self.assertEqual(len(reached), 0)
        final_state = int.from_bytes(res.final_buffers["this"][0x11c:0x120], "little")
        self.assertEqual(final_state, 0xffffffff)  # unchanged (-1)


if __name__ == "__main__":
    unittest.main()
