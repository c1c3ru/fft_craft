"""Tests for the T06.570 direct callee microexecution (issue #570).

Executes the ORIGINAL bytes of the delete veneer 0x2ce07c and of operator
new 0x2c99b4 in Unicorn, with every external transfer replaced by an
explicit recorded stub. No real heap, libc or unwinder is executed; the
limits are asserted as part of the recorded cases, not hidden.
"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import b01_overlap_elf_evidence as original
import t06_570_callee_microexec as microexec

ELF = Path(__file__).resolve().parents[2] / "src/lib/armeabi/libgl2jni.so"


class CalleeMicroexecTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if original.sha256(ELF) != original.PINNED_ELF_SHA:
            raise AssertionError("Wrong ELF file in T06.570 tests")
        cls.source = ELF.open("rb")
        from elftools.elf.elffile import ELFFile
        cls.elf = ELFFile(cls.source)

    @classmethod
    def tearDownClass(cls):
        cls.source.close()

    def test_elf_sha_pinned(self):
        self.assertEqual(microexec.PINNED_ELF_SHA, original.PINNED_ELF_SHA)

    def test_free_veneer_resolves_to_plt_free(self):
        chain = microexec.verify_veneer_chain(
            self.elf, self.source, microexec.FREE_VENEER,
            microexec.FREE_PLT, "free")
        self.assertEqual(chain["imported_symbol"], "free")
        self.assertEqual(chain["plt_stub"], "0x000714dc")

    def test_malloc_veneer_resolves_to_plt_malloc(self):
        chain = microexec.verify_veneer_chain(
            self.elf, self.source, microexec.MALLOC_VENEER,
            microexec.MALLOC_PLT, "malloc")
        self.assertEqual(chain["imported_symbol"], "malloc")
        self.assertEqual(chain["plt_stub"], "0x000714e8")

    def test_new_body_direct_call_set(self):
        body = microexec.verify_new_body(self.elf, self.source)
        self.assertEqual(body["direct_calls"], {
            "0x002c99ba": "0x002c99a0", "0x002c99c6": "0x002ce06c",
            "0x002c99d2": "0x002c8ee4", "0x002c99d8": "0x002c9954",
            "0x002c99e6": "0x002c8f60", "0x002c99ee": "0x002ca114",
            "0x002c99f2": "0x002ca214"})
        self.assertIn("blx r0", body["indirect_call"])

    def test_free_veneer_forwards_pointer_once(self):
        case = microexec.case_free_veneer(
            self.elf, self.source, microexec.SCRATCH_PTR)
        self.assertEqual(case["free_calls"], 1)
        self.assertEqual(case["free_arg_r0"], "0x60000000")
        self.assertTrue(case["returned_to_sentinel"])
        self.assertTrue(case["sp_r3_preserved"])
        self.assertFalse(case["real_free_executed"])

    def test_free_veneer_zero_pointer_still_calls(self):
        case = microexec.case_free_veneer(self.elf, self.source, 0)
        self.assertEqual(case["free_calls"], 1)
        self.assertEqual(case["free_arg_r0"], "0x00000000")

    def test_new_success_path_forwards_malloc_result(self):
        case = microexec.case_new_malloc_ok(self.elf, self.source, 64)
        self.assertEqual(case["malloc_calls"], 1)
        self.assertEqual(case["malloc_arg_r0"], 64)
        self.assertEqual(case["returned_r0"], "0x60000000")
        self.assertTrue(case["returned_to_sentinel"])
        self.assertTrue(case["sp_r4_preserved"])
        self.assertFalse(case["new_handler_path_taken"])
        self.assertFalse(case["real_malloc_executed"])

    def test_new_failure_path_stops_at_throw_call(self):
        case = microexec.case_new_malloc_fail(self.elf, self.source)
        self.assertEqual(case["malloc_calls"], 1)
        self.assertEqual(case["getter_calls"], 1)
        self.assertEqual(case["getter_returned"], 0)
        self.assertEqual(case["throw_helper_calls"], 1)
        self.assertEqual(case["throw_helper_arg_r0"], 4)
        self.assertTrue(case["stopped_at_throw_helper_call"])
        self.assertFalse(case["returned_to_sentinel"])
        self.assertFalse(case["real_throw_executed"])

    def test_invalid_arguments_never_executed(self):
        run = microexec.BoundedRun()
        with self.assertRaisesRegex(ValueError, "uint32"):
            run.run(microexec.NEW, -1)
        with self.assertRaisesRegex(ValueError, "uint32"):
            run.run(microexec.NEW, 1 << 40)

    def test_tampered_veneer_is_rejected(self):
        changed = bytearray(
            original.read_executable(
                self.elf, self.source, microexec.FREE_VENEER, 16)[0])
        changed[0:2] = b"\x00\xbf"  # Thumb NOP instead of bx pc
        with self.assertRaisesRegex(ValueError, "bx pc"):
            with patch.object(microexec.original, "read_executable",
                              return_value=(bytes(changed), 0)):
                microexec.verify_veneer_chain(
                    self.elf, self.source, microexec.FREE_VENEER,
                    microexec.FREE_PLT, "free")

    def test_tampered_new_body_is_rejected(self):
        changed = bytearray(
            original.read_executable(
                self.elf, self.source, microexec.NEW, microexec.NEW_SIZE)[0])
        changed[0:2] = b"\x00\xbf"  # Thumb NOP instead of push {r4,lr}
        with self.assertRaisesRegex(ValueError, "prologue"):
            with patch.object(microexec.original, "read_executable",
                              return_value=(bytes(changed), 0)):
                microexec.verify_new_body(self.elf, self.source)

    def test_audit_returns_seven_cases(self):
        result = microexec.audit(ELF)
        self.assertEqual(result["cases_passed"], 7)
        self.assertEqual(result["new_semantic_certificates"], 0)
        self.assertEqual(result["new_structural_approvals"], 0)
        self.assertEqual(len(result["runtime_gaps"]), 5)


if __name__ == "__main__":
    unittest.main()
