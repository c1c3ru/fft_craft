"""A04.2 five destinations as bounded units; no certificates."""
import unittest
from pathlib import Path

import semantic_a04_destinations_unit as unit

BINARY = Path(__file__).resolve().parents[2] / "src/lib/armeabi/libgl2jni.so"


class DestinationsUnitTests(unittest.TestCase):
    def test_plt_relocation_proof_names_imported_symbols(self):
        proof = unit.prove_static(BINARY)
        self.assertEqual(proof["000714dc"]["imported_symbol"], "free")
        self.assertEqual(proof["000714e8"]["imported_symbol"], "malloc")

    def test_d4_model_branches(self):
        self.assertEqual(unit.d4_model(0, unit.MASK, 7), (0, []))
        r0, stores = unit.d4_model(1, 7, unit.MASK)
        self.assertEqual((r0, stores), (0, []))
        r0, stores = unit.d4_model(1, 7, 9)
        self.assertEqual(r0, unit.OBJ + 0x59c + 0x158)
        self.assertEqual([v for _, v in stores], [unit.MASK, unit.MASK])

    def test_d3_d4_d7_unicorn_units(self):
        for seed in (0, 0x12345678, 0xffffffff):
            unit.execute_d3(BINARY, seed, 0x90000000)
            for dev, data in ((unit.MASK, 7), (7, unit.MASK), (7, 9)):
                unit.execute_d4(BINARY, seed, 0, 2, dev, data)
            for value in (0, 1, 0xffffffff):
                unit.execute_d7(BINARY, seed, 0x40000000, value)

    def test_snapshot_cannot_create_certification(self):
        state = unit.snapshot({}, {"000714dc": 32})
        self.assertEqual(state["new_certificates"], 0)
        self.assertEqual(state["failed"], 0)
        self.assertIn("not claimed", unit.report(
            unit.snapshot({}, {k: 1 for k in
                               ("000714dc", "000714e8", "000ab674",
                                "000b461c", "002b1bb0")})))

if __name__ == "__main__":
    unittest.main()
