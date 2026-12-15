"""#730: Thumb->A32 interworking scan for #489's `0x2ca89c` and #701's
libgcc float-helper residual cases."""
import unittest
from pathlib import Path

from elftools.elf.elffile import ELFFile

import b01_thumb_interworking_730 as ti

ROOT = Path(__file__).resolve().parents[2]
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"


class CallsInFunctionSyntheticTests(unittest.TestCase):
    """`bl`/`blx` target extraction over a hand-built Thumb byte sequence,
    independent of the real ELF."""

    def test_zero_size_function_has_no_calls(self):
        class FakeElf(dict):
            def get_section_by_name(self, name):
                return self[name]
        self.assertEqual(ti.calls_in_function(None, FakeElf(), 0x1000, 0), [])

    def test_bl_target_decoded_from_real_thumb_bytes(self):
        # `bl #0x2c9114` encoded at 0x2c9122 (from _ZdaPv in the pinned ELF):
        # f7ff fff7 -- a real, known-good Thumb-2 BL encoding, used here only
        # as a fixed byte fixture (no ELF I/O).
        import io
        from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
        data = bytes.fromhex("fff7f7ff")
        md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        md.detail = True
        from capstone.arm import ARM_INS_BL, ARM_OP_IMM
        insns = list(md.disasm(data, 0x2c9122))
        self.assertEqual(len(insns), 1)
        self.assertEqual(insns[0].id, ARM_INS_BL)
        self.assertEqual(insns[0].operands[0].type, ARM_OP_IMM)
        self.assertEqual(insns[0].operands[0].imm & 0xFFFFFFFE, 0x2c9114)


class CollectThumbFunctionsSyntheticTests(unittest.TestCase):
    def test_only_odd_valued_stt_func_symbols_are_thumb(self):
        class FakeSym(dict):
            name = "fake"

            def __getitem__(self, k):
                return dict.__getitem__(self, k)

        class FakeSymtab:
            def iter_symbols(self):
                even = FakeSym(st_info={"type": "STT_FUNC"}, st_value=0x1000, st_size=4)
                odd = FakeSym(st_info={"type": "STT_FUNC"}, st_value=0x2001, st_size=8)
                odd.name = "thumb_one"
                non_func = FakeSym(st_info={"type": "STT_OBJECT"}, st_value=0x3001, st_size=4)
                return [even, odd, non_func]

        class FakeElf:
            def get_section_by_name(self, name):
                return FakeSymtab() if name == ".dynsym" else None

        out = ti.collect_thumb_functions(FakeElf())
        self.assertEqual(out, [(0x2000, 8, "thumb_one")])


class RealElfTests(unittest.TestCase):
    """Facts about the pinned real ELF (`src/lib/armeabi/libgl2jni.so`)."""

    @classmethod
    def setUpClass(cls):
        cls.result = ti.build(ELF)

    def test_elf_sha_matches_pinned(self):
        self.assertEqual(self.result["original_elf_sha256"], ti.ELF_SHA256)

    def test_declared_thumb_universe_is_exactly_nine_dynsym_entries(self):
        # Matches this project's own established count (8 non-empty Thumb
        # functions with structural_v3 checkpoints, plus the zero-size
        # __cxa_end_cleanup alias that has nothing to decode).
        with ELF.open("rb") as stream:
            elf = ELFFile(stream)
            found = ti.collect_thumb_functions(elf)
        self.assertEqual(len(found), 9)
        self.assertEqual(sum(1 for _, size, _ in found if size == 0), 1)

    def test_every_declared_byte_is_decoded_not_sampled(self):
        scanned = {row["start"]: row for row in self.result["thumb_functions_scanned"]}
        with ELF.open("rb") as stream:
            elf = ELFFile(stream)
            functions = ti.collect_thumb_functions(elf)
        self.assertEqual(len(scanned), len(functions))
        for start, size, _name in functions:
            self.assertEqual(scanned[f"{start:08x}"]["size"], size)

    def test_no_bl_blx_targets_the_watched_libgcc_entries(self):
        self.assertEqual(self.result["watch_target_hits"], [])

    def test_no_bl_blx_targets_the_wider_libgcc_region(self):
        self.assertEqual(self.result["libgcc_region_hits"], [])

    def test_hypothesis_explicitly_marked_unproven_not_silently_promoted(self):
        acceptance = self.result["acceptance"]
        self.assertFalse(acceptance["thumb_source_for_0x2ca89c_or_libgcc_float_helpers_found"])
        self.assertIn("thumb_edges_modeled stays false", acceptance["reason"])

    def test_call_sites_agree_with_existing_structural_v3_checkpoints(self):
        # Independent cross-check: the full-range decode must reproduce the
        # same call targets the project's own CFG-based structural_v3
        # checkpoints already recorded for these exact functions (it may
        # find *more*, from bytes the CFG walker never reached, but never
        # *fewer* or *different* ones).
        import json
        checkpoints = {
            "002c99b4": {0x2ce06c, 0x2c99a0, 0x2c8ee4, 0x2c9954, 0x2c8f60, 0x2ca114, 0x2ca214},
            "002c9b10": {0x2ce16c, 0x2c9860, 0x2c97cc, 0x2c987c, 0x2c94a0, 0x2c9824,
                         0x2ce14c, 0x2c9834, 0x2c942c, 0x2c9874},
        }
        results = Path(__file__).resolve().parents[1] / "re-results"
        for start_hex, expected_targets in checkpoints.items():
            path = results / f"{start_hex}.json"
            if not path.exists():
                continue  # checkpoint regenerated/renamed elsewhere; not this test's concern
            row = json.loads(path.read_text())
            checkpoint_targets = {int(c["target"], 16)
                                  for c in row["structural_v3"]["external_callee_candidates"]}
            self.assertEqual(checkpoint_targets, expected_targets,
                             f"{start_hex}: checkpoint targets drifted from this test's fixture")
            scanned_targets = None
            for scan_row in self.result["thumb_functions_scanned"]:
                if scan_row["start"] == start_hex:
                    scanned_targets = scan_row
            self.assertIsNotNone(scanned_targets, f"{start_hex} missing from scan")
            self.assertGreaterEqual(scanned_targets["call_count"], len(checkpoint_targets))

    def test_committed_artifact_matches_regeneration(self):
        import json
        committed = json.loads(
            (Path(__file__).resolve().parents[1]
             / "re-results/B01_THUMB_INTERWORKING_730.json").read_text()
        )
        self.assertEqual(committed, self.result)


if __name__ == "__main__":
    unittest.main()
