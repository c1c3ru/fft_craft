"""jtable.py must pick Capstone's Thumb mode for odd (interworking) function
addresses, instead of the ARM32-only mode it used before. Without this,
Thumb bytes decode as either nothing or nonsense ARM32, and jtable.py was
observed reporting that as "100% coverage, 0 bl targets" for functions it
never actually analyzed (see RE_COMPLETUDE_TASKS.md T06/T07).
"""
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM

import elf_test_fixture
import jtable

DIR = Path(__file__).resolve().parent

# push {r3, lr} ; pop {r3, pc}  -- a minimal, real, two-instruction Thumb body
THUMB_PUSH_POP = bytes.fromhex("08b5") + bytes.fromhex("08bd")
# mov r0, #0 ; bx lr  -- a minimal, real, two-instruction A32 body
ARM_MOV_BX = bytes.fromhex("0000a0e3") + bytes.fromhex("1eff2fe1")


def run_jtable(elf_path: str, start_hex: str, end_arg: str) -> str:
    buf = io.StringIO()
    old_argv = sys.argv
    sys.argv = ["jtable.py", elf_path, start_hex, end_arg]
    try:
        with redirect_stdout(buf):
            jtable.main()
    finally:
        sys.argv = old_argv
    return buf.getvalue()


class ThumbModeTests(unittest.TestCase):
    def _write(self, text_bytes: bytes) -> str:
        data = elf_test_fixture.build_elf(text_bytes)
        f = tempfile.NamedTemporaryFile(suffix=".so", delete=False)
        f.write(data)
        f.close()
        self.addCleanup(lambda: Path(f.name).unlink(missing_ok=True))
        return f.name

    def test_odd_address_decodes_as_thumb_with_full_coverage(self):
        path = self._write(THUMB_PUSH_POP)
        odd_start = hex(elf_test_fixture.TEXT_VADDR | 1)[2:]
        out = run_jtable(path, odd_start, "+4")
        self.assertIn("Thumb mode", out)
        self.assertIn("coverage: 2 of ~2 instruction slots (100%)", out)
        self.assertIn("jump tables resolved: 0", out)

    def test_even_address_still_decodes_as_arm_with_full_coverage(self):
        path = self._write(ARM_MOV_BX)
        even_start = hex(elf_test_fixture.TEXT_VADDR)[2:]
        out = run_jtable(path, even_start, "+8")
        self.assertIn("ARM mode", out)
        self.assertNotIn("Thumb mode", out)
        self.assertIn("coverage: 2 of ~2 instruction slots (100%)", out)

    def test_thumb_bytes_misread_as_arm_is_the_bug_being_fixed(self):
        # Documents *why* the mode matters: the same bytes this test proves
        # decode cleanly in Thumb mode either fail to decode at all, or
        # decode into nonsense, when forced through ARM32 -- which is
        # exactly what jtable.py did before this fix for every odd-address
        # function (confirmed against the real binary in T06/T07).
        from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
        md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        decoded = list(md.disasm(THUMB_PUSH_POP, elf_test_fixture.TEXT_VADDR))
        self.assertNotEqual(
            [(i.mnemonic, i.op_str) for i in decoded],
            [("push", "{r3, lr}"), ("pop", "{r3, pc}")],
        )

    def test_cli_subprocess_still_works_end_to_end(self):
        # The real caller (parallel_loop.py) invokes this as a subprocess,
        # not by importing main() -- make sure that path is intact too.
        path = self._write(THUMB_PUSH_POP)
        odd_start = hex(elf_test_fixture.TEXT_VADDR | 1)[2:]
        proc = subprocess.run(
            [sys.executable, str(DIR / "jtable.py"), path, odd_start, "+4"],
            capture_output=True, text=True, check=True,
        )
        self.assertIn("Thumb mode", proc.stdout)


class StackCheckFailNeverReturnsTests(unittest.TestCase):
    def test_bl_to_stack_chk_fail_plt_does_not_decode_the_following_literal(self):
        # Real stack-protector epilogue shape (e.g. CEGL2_FBO::ErrorGL at
        # 0xab534, Boot_Init at 0x2b3464, Savedata_Load at 0x27fe84, all
        # with this exact bl target): bl __stack_chk_fail@plt never
        # returns, and what follows in the compiled function is its own
        # literal pool, not more code. A fallthrough decode there produces
        # bogus "instructions" out of literal bytes.
        data = bytes.fromhex(
            "71c101eb"    # 0x1000 bl #0x715cc  (__stack_chk_fail@plt)
            "cdab3412"    # 0x1004 literal data, decodes as nonsense if forced
        )
        md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        insns, _ = jtable.descend(md, data, 0x1000, 0x1008, [0x1000])
        self.assertIn(0x1000, insns)
        self.assertNotIn(0x1004, insns)

    def test_bl_to_an_ordinary_target_still_falls_through(self):
        # Control: an everyday bl (to a function that returns) must keep
        # falling through to the next instruction, as before.
        data = bytes.fromhex(
            "fe0300eb"    # 0x2000 bl #0x3000
            "1eff2fe1"    # 0x2004 bx lr
        )
        md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        insns, _ = jtable.descend(md, data, 0x2000, 0x2008, [0x2000])
        self.assertIn(0x2000, insns)
        self.assertIn(0x2004, insns)


class ConditionalPopPcFallthroughTests(unittest.TestCase):
    def test_conditional_pop_pc_falls_through_when_not_taken(self):
        # Real shape from __subdf3/__adddf3 (0x2ca8f8..0x2ca8fc): cmp r5,#N;
        # pophi {r4,r5,pc} -- a real return only when the condition holds.
        # When it does not, execution falls through to the next instruction,
        # a real edge the unconditional pop{..,pc} below does not have.
        data = bytes.fromhex(
            "360055e3" "3080bd88"   # cmp r5, #0x36 ; pophi {r4, r5, pc}
            "1eff2fe1"              # fallthrough: bx lr (must be visited)
        )
        md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        insns, _ = jtable.descend(md, data, 0x1000, 0x100c, [0x1000])
        self.assertIn(0x1004, insns)
        self.assertEqual(insns[0x1004].mnemonic, "pophi")
        self.assertIn(0x1008, insns, "fallthrough when the pop is not taken was not visited")

    def test_unconditional_pop_pc_has_no_fallthrough_to_visit(self):
        data = bytes.fromhex(
            "f087bde8"   # real unconditional pop {..,pc} (0x71cec in the ELF)
            "1eff2fe1"   # must NOT be visited: pop{..,pc} always returns
        )
        md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        insns, _ = jtable.descend(md, data, 0x1000, 0x1008, [0x1000])
        self.assertEqual(insns[0x1000].mnemonic, "pop")
        self.assertNotIn(0x1004, insns)


class ConditionalDispatchFallthroughTests(unittest.TestCase):
    def test_default_case_after_conditional_add_pc_is_visited(self):
        # cmp r0,#1 (AL); addls pc,pc,r0,lsl#2: when the condition is false
        # (index out of range), execution falls through to dispatch+4 -- a
        # real edge, not part of the jump table itself. descend() must not
        # drop it just because it also found an add-pc dispatch here.
        data = bytes.fromhex(
            "010050e3"    # 0x1000 cmp r0, #1
            "00f08f90"    # 0x1004 addls pc, pc, r0, lsl #2
            "1eff2fe1"    # 0x1008 bx lr   (default case; must be visited)
            "000000ea"    # 0x100c b #0x1014
            "000000ea"    # 0x1010 b #0x1018
            "1eff2fe1"    # 0x1014 bx lr
            "1eff2fe1"    # 0x1018 bx lr
        )
        md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        insns, jt_candidates = jtable.descend(md, data, 0x1000, 0x101c, [0x1000])
        self.assertIn(0x1004, jt_candidates)
        self.assertIn(0x1008, insns, "default fallthrough at dispatch+4 was not visited")

    def test_unconditional_add_pc_has_no_fallthrough_to_visit(self):
        # add pc,pc,r0,lsl#2 (AL) always jumps; dispatch+4 is the first table
        # slot, not a fallthrough instruction, and must not be decoded as code
        # by descend() itself (resolve_jump_table accounts for table slots).
        data = bytes.fromhex(
            "010050e3"    # 0x1000 cmp r0, #1
            "00f08fe0"    # 0x1004 add pc, pc, r0, lsl #2
            "000000ea"    # 0x1008 b #0x1010  (table slot 0, not fallthrough code)
            "000000ea"    # 0x100c b #0x1014  (table slot 1)
            "1eff2fe1"    # 0x1010 bx lr
            "1eff2fe1"    # 0x1014 bx lr
        )
        md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        insns, jt_candidates = jtable.descend(md, data, 0x1000, 0x1018, [0x1000])
        self.assertIn(0x1004, jt_candidates)
        self.assertNotIn(0x1008, insns)


if __name__ == "__main__":
    unittest.main()
