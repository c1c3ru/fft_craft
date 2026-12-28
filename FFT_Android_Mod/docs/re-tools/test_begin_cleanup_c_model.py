#!/usr/bin/env python3
"""Tests for c-models/begin_cleanup_model.c (classe
`single_known_callee_branched_v1`, spec 2026-12-25, AC4): the
independent C reference model must agree with the real execution of
`__cxa_begin_cleanup` (0x2ca195, 60 bytes, Thumb) under Unicorn on all
7 differ scenarios S1-S7.

Method: compile the model (via `c-models/begin_cleanup_driver.c`,
which #includes it) with gcc -std=c11 -Wall -Wextra, run the differ's
`_run_case` for the Unicorn ground truth of each case in
`begin_cleanup_differ.CASES`, and compare the model against the real
run -- path, instruction count, stub call, final registers, written
bytes, the ordered data stores, and the five named fields of each
final buffer. The differ itself never invokes the model (its
expectations are computed in Python), so this test is the only thing
that verifies AC4 ("0 divergences") -- that is the point: the
independent review of 2026-12-25 found E2 exactly because no test
executed the model (it diverged in S6: 6/7, not 7/7).

The E2 regression is pinned explicitly in
`test_s6_sentinel_slot_proves_returned_pointer_load`: with the
differ's exact S6 inputs (slot 0x5EED5EED, ret_slot 0xAAAAAAAA, stub
returns P_in), the P4 load reads [ret_ptr, #8] = OBJ.slot, so
OBJ.saved must be 0x5EED5EED -- the pre-fix model said 0xAAAAAAAA.

These tests run against the real ELF (src/lib/armeabi/libgl2jni.so);
the positive cases never build invented bytes. No test touches
semantic-certificates.json and none creates a certificate. The
compile is skipped (not failed) when gcc is absent.
"""
import re
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

import begin_cleanup_differ as bc

SO = Path(__file__).resolve().parents[2] / "src/lib/armeabi/libgl2jni.so"
C_MODELS = Path(__file__).resolve().parent / "c-models"
DRIVER = C_MODELS / "begin_cleanup_driver.c"

# (path, instructions) per scenario, from spec §3.3 / bc.CASES.
PATH_OF_INSTRUCTIONS = {11: 1, 15: 2, 19: 3, 23: 4}
# OBJ/RET field offsets (relative to the buffer base = pointer - 0x1c).
_OFF_SAVED = 0x00
_OFF_COUNTER = 0x04
_OFF_WORD0 = 0x1C
_OFF_WORD1 = 0x20
_OFF_SLOT = 0x24

# %#x prints 0 as "0" (no 0x prefix), so every hex field accepts
# either form.
_HEX = r"(?:0x[0-9a-f]+|0)"
_LINE_RE = re.compile(
    rf"^ok=1 path=(?P<path>\d+) instr=(?P<instr>\d+) "
    rf"stub_calls=(?P<stub_calls>\d+) stub_arg=(?P<stub_arg>{_HEX}) "
    rf"r0=(?P<r0>\d+) r4=(?P<r4>{_HEX}) sp=(?P<sp>{_HEX}) "
    rf"written=(?P<written>\d+) writes=(?P<writes>[^ ]*) "
    rf"obj_saved=(?P<obj_saved>{_HEX}) "
    rf"obj_counter=(?P<obj_counter>{_HEX}) "
    rf"obj_word0=(?P<obj_word0>{_HEX}) "
    rf"obj_word1=(?P<obj_word1>{_HEX}) "
    rf"obj_slot=(?P<obj_slot>{_HEX}) "
    rf"ret_saved=(?P<ret_saved>{_HEX}) "
    rf"ret_counter=(?P<ret_counter>{_HEX}) "
    rf"ret_word0=(?P<ret_word0>{_HEX}) "
    rf"ret_word1=(?P<ret_word1>{_HEX}) "
    rf"ret_slot=(?P<ret_slot>{_HEX})$"
)
_WRITE_RE = re.compile(rf"({_HEX})=({_HEX})")


def _model_argv(case):
    """Model inputs for one differ case, exactly as `_run_case`
    sets the buffers up: OBJ saved 0xBBBBBBBB, RET saved 0xCCCCCCCC,
    RET counter 0, RET word0/word1 0x11111111/0x22222222."""
    (_name, word0, word1, counter, slot, ret_slot, stub_return,
     _instructions, _written) = case
    return [hex(v) for v in (
        bc.P_IN, word0, word1, counter, slot, 0xBBBBBBBB,
        stub_return, ret_slot, 0xCCCCCCCC, 0, 0x11111111, 0x22222222,
        bc.R4_SENTINEL, bc.SP_INITIAL)]


def _parse_model_output(text):
    match = _LINE_RE.match(text.strip())
    if not match:
        raise AssertionError(f"unparsable model output: {text!r}")
    out = {k: int(v, 0) for k, v in match.groupdict().items()
           if k != "writes"}
    out["writes"] = [(int(a, 0), int(v, 0))
                     for a, v in _WRITE_RE.findall(match.group("writes"))]
    return out


class CModelAgreementTests(unittest.TestCase):
    binary = None
    compile_stderr = None

    @classmethod
    def setUpClass(cls):
        if shutil.which("gcc") is None:
            raise unittest.SkipTest("gcc not available")
        cls._tmp = tempfile.TemporaryDirectory()
        cls.binary = Path(cls._tmp.name) / "begin_cleanup_driver"
        proc = subprocess.run(
            ["gcc", "-std=c11", "-Wall", "-Wextra", "-O2",
             "-o", str(cls.binary), str(DRIVER)],
            capture_output=True, text=True, timeout=120)
        cls.compile_stderr = proc.stderr
        if proc.returncode != 0:
            raise AssertionError(
                f"gcc failed (rc={proc.returncode}): {proc.stderr}")

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "_tmp"):
            cls._tmp.cleanup()

    def test_compiles_warning_free(self):
        # -Wall -Wextra must stay silent: a warning here is a defect
        # in the model, not noise.
        self.assertEqual(self.compile_stderr, "")

    def _model_and_unicorn(self, case):
        """(model dict, Unicorn ExecutionResult, recorder, extra)
        for one differ case."""
        proc = subprocess.run(
            [str(self.binary)] + _model_argv(case),
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        model = _parse_model_output(proc.stdout)
        comparison, original, recorder, extra = bc._run_case(SO, *case)
        self.assertTrue(comparison["match"], comparison)
        self.assertTrue(original.ok, original.error)
        return model, original, recorder, extra

    def _assert_model_matches_unicorn(self, case):
        name = case[0]
        model, original, recorder, extra = self._model_and_unicorn(case)
        instructions = case[7]
        self.assertEqual(model["path"], PATH_OF_INSTRUCTIONS[instructions],
                         name)
        self.assertEqual(model["instr"], original.instructions_executed,
                         name)
        self.assertEqual(model["stub_calls"], 1, name)
        self.assertEqual(model["stub_arg"], bc.P_IN, name)
        self.assertEqual(len(recorder.calls), 1, name)
        self.assertEqual(recorder.calls[0]["ptr"], bc.P_IN, name)
        self.assertEqual(model["r0"], original.registers["r0"], name)
        self.assertEqual(model["r4"], original.registers["r4"], name)
        self.assertEqual(model["sp"], original.registers["sp"], name)
        self.assertEqual(model["written"], extra["written_bytes"], name)
        # Ordered data stores: the Unicorn write log minus the stack
        # push (the model lists data stores only; the push is counted
        # in written_bytes, not in writes).
        data_writes = [
            (addr, struct.unpack("<I", data)[0])
            for addr, data in original.memory_writes
            if (bc.OBJ <= addr < bc.OBJ + bc.OBJ_SIZE
                or bc.RET <= addr < bc.RET + bc.OBJ_SIZE)
        ]
        self.assertEqual(model["writes"], data_writes, name)
        # Final buffers, five named fields each (the rest of the
        # 0x28 B buffer is carried over unchanged by the wrapper).
        # obj_final is always the OBJ buffer; ret_final is the buffer
        # at the stub-returned pointer -- the OBJ buffer itself on
        # the identity return (S1-S6), the RET buffer only when the
        # stub returns a distinct pointer (S7). The harness RET
        # buffer is never touched on the identity return.
        ret_buf = "OBJ" if case[6] == bc.P_IN else "RET"
        for buf, prefix in (("OBJ", "obj"), (ret_buf, "ret")):
            final = original.final_buffers[buf]
            for field, off in (("saved", _OFF_SAVED),
                               ("counter", _OFF_COUNTER),
                               ("word0", _OFF_WORD0),
                               ("word1", _OFF_WORD1),
                               ("slot", _OFF_SLOT)):
                self.assertEqual(
                    model[f"{prefix}_{field}"],
                    struct.unpack_from("<I", final, off)[0],
                    f"{name} {buf}.{field}")

    def test_model_agrees_with_unicorn_on_all_scenarios(self):
        # AC4: 0 divergences across S1-S7.
        self.assertEqual(len(bc.CASES), 7)
        for case in bc.CASES:
            with self.subTest(case=case[0]):
                self._assert_model_matches_unicorn(case)

    def test_s6_sentinel_slot_proves_returned_pointer_load(self):
        # E2 regression pin: S6 has slot 0x5EED5EED and ret_slot
        # 0xAAAAAAAA with the stub returning P_in. The P4 load reads
        # [ret_ptr, #8] = OBJ.slot, so OBJ.saved must be the sentinel
        # -- the pre-fix model returned ret_slot (0xAAAAAAAA).
        case = next(c for c in bc.CASES if c[0] == "S6_sentinel_slot")
        model, original, _recorder, _extra = self._model_and_unicorn(case)
        self.assertEqual(model["obj_saved"], 0x5EED5EED, model)
        self.assertEqual(
            struct.unpack_from("<I", original.final_buffers["OBJ"],
                               _OFF_SAVED)[0], 0x5EED5EED)
        self.assertEqual(model["writes"][1], (bc.P_IN - 0x1C, 0x5EED5EED),
                         model)


if __name__ == "__main__":
    unittest.main()
