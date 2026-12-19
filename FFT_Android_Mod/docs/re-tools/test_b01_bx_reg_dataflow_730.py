import struct
import unittest

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM

import b01_bx_reg_dataflow_730 as dataflow


def asm(words):
    return b"".join(struct.pack("<I", w) for w in words)


def decode(words, base=0x1000):
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    md.detail = True
    return list(md.disasm(asm(words), base))


def mov_imm(rd, imm):
    return 0xE3A00000 | (rd << 12) | imm


def mvn_imm(rd, imm):
    return 0xE3E00000 | (rd << 12) | imm


def movw(rd, imm16):
    return 0xE3000000 | ((imm16 & 0xF000) << 4) | (rd << 12) | (imm16 & 0xFFF)


def movt(rd, imm16):
    return 0xE3400000 | ((imm16 & 0xF000) << 4) | (rd << 12) | (imm16 & 0xFFF)


def mov_reg(rd, rm):
    return 0xE1A00000 | (rd << 12) | rm


def add_imm(rd, rn, imm):
    return 0xE2800000 | (rn << 16) | (rd << 12) | imm


def sub_imm(rd, rn, imm):
    return 0xE2400000 | (rn << 16) | (rd << 12) | imm


def ldr_imm(rt, rn, imm):
    return 0xE5900000 | (rn << 16) | (rt << 12) | imm


def bx(rm):
    return 0xE12FFF10 | rm


def blx_reg(rm):
    return 0xE12FFF30 | rm


class TraceRegisterTests(unittest.TestCase):
    def read_word_none(self, _addr):
        return None

    def test_mov_imm_resolves(self):
        insns = decode([mov_imm(0, 0x42), bx(0)])
        result = dataflow.trace_register(insns, 1, 0, self.read_word_none)
        self.assertTrue(result["resolved"])
        self.assertEqual(result["value"], 0x42)
        self.assertEqual(result["kind"], "constant")

    def test_mvn_imm_resolves(self):
        insns = decode([mvn_imm(0, 0), bx(0)])
        result = dataflow.trace_register(insns, 1, 0, self.read_word_none)
        self.assertTrue(result["resolved"])
        self.assertEqual(result["value"], 0xFFFFFFFF)

    def test_movw_movt_pair_resolves(self):
        insns = decode([movw(1, 0x9c98), movt(1, 0x002c), bx(1)])
        result = dataflow.trace_register(insns, 2, 1, self.read_word_none)
        self.assertTrue(result["resolved"])
        self.assertEqual(result["value"], 0x002c9c98)

    def test_ldr_pc_literal_resolves(self):
        # ldr r2, [pc, #0] ; bx r2 ; <literal word>
        insns = decode([ldr_imm(2, 15, 0), bx(2), 0xDEADBEEF], base=0x1000)

        def read_word(addr):
            return 0xDEADBEEF if addr == 0x1008 else None
        result = dataflow.trace_register(insns, 1, 2, read_word)
        self.assertTrue(result["resolved"])
        self.assertEqual(result["value"], 0xDEADBEEF)
        self.assertEqual(result["kind"], "constant")

    def test_mov_reg_chain_resolves(self):
        insns = decode([mov_imm(3, 0x10), mov_reg(0, 3), bx(0)])
        result = dataflow.trace_register(insns, 2, 0, self.read_word_none)
        self.assertTrue(result["resolved"])
        self.assertEqual(result["value"], 0x10)

    def test_add_imm_chain_resolves(self):
        insns = decode([mov_imm(3, 0x10), add_imm(0, 3, 5), bx(0)])
        result = dataflow.trace_register(insns, 2, 0, self.read_word_none)
        self.assertTrue(result["resolved"])
        self.assertEqual(result["value"], 0x15)

    def test_sub_imm_chain_resolves(self):
        insns = decode([mov_imm(3, 0x10), sub_imm(0, 3, 5), bx(0)])
        result = dataflow.trace_register(insns, 2, 0, self.read_word_none)
        self.assertTrue(result["resolved"])
        self.assertEqual(result["value"], 0x0B)

    def test_ldr_reg_mem_static_initial_value(self):
        insns = decode([mov_imm(1, 0), add_imm(1, 1, 0), ldr_imm(0, 1, 0), bx(0)])

        def read_word(addr):
            return 0x2CA898 if addr == 0 else None
        result = dataflow.trace_register(insns, 3, 0, read_word)
        self.assertTrue(result["resolved"])
        self.assertEqual(result["kind"], "static_initial_value")
        self.assertEqual(result["value"], 0x2CA898)

    def test_unresolved_when_defined_outside_interval(self):
        # bx r0 with no preceding definition of r0 in this interval at all
        insns = decode([bx(0)])
        result = dataflow.trace_register(insns, 0, 0, self.read_word_none)
        self.assertFalse(result["resolved"])
        self.assertIn("no_definition_found", result["reason"])

    def test_unresolved_on_unmodeled_definition(self):
        # ldr r0, [r1, r2] (register-indexed) is not modeled; must stop, not guess
        word = 0xE7900002  # ldr r0, [r0, r2] register-offset form
        insns = decode([word, bx(0)])
        result = dataflow.trace_register(insns, 1, 0, self.read_word_none)
        self.assertFalse(result["resolved"])


class FindRegSitesTests(unittest.TestCase):
    def test_finds_bx_and_blx_register_sites(self):
        words = [mov_imm(0, 1), bx(0), mov_imm(1, 2), blx_reg(1)]
        base = 0x1000
        intervals = [(base, len(words) * 4, "f", "f")]
        tdata = asm(words)
        sites = dataflow.find_reg_sites(intervals, tdata, base, base + len(tdata))
        self.assertEqual(len(sites), 2)
        mnems = sorted(s[4].mnemonic for s in sites)
        self.assertEqual(mnems, ["blx", "bx"])


if __name__ == "__main__":
    unittest.main()
