"""Execute the real ARM BL to CSOUND_IF_SL::Play and compare its splice.

The ELF and the NDK replacements actually execute under Unicorn. The two
direct helpers and the OpenSL ES method are intercepted at their destinations.
See docs/re-baseline/T33_PLAY_SPLICE_POC.md for the scope and fixture.
"""
import struct
import unittest

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_PROT_ALL
from unicorn.arm_const import (
    UC_ARM_REG_PC, UC_ARM_REG_SP, UC_ARM_REG_LR,
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
)

from test_t33_stop_splice_poc import (
    NDK_CLANG, PAGE, SCRATCH_ADDR, SPLICE_DIR, STACK,
    _load_text_section, compile_arm_function, patch_bl,
)

DEFERRED_CALL_SITE = 0xBAE40
IMMEDIATE_CALL_SITE = 0xBAEFC
PLAY_ADDR = 0xBC0A4
GUARD_ADDR = 0xBB9B4
HELPER_ADDR = 0xBC03C
THIS_ADDR = 0x600000
CHANNELS_ADDR = 0x601000
PLAY_ITF_ADDR = 0x602000
VTABLE_ADDR = 0x603000
METHOD_A = 0x610100
METHOD_B = 0x611200
CHANNEL = 2
STRIDE = 0x88
CHANNEL_OFFSET = CHANNEL * STRIDE
HELPER_RETURN = 0x1234

REAL_PAGES = {addr & ~(PAGE - 1) for addr in (
    DEFERRED_CALL_SITE, IMMEDIATE_CALL_SITE, PLAY_ADDR, GUARD_ADDR, HELPER_ADDR,
)}


def channel_fixture(loaded, ready):
    channels = bytearray(b"\xa5" * (4 * STRIDE))
    for offset, value in ((0x04, 0), (0x3C, loaded), (0x74, ready), (0x78, PLAY_ITF_ADDR)):
        struct.pack_into("<I", channels, CHANNEL_OFFSET + offset, value)
    return channels


def run_call_site(loaded, ready, loop_flag, volume, method, method_return, scratch=None):
    text_base, text_data = _load_text_section()
    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    for page in REAL_PAGES:
        uc.mem_map(page, PAGE, UC_PROT_ALL)
        off = page - text_base
        uc.mem_write(page, text_data[off:off + PAGE])

    call_site = DEFERRED_CALL_SITE if loop_flag else IMMEDIATE_CALL_SITE
    return_address = call_site + 4
    call_target = PLAY_ADDR
    if scratch is not None:
        uc.mem_map(SCRATCH_ADDR, PAGE, UC_PROT_ALL)
        uc.mem_write(SCRATCH_ADDR, scratch)
        uc.mem_write(call_site, patch_bl(call_site, SCRATCH_ADDR))
        call_target = SCRATCH_ADDR

    for addr in (THIS_ADDR, CHANNELS_ADDR, PLAY_ITF_ADDR, VTABLE_ADDR, method & ~(PAGE - 1)):
        uc.mem_map(addr, PAGE, UC_PROT_ALL)
    channels = channel_fixture(loaded, ready)
    uc.mem_write(CHANNELS_ADDR, bytes(channels))
    uc.mem_write(THIS_ADDR + 0x10, struct.pack("<I", CHANNELS_ADDR))
    uc.mem_write(PLAY_ITF_ADDR, struct.pack("<I", VTABLE_ADDR))
    uc.mem_write(VTABLE_ADDR, struct.pack("<I", method))

    uc.mem_map(STACK, 0x4000, UC_PROT_ALL)
    sp = STACK + 0x2000
    # Each real call site sets the sixth argument to a fixed value.
    uc.mem_write(sp, struct.pack("<II", 1, int(bool(loop_flag))))
    for reg, value in (
        (UC_ARM_REG_SP, sp), (UC_ARM_REG_R0, THIS_ADDR), (UC_ARM_REG_R1, CHANNEL),
        (UC_ARM_REG_R2, volume), (UC_ARM_REG_R3, 23),
    ):
        uc.reg_write(reg, value)

    uc.emu_start(call_site, return_address, count=1)
    if uc.reg_read(UC_ARM_REG_PC) != call_target or uc.reg_read(UC_ARM_REG_LR) != return_address:
        raise AssertionError("ARM BL did not enter the expected body with the original return address")

    stub_returns = {GUARD_ADDR: 0, HELPER_ADDR: HELPER_RETURN, method: method_return}
    calls = []
    for _ in range(1000):
        pc = uc.reg_read(UC_ARM_REG_PC)
        if pc == return_address:
            if uc.reg_read(UC_ARM_REG_SP) != sp:
                raise AssertionError("Play did not restore the caller's SP")
            return (
                uc.reg_read(UC_ARM_REG_R0), calls,
                bytes(uc.mem_read(CHANNELS_ADDR, len(channels))),
            )
        if pc in stub_returns:
            calls.append((pc, uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1)))
            uc.reg_write(UC_ARM_REG_R0, stub_returns[pc])
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        else:
            uc.emu_start(pc, pc + 4, count=1)
    raise RuntimeError("Play exceeded the instruction budget")


CASES = {
    # loaded, ready, loop_flag, volume, method, method_return
    "unloaded": (0, 1, 0, 74, METHOD_A, 0),
    "deferred": (1, 1, 1, 74, METHOD_A, 0),
    "no_interface": (1, 0, 0, 74, METHOD_A, 0),
    "success": (1, 1, 0, 74, METHOD_A, 0),
    "success_other_target": (1, 1, 0, 74, METHOD_B, 0),
    "success_zero_volume": (1, 1, 0, 0, METHOD_B, 0),
    "failure": (1, 1, 0, 74, METHOD_B, 7),
}
GUARD_CALL = (GUARD_ADDR, THIS_ADDR, CHANNEL)
HELPER_CALL = (HELPER_ADDR, THIS_ADDR, CHANNEL)


class T33PlaySpliceProofOfConceptTests(unittest.TestCase):
    def test_baseline_matches_known_semantics(self):
        for name, args in CASES.items():
            with self.subTest(case=name):
                loaded, ready, loop_flag, volume, method, method_return = args
                expected = channel_fixture(loaded, ready)
                calls = []
                return_value = THIS_ADDR
                if loaded:
                    calls.append(GUARD_CALL)
                    struct.pack_into("<IIII", expected, CHANNEL_OFFSET + 0x28, *([0xFFFFFFFF] * 4))
                    struct.pack_into("<I", expected, CHANNEL_OFFSET + 0x4C, volume)
                    if loop_flag:
                        return_value = 0
                        struct.pack_into("<I", expected, CHANNEL_OFFSET + 0x48, 3)
                        struct.pack_into("<I", expected, CHANNEL_OFFSET + 0x58, 0)
                    else:
                        return_value = HELPER_RETURN
                        calls.append(HELPER_CALL)
                        struct.pack_into("<I", expected, CHANNEL_OFFSET + 0x58, int(volume != 0))
                        if ready:
                            return_value = method_return
                            calls.append((method, PLAY_ITF_ADDR, 3))
                            struct.pack_into("<I", expected, CHANNEL_OFFSET + 0x48, 2)
                            if method_return == 0:
                                struct.pack_into("<I", expected, CHANNEL_OFFSET + 0x50, 3)
                                struct.pack_into("<I", expected, CHANNEL_OFFSET + 0x58, 0)
                self.assertEqual(run_call_site(*args), (return_value, calls, bytes(expected)))

    @unittest.skipUnless(NDK_CLANG.exists(), f"NDK clang não encontrado em {NDK_CLANG}")
    def test_spliced_call_site_matches_baseline_for_every_case(self):
        scratch = compile_arm_function(SPLICE_DIR / "t33_play_replacement.c")
        for name, args in CASES.items():
            with self.subTest(case=name):
                self.assertEqual(run_call_site(*args, scratch=scratch), run_call_site(*args))

    @unittest.skipUnless(NDK_CLANG.exists(), f"NDK clang não encontrado em {NDK_CLANG}")
    def test_faulty_replacement_changes_state_on_method_failure(self):
        scratch = compile_arm_function(SPLICE_DIR / "t33_play_replacement_faulty.c")
        args = CASES["failure"]
        r0, calls, channels = run_call_site(*args)
        faulty_r0, faulty_calls, faulty_channels = run_call_site(*args, scratch=scratch)

        self.assertEqual((faulty_r0, faulty_calls), (r0, calls))
        self.assertNotEqual(faulty_channels, channels)
        expected_fault = bytearray(channels)
        struct.pack_into("<I", expected_fault, CHANNEL_OFFSET + 0x50, 3)
        struct.pack_into("<I", expected_fault, CHANNEL_OFFSET + 0x58, 0)
        self.assertEqual(faulty_channels, bytes(expected_fault))


if __name__ == "__main__":
    unittest.main()
