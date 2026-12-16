"""Backlog #730: verify the Thumb partial-CFG tail classification."""
import struct
import tempfile
import unittest
from pathlib import Path

import b01_thumb_partial_cfg_730 as m


def asm(*halfwords):
    return b"".join(struct.pack("<H", h) for h in halfwords)


class WalkAndLiteralPoolSyntheticTests(unittest.TestCase):
    def test_literal_pool_tail_no_pad(self):
        # push {lr}; mov r0,r0 (pad so ldr's pc-base lands word-aligned);
        # ldr r0,[pc,#0]; pop {pc}; <literal word>
        data = asm(0xB500, 0x1C00, 0x4800, 0xBD00) + struct.pack("<I", 0xAAAAAAAA)
        start = 0x1000
        code_bytes = m.walk_thumb_cfg(data, start)
        gap = sorted(set(range(start, start + len(data))) - code_bytes)
        self.assertEqual(gap, [0x1008, 0x1009, 0x100a, 0x100b])
        pool = m.literal_pool_words(data, start)
        self.assertEqual(pool, {0x1008})
        classification, detail = m.classify_gap(data, start, gap, pool)
        self.assertEqual(classification, "literal_pool_tail")
        self.assertEqual(detail["alignment_pad_bytes"], 0)
        self.assertEqual(detail["pool_words"], ["0x1008"])

    def test_decodable_code_with_no_entry_edge(self):
        # push {lr}; pop {pc}  <- CFG ends here, unconditional return
        # movs r0,#1; bx lr    <- unreached, but decodes cleanly
        data = asm(0xB500, 0xBD00, 0x2001, 0x4770)
        start = 0x4000
        code_bytes = m.walk_thumb_cfg(data, start)
        gap = sorted(set(range(start, start + len(data))) - code_bytes)
        self.assertEqual(gap, [0x4004, 0x4005, 0x4006, 0x4007])
        classification, detail = m.classify_gap(data, start, gap, set())
        self.assertEqual(classification, "decodable_code_no_entry_edge")

    def test_full_coverage_has_no_gap(self):
        data = asm(0xB500, 0xBD00)
        start = 0x5000
        code_bytes = m.walk_thumb_cfg(data, start)
        gap = sorted(set(range(start, start + len(data))) - code_bytes)
        self.assertEqual(gap, [])
        classification, detail = m.classify_gap(data, start, gap, set())
        self.assertEqual(classification, "no_gap")


class ClassifyGapDirectTests(unittest.TestCase):
    def test_pad_exceeding_two_bytes_is_unclassified(self):
        gap = list(range(0x100, 0x108))
        pool = {0x104}
        classification, detail = m.classify_gap(b"\x00" * 8, 0x100, gap, pool)
        self.assertEqual(classification, "unclassified")
        self.assertIn("partially overlaps", detail["reason"])

    def test_empty_gap_is_no_gap(self):
        classification, detail = m.classify_gap(b"", 0x100, [], set())
        self.assertEqual(classification, "no_gap")
        self.assertEqual(detail, {})


class FakeSym:
    def __init__(self, name, value):
        self.name = name
        self._value = value

    def __getitem__(self, key):
        return self._value if key == "st_value" else None


class FakeDynsym:
    def __init__(self, syms):
        self._syms = syms

    def iter_symbols(self):
        return iter(self._syms)


class FakeElf:
    def __init__(self, syms):
        self._dynsym = FakeDynsym(syms)

    def get_section_by_name(self, name):
        return self._dynsym if name == ".dynsym" else None


class OtherSymbolStartsInsideTests(unittest.TestCase):
    def test_symbol_strictly_inside_range_is_found(self):
        elf = FakeElf([FakeSym("owner", 0x1000), FakeSym("inner", 0x1004)])
        hits = m.other_symbol_starts_inside(elf, 0x1000, 0x1010)
        self.assertEqual(hits, [{"name": "inner", "address": "0x1004"}])

    def test_symbol_at_boundary_is_excluded(self):
        elf = FakeElf([FakeSym("owner", 0x1000), FakeSym("next", 0x1010)])
        hits = m.other_symbol_starts_inside(elf, 0x1000, 0x1010)
        self.assertEqual(hits, [])

    def test_thumb_bit_is_stripped_before_comparison(self):
        elf = FakeElf([FakeSym("inner_thumb", 0x1004 | 1)])
        hits = m.other_symbol_starts_inside(elf, 0x1000, 0x1010)
        self.assertEqual(hits, [{"name": "inner_thumb", "address": "0x1004"}])


class RealElfTests(unittest.TestCase):
    ELF = m.ELF_PATH

    def test_elf_sha_is_pinned_and_matches(self):
        self.assertEqual(m.baseline.sha256(self.ELF), m.ELF_SHA256)

    def test_build_rejects_wrong_sha(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "fake.so"
            fake.write_bytes(b"not the real elf")
            with self.assertRaises(m.PartialCfgError):
                m.build(fake)

    def test_all_six_targets_are_classified_not_unclassified(self):
        result = m.build(self.ELF)
        self.assertTrue(result["acceptance"]["every_gap_classified_not_unclassified"])
        for f in result["functions"]:
            self.assertNotEqual(f["classification"], "unclassified")

    def test_no_target_overlaps_another_symbol(self):
        result = m.build(self.ELF)
        self.assertTrue(result["acceptance"]["no_target_function_has_an_overlapping_symbol"])
        for f in result["functions"]:
            self.assertEqual(f["other_symbol_starts_inside_range"], [])

    def test_five_of_six_are_literal_pool_tails(self):
        result = m.build(self.ELF)
        by_name = {f["name"]: f["classification"] for f in result["functions"]}
        self.assertEqual(by_name["_Znwj"], "literal_pool_tail")
        self.assertEqual(by_name["__gxx_personality_v0"], "literal_pool_tail")
        self.assertEqual(by_name["__cxa_type_match"], "literal_pool_tail")
        self.assertEqual(by_name["__cxa_begin_cleanup"], "literal_pool_tail")
        self.assertEqual(by_name["__cxa_call_unexpected"], "literal_pool_tail")

    def test_znaj_tail_is_dead_code_with_no_entry_edge(self):
        result = m.build(self.ELF)
        by_name = {f["name"]: f for f in result["functions"]}
        self.assertEqual(by_name["_Znaj"]["classification"],
                         "decodable_code_no_entry_edge")
        self.assertEqual(by_name["_Znaj"]["gap_bytes"], 12)


if __name__ == "__main__":
    unittest.main()
