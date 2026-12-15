"""R01 (#702) tests: real-loader slot value, real-code trace, synthetic cases.

Classes: REAL-LOADER (relocation), REAL-CODE (original ARM in Unicorn),
SYNTHETIC (injected game state; harness/branch evidence only), STATIC.
"""
import unittest

import semantic_evidence
import r01_sound_slot_runtime as m


class R01SoundSlotRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = semantic_evidence.ROOT / "src/lib/armeabi/libgl2jni.so"
        cls.facts = m.elf_facts(cls.path)

    def test_wrong_elf_rejected(self):
        with self.assertRaises(ValueError):
            m.read_elf(__file__)

    def test_slot_is_relative_reloc_into_relro_pointing_to_g_fftstate(self):
        rel = [r for r in self.facts["relocs"] if r["off"] == m.SLOT]
        self.assertEqual([(r["type"], r["sym"]) for r in rel], [(23, "")])
        self.assertTrue(any(a <= m.SLOT < b for a, b in self.facts["relro"]))
        value, size, _, _ = self.facts["sym"]["g_FFTState"]
        self.assertEqual((value, size), (m.G_FFTSTATE, m.G_FFTSTATE_SIZE))

    def test_real_loader_slot_value_is_base_plus_g_fftstate(self):
        for base in m.BASES:
            uc, applied, _ = m.load_image(self.facts, base)
            word = int.from_bytes(uc.mem_read(base + m.SLOT, 4), "little")
            self.assertEqual(word - base, m.G_FFTSTATE)
            self.assertEqual(applied[23], 6653)

    def test_real_code_pristine_bss_returns_before_chksedouble(self):
        for r1 in (0, 1):
            t = m.scenario(self.facts, m.BASES[0], r1)
            self.assertNotIn(m.CHKSEDOUBLE, t["pcs"])
            self.assertIn((m.SLOT, m.BASES[0] + m.G_FFTSTATE), t["reads"])
            self.assertEqual(t["writes"], [])

    def test_synthetic_state_reaches_chksedouble_and_boundary(self):
        t = m.scenario(self.facts, m.BASES[0], 1, g_word=1, v2icon=1)
        self.assertIn(m.CHKSEDOUBLE, t["pcs"])
        self.assertIn((m.V2ICON_SLOT, 1), t["reads"])
        t = m.scenario(self.facts, m.BASES[0], 1, g_word=1, v2icon=0,
                       until=m.BOUNDARY_NEXT_CALL)
        self.assertEqual(t["final_pc"], m.BOUNDARY_NEXT_CALL)

    def test_static_xrefs_find_slot_users_including_sound_body(self):
        hits = m.static_xrefs(self.facts)
        users = {m.owner(self.facts["func_starts"], a)
                 for a, e in hits if e == m.SLOT}
        self.assertIn(m.ENTRY, users)


if __name__ == "__main__":
    unittest.main()
