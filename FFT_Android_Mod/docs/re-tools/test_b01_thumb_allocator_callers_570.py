"""Backlog #570: genuine callers of operator delete/new[], by CFG and relocations."""
import struct
import unittest

import b01_thumb_allocator_callers_570 as m


def asm(*halfwords):
    return b"".join(struct.pack("<H", h) for h in halfwords)


class OwningBodyTests(unittest.TestCase):
    def test_site_inside_declared_body_is_found(self):
        bodies = [("fn", 0x1000, 8)]
        self.assertEqual(m.owning_body(0x1002, bodies), "fn")

    def test_site_outside_any_body_is_none(self):
        bodies = [("fn", 0x1000, 8)]
        self.assertIsNone(m.owning_body(0x2000, bodies))

    def test_site_at_body_end_boundary_is_none(self):
        bodies = [("fn", 0x1000, 8)]
        self.assertIsNone(m.owning_body(0x1008, bodies))


class LinearSweepSyntheticTests(unittest.TestCase):
    def test_thumb_bl_to_target_is_found(self):
        # bl #0x2c9114 encoded as a Thumb BL from address 0x2c9000:
        # offset = 0x2c9114 - (0x2c9000 + 4) = 0x110
        target = 0x2c9114
        text_addr = 0x2c9000
        offset = target - (text_addr + 4)
        hi = 0xF000 | ((offset >> 12) & 0x7FF)
        lo = 0xF800 | ((offset >> 1) & 0x7FF)
        data = asm(hi, lo)
        old_targets = dict(m.TARGETS)
        try:
            m.TARGETS.clear()
            m.TARGETS[target] = "test target"
            hits = m.linear_sweep(data, text_addr, m.CS_MODE_THUMB)
        finally:
            m.TARGETS.clear()
            m.TARGETS.update(old_targets)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["target"], target)
        self.assertEqual(hits[0]["isa"], "thumb")

    def test_no_hits_when_data_has_no_bl(self):
        data = asm(0x1C00, 0x1C00)  # movs r0,r0 ; movs r0,r0
        hits = m.linear_sweep(data, 0x2c9000, m.CS_MODE_THUMB)
        self.assertEqual(hits, [])


class RealElfTests(unittest.TestCase):
    def test_elf_sha_is_pinned_and_matches(self):
        self.assertEqual(m.baseline.sha256(m.ELF_PATH), m.ELF_SHA256)

    def test_build_rejects_wrong_sha(self, tmp_path=None):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "fake.so"
            fake.write_bytes(b"not the real elf")
            with self.assertRaises(m.AllocatorCallerError):
                m.build(fake)

    def test_no_relocation_points_at_either_target(self):
        result = m.build(m.ELF_PATH)
        self.assertEqual(result["relocations_pointing_at_targets"], [])
        self.assertTrue(result["acceptance"]["no_relocation_points_at_either_target"])

    def test_only_one_genuine_call_survives_cfg_verification(self):
        result = m.build(m.ELF_PATH)
        genuine = [c for c in result["linear_sweep_candidates"]
                   if c["classification"] == "genuine_internal_forwarding"]
        self.assertEqual(len(genuine), 1)
        self.assertEqual(genuine[0]["owning_declared_function"], "_ZdaPv")
        self.assertEqual(genuine[0]["target_name"], "operator delete(void*) [_ZdlPv]")

    def test_most_linear_sweep_candidates_are_artifacts(self):
        result = m.build(m.ELF_PATH)
        artifacts = [c for c in result["linear_sweep_candidates"]
                     if c["classification"] == "linear_sweep_artifact_not_cfg_reachable"]
        self.assertGreater(len(artifacts), 0)
        for c in artifacts:
            self.assertFalse(c["cfg_reachable"])
            self.assertIsNone(c["owning_declared_function"])

    def test_no_genuine_external_caller_found(self):
        result = m.build(m.ELF_PATH)
        self.assertTrue(result["acceptance"]["no_genuine_external_caller_found"])

    def test_new_array_has_no_linear_sweep_candidates_at_all(self):
        result = m.build(m.ELF_PATH)
        new_array_hits = [c for c in result["linear_sweep_candidates"]
                           if "new[]" in c["target_name"]]
        self.assertEqual(new_array_hits, [])


if __name__ == "__main__":
    unittest.main()
