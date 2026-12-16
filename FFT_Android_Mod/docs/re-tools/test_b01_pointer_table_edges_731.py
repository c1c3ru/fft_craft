"""#731: interprocedural proof of the libvorbis pointer-table edges.

The 32 `unreached_unresolved` sources of #489 live in three functions
(0x88d70, 0x890ec, 0x8e634) reached only through the libvorbis
exportbundle structs, dispatched via a PIC GOT slot -- never through a
text literal. This tool resolves those dispatches statically, confirms
each key slice by bounded Unicorn microexecution, and proves the 32
edges from reached code. The #730 source (0x2ca89c) is out of scope.
"""
import json
import unittest
from pathlib import Path

from capstone import CS_ARCH_ARM, CS_MODE_ARM, Cs

import b01_pointer_table_edges_731 as edges

ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = Path(__file__).resolve().parents[3]
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"
ARTIFACT = ROOT / "docs/re-results/B01_POINTER_TABLE_EDGES_731.json"

DATA_RANGES = {
    "datarelro.local": (0x3430A8, 0x344918),
    "datarelro": (0x344920, 0x345D94),
    "got": (0x345EE4, 0x348000),
}


def _disasm(hex_bytes, addr=0x1000):
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    md.detail = True
    return list(md.disasm(bytes.fromhex(hex_bytes), addr))[0]


class IsConditionalSyntheticTests(unittest.TestCase):
    """Capstone puts the condition suffix in the mnemonic, so comparing
    mnemonics loses predicated instructions. `is_conditional` must use
    `ins.cc` (14=AL, 15=NV are unconditional)."""

    def test_beq_is_conditional(self):
        self.assertTrue(edges.is_conditional(_disasm("0000000a")))

    def test_ble_is_conditional(self):
        # Regressao: o enum cc do capstone e 1-based (LE=14, AL=15); com
        # o conjunto errado (14, 15) o `ble` era tratado como
        # incondicional e bloqueava o rastreio em 0x8e6d8.
        self.assertTrue(edges.is_conditional(_disasm("000000da")))

    def test_b_is_not_conditional(self):
        self.assertFalse(edges.is_conditional(_disasm("000000ea")))

    def test_blxeq_is_conditional(self):
        self.assertTrue(edges.is_conditional(_disasm("30ff2f01")))

    def test_blx_is_not_conditional(self):
        self.assertFalse(edges.is_conditional(_disasm("30ff2fe1")))


class WritesRegSyntheticTests(unittest.TestCase):
    def test_ldr_writes_its_destination_only(self):
        ins = _disasm("00309fe5")  # ldr r3, [pc, #0]
        self.assertTrue(edges.writes_reg(ins, "r3"))
        self.assertFalse(edges.writes_reg(ins, "r2"))

    def test_cmp_writes_no_general_register(self):
        ins = _disasm("000053e3")  # cmp r3, #0
        self.assertFalse(edges.writes_reg(ins, "r3"))
        self.assertFalse(edges.writes_reg(ins, "r0"))

    def test_mov_writes_its_destination(self):
        ins = _disasm("0030a0e1")  # mov r3, r0
        self.assertTrue(edges.writes_reg(ins, "r3"))

    def test_bx_lr_writes_pc(self):
        ins = _disasm("1eff2fe1")  # bx lr
        self.assertTrue(edges.writes_pc(ins))


class IndexShiftSyntheticTests(unittest.TestCase):
    """O deslocamento do indice vem de `operand.shift`, nao de
    `mem.scale` (sempre 1) nem `mem.lshift` (sempre 0). Com scale=1 o
    `ldr r4, [ip, r2]` de 0x8e6f0 lia 0x3440e0 em vez de 0x345f1c."""

    def test_no_shift_is_zero(self):
        ins = _disasm("02409ce7")  # ldr r4, [ip, r2]
        self.assertEqual(edges._index_shift(ins.operands[1]), 0)

    def test_lsl_2_is_two(self):
        ins = _disasm("0e2199e7")  # ldr r2, [sb, lr, lsl #2]
        self.assertEqual(edges._index_shift(ins.operands[1]), 2)


class ClassifyLiteralSyntheticTests(unittest.TestCase):
    def test_got_slot_offset(self):
        self.assertEqual(edges.classify_literal(0x345F18, DATA_RANGES),
                         ("literal_got", 0x345F18))

    def test_table_slot_value(self):
        # Inside [TABLE_LO, TABLE_HI] the table class wins over the
        # section class: a table slot is a table value first.
        self.assertEqual(edges.classify_literal(0x34315C, DATA_RANGES),
                         ("literal_table", 0x34315C))

    def test_datarelro_local_value_outside_the_table(self):
        self.assertEqual(edges.classify_literal(0x343200, DATA_RANGES),
                         ("literal_datarelro.local", 0x343200))

    def test_unrelated_value(self):
        self.assertEqual(edges.classify_literal(0x1234, DATA_RANGES),
                         ("literal_other", 0x1234))

    def test_unreadable_literal(self):
        self.assertEqual(edges.classify_literal(None, DATA_RANGES),
                         ("literal_unreadable", None))


class UniquenessSyntheticTests(unittest.TestCase):
    def test_each_target_has_exactly_one_slot(self):
        relocs = {0x34315C: 0x88D70, 0x343160: 0x890EC, 0x343190: 0x8E634,
                  0x344920: 0x343180, 0x9999: 0x1234}
        out = edges.uniqueness(relocs)
        self.assertEqual(out["slots_per_target"],
                         {"00088d70": ["0034315c"],
                          "000890ec": ["00343160"],
                          "0008e634": ["00343190"]})

    def test_slots_into_table_exclude_the_table_itself_and_unrelated(self):
        relocs = {0x34315C: 0x88D70, 0x344920: 0x343180, 0x9999: 0x1234}
        out = edges.uniqueness(relocs)
        self.assertEqual(out["slots_into_table"],
                         [{"slot_addr": "00344920", "value": "00343180"}])


class NeighborStatusSyntheticTests(unittest.TestCase):
    def test_counts_sources_inside_each_interval(self):
        classification = {"sources": [
            {"source_addr": "00088e68",
             "classification": "unreached_unresolved"},
            {"source_addr": "00089150",
             "classification": "unreached_unresolved"},
            {"source_addr": "00088e00",
             "classification": "code_reached_direct_cfg"},
        ]}
        intervals = [(0x88D70, 0x890EC, 0), (0x890EC, 0x89400, 1)]
        slots = [{"addr": "0034315c", "target": "00088d70"},
                 {"addr": "00343160", "target": "000890ec"}]
        out = edges.neighbor_status(classification, intervals, slots)
        self.assertEqual(out[0]["sources_in_interval"],
                         {"unreached_unresolved": 1,
                          "code_reached_direct_cfg": 1})
        self.assertEqual(out[1]["sources_in_interval"],
                         {"unreached_unresolved": 1})


class ExprTests(unittest.TestCase):
    def test_repr(self):
        self.assertEqual(repr(edges.Expr("int", 0x88D70)), "0x88d70")
        self.assertEqual(repr(edges.Expr("unknown")), "?")
        self.assertIn("Mem(", repr(edges.Expr(
            "mem", base=edges.Expr("int", 0x1000), disp=0x10)))


class RealElfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = edges.build(ELF, REPO_ROOT)

    def test_elf_identity(self):
        self.assertEqual(self.report["original_elf_sha256"],
                         edges.ELF_SHA256)

    def test_table_reverified_against_committed_artifact(self):
        table = self.report["table_reverified"]
        self.assertTrue(table["matches_committed_artifact"])
        self.assertEqual(table["slot_count"], 18)

    def test_each_target_function_has_exactly_one_relocation_slot(self):
        self.assertEqual(self.report["uniqueness"]["slots_per_target"],
                         {"00088d70": ["0034315c"],
                          "000890ec": ["00343160"],
                          "0008e634": ["00343190"]})

    def test_only_the_three_known_slots_point_into_the_table(self):
        self.assertEqual(self.report["uniqueness"]["slots_into_table"], [
            {"slot_addr": "00344920", "value": "00343180"},
            {"slot_addr": "00344930", "value": "00343148"},
            {"slot_addr": "00344934", "value": "00343164"},
        ])

    def test_indirect_sweep_counts(self):
        sweep = self.report["indirect_sweep"]
        self.assertEqual(sweep["arm_sites_total"], 464)
        self.assertEqual(sweep["thumb_sites_total"], 5)

    def test_got_arrays_are_the_three_libvorbis_registries(self):
        arrays = self.report["got_arrays"]
        self.assertEqual(set(arrays), {"_mapping_P", "_floor_P", "_residue_P"})
        self.assertEqual(arrays["_mapping_P"]["elements"], 1)
        self.assertEqual(arrays["_floor_P"]["elements"], 2)
        self.assertEqual(arrays["_residue_P"]["elements"], 3)

    def test_key_dispatch_sites_resolve_to_the_expected_targets(self):
        resolved = {d["site"]: d for d in self.report["dispatch_resolutions"]
                    if d["resolved"]}
        mapping = resolved["0009ce64"]
        self.assertEqual(mapping["array"], "_mapping_P")
        self.assertEqual(mapping["field"], 0x10)
        self.assertEqual(mapping["targets_by_index"][0]["target"], "0008e634")
        floor14 = resolved["0008e744"]
        self.assertEqual(floor14["array"], "_floor_P")
        self.assertEqual(floor14["field"], 0x14)
        self.assertEqual(floor14["targets_by_index"][0]["target"], "00088d70")
        floor18 = resolved["0008ea78"]
        self.assertEqual(floor18["array"], "_floor_P")
        self.assertEqual(floor18["field"], 0x18)
        self.assertEqual(floor18["targets_by_index"][0]["target"], "000890ec")

    def test_microexecution_confirms_all_eight_dispatch_cases(self):
        micro = self.report["microexecution"]
        self.assertEqual(micro["ran"], 8)
        self.assertEqual(micro["matched"], 8)
        for case in micro["cases"]:
            self.assertTrue(case["matched"], case["name"])
            self.assertEqual(case["result"]["reg_value"], case["expected"])

    def test_all_32_verdicts_are_proven(self):
        self.assertEqual(self.report["verdict_counts"], {"proven": 32})
        self.assertEqual(len(self.report["verdicts"]), 32)
        for verdict in self.report["verdicts"]:
            self.assertEqual(verdict["verdict"], "proven", verdict)

    def test_proven_functions_are_exactly_the_three_targets(self):
        self.assertEqual(set(self.report["proven_functions"]),
                         {"00088d70", "000890ec", "0008e634"})

    def test_the_730_source_is_not_in_the_verdicts(self):
        sources = {v["source_addr"] for v in self.report["verdicts"]}
        self.assertNotIn("002ca89c", sources)

    def test_classification_counts_are_unchanged_by_this_tool(self):
        unchanged = self.report["classification_unchanged"]
        self.assertEqual(unchanged["total_sources"], 2126)
        self.assertEqual(unchanged["unreached_unresolved"], 33)

    def test_committed_artifact_matches_regeneration(self):
        self.assertEqual(json.loads(ARTIFACT.read_text()), self.report)


if __name__ == "__main__":
    unittest.main()
