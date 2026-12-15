"""Tests for b01_g2d_index149_736.py: synthetic logic + real-ELF evidence."""
import unittest
from pathlib import Path

from elftools.elf.elffile import ELFFile

import b01_g2d_index149_736 as g2d

ROOT = Path(__file__).resolve().parents[2]
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"


class TierSelectPairSyntheticTests(unittest.TestCase):
    def _byaddr(self, triples):
        class Ins:
            def __init__(self, address, mnemonic, op_str):
                self.address, self.mnemonic, self.op_str = address, mnemonic, op_str
        return {addr: Ins(addr, mnem, op) for addr, mnem, op in triples}

    def test_recognizes_a_valid_movne_moveq_pair(self):
        byaddr = self._byaddr([(0x100, "movne", "r8, #0x94"), (0x104, "moveq", "r8, #0x90")])
        self.assertEqual(g2d.tier_select_pair(byaddr, 0x100, "r8"), {"movne": 0x94, "moveq": 0x90})

    def test_rejects_wrong_register(self):
        byaddr = self._byaddr([(0x100, "movne", "r8, #0x94"), (0x104, "moveq", "r2, #0x90")])
        self.assertIsNone(g2d.tier_select_pair(byaddr, 0x100, "r8"))

    def test_rejects_missing_second_instruction(self):
        byaddr = self._byaddr([(0x100, "movne", "r8, #0x94")])
        self.assertIsNone(g2d.tier_select_pair(byaddr, 0x100, "r8"))

    def test_rejects_non_conditional_mov(self):
        byaddr = self._byaddr([(0x100, "mov", "r8, #0x94"), (0x104, "moveq", "r8, #0x90")])
        self.assertIsNone(g2d.tier_select_pair(byaddr, 0x100, "r8"))


class ClassifyIndexSourceSyntheticTests(unittest.TestCase):
    def _byaddr(self, triples):
        class Ins:
            def __init__(self, address, mnemonic, op_str):
                self.address, self.mnemonic, self.op_str = address, mnemonic, op_str
        return {addr: Ins(addr, mnem, op) for addr, mnem, op in triples}

    def test_immediate_index_is_reported(self):
        byaddr = self._byaddr([(0x200, "mov", "r1, #0x95")])
        result = g2d.classify_index_source(byaddr, 0x204)
        self.assertEqual(result, {"found": True, "kind": "immediate", "value": 0x95, "at": "00000200"})

    def test_register_index_is_reported(self):
        byaddr = self._byaddr([(0x200, "mov", "r1, r4")])
        result = g2d.classify_index_source(byaddr, 0x204)
        self.assertEqual(result, {"found": True, "kind": "register", "register": "r4", "at": "00000200"})

    def test_no_preceding_mov_r1_is_reported_as_not_found(self):
        byaddr = self._byaddr([(0x200, "mov", "r2, r4")])
        self.assertEqual(g2d.classify_index_source(byaddr, 0x204), {"found": False})


class RealElfTests(unittest.TestCase):
    def test_elf_sha256_pinned(self):
        self.assertEqual(g2d.baseline.sha256(ELF), g2d.ELF_SHA256)

    def test_caller_scan_finds_the_documented_14_sites(self):
        with ELF.open("rb") as stream:
            elf = ELFFile(stream)
            byaddr, _ = g2d.decode_all(stream, elf)
            callers = g2d.find_dispatch_callers(byaddr, g2d.DECODE_DISPATCH)
        self.assertEqual(len(callers), 14)
        self.assertIn(g2d.TIER_SELECT_DECODE_SITE, callers)
        self.assertEqual(callers, sorted(callers))

    def test_no_caller_passes_a_literal_149(self):
        result = g2d.build(ELF)
        self.assertEqual(result["literal_149_at_a_caller_site"], [])
        self.assertFalse(result["acceptance"]["consumer_demonstrated_for_149"])

    def test_every_caller_sets_index_via_register_not_immediate(self):
        result = g2d.build(ELF)
        for caller in result["callers"]:
            self.assertEqual(caller["index_source"]["kind"], "register")

    def test_tier_select_site_resolves_to_148_or_144_never_149(self):
        result = g2d.build(ELF)
        tier_site = next(c for c in result["callers"] if c["site"] == f"{g2d.TIER_SELECT_DECODE_SITE:08x}")
        self.assertEqual(sorted(tier_site["resolved_one_hop"]["values"]), [144, 148])
        self.assertTrue(tier_site["resolved_one_hop"]["never_149"])

    def test_load_boundary_false_lead_is_149_or_145_exclusive_end(self):
        result = g2d.build(ELF)
        self.assertEqual(result["false_leads"]["load_exclusive_end_149_or_145"],
                          {"movne": 0x95, "moveq": 0x91})
        self.assertEqual(result["false_leads"]["load_decoded_index_148_or_144"],
                          {"movne": 0x94, "moveq": 0x90})

    def test_icon_getter_is_a_pure_table_lookup_with_no_calls(self):
        with ELF.open("rb") as stream:
            elf = ELFFile(stream)
            text = elf.get_section_by_name(".text")
            stream.seek(int(text["sh_offset"]) + (g2d.ICON_GETTER - int(text["sh_addr"])))
            body = stream.read(24)
        from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
        from capstone.arm import ARM_INS_BL, ARM_INS_BLX
        md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
        calls = [i for i in md.disasm(body, g2d.ICON_GETTER) if i.id in (ARM_INS_BL, ARM_INS_BLX)]
        self.assertEqual(calls, [])

    def test_wrong_elf_sha_is_rejected(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.so"
            fake.write_bytes(b"not an elf")
            with self.assertRaises(g2d.G2dIndex149Error):
                g2d.build(fake)

    def test_committed_artifact_matches_regeneration(self):
        import json
        artifact = ROOT / "docs/re-results/B01_G2D_INDEX149_736.json"
        committed = json.loads(artifact.read_text())
        self.assertEqual(committed, g2d.build(ELF))


if __name__ == "__main__":
    unittest.main()
