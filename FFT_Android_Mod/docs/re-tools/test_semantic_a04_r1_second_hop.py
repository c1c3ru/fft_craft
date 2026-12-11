"""Second-hop R1 provenance stays bounded, honest and reuses hop-1 evidence."""
import unittest
from pathlib import Path
from unittest import mock

import semantic_a04_r1_second_hop as target


def fake_hop1():
    return {"total_source_to_function_a32_edges": 3, "records": [
        {"downstream_callsite": "000a3c4c", "source_abi_register": "r1",
         "owner_function": {"name": "BMP_LoadFile", "start": "000a3be0"},
         "sample_upstream_callers": [
             {"pc": "000a3e7c", "word_le": "00000000",
              "target": "000a3be0", "static_only": True}]},
        {"downstream_callsite": "000b8170", "source_abi_register": "r0",
         "owner_function": {"name": "FileFind", "start": "000b8158"},
         "sample_upstream_callers": [
             {"pc": "002804dc", "word_le": "00000000",
              "target": "000b8158", "static_only": True},
             {"pc": "002b11a8", "word_le": "00000000",
              "target": "000b8158", "static_only": True}]},
    ]}


class SecondHopTests(unittest.TestCase):
    def test_owning_symbols_filters_by_containment(self):
        symbols = [(0x1000, 0x1040, "a"), (0x2000, 0x2010, "b")]
        self.assertEqual(target.owning_symbols(symbols, 0x1010), [symbols[0]])
        self.assertEqual(target.owning_symbols(symbols, 0x3000), [])

    @mock.patch.object(target.semantic_evidence, "read_function")
    def test_disassemble_to_call_rejects_wrong_target(self, read_function):
        # mov r0, r1 ; bl 0x2000 encoded, but caller expects target 0x3000
        read_function.return_value = bytes.fromhex("0100a0e1") + bytes.fromhex("fe03004b")
        stream, scope = target.disassemble_to_call(
            Path("x"), [(0x1000, 0x1010, "f")], 0x1004, 0x3000)
        self.assertEqual(stream, [])
        self.assertFalse(scope["complete_to_callsite"])

    @mock.patch.object(target.semantic_evidence, "read_function")
    def test_disassemble_to_call_accepts_matching_bl(self, read_function):
        from semantic_a04_b6620_xrefs import encode_test_bl
        import struct
        mov = struct.pack("<I", 0xe1a00001)  # mov r0, r1
        bl_word = encode_test_bl(0x1004, 0x3000)
        read_function.return_value = mov + struct.pack("<I", bl_word)
        stream, scope = target.disassemble_to_call(
            Path("x"), [(0x1000, 0x1010, "f")], 0x1004, 0x3000)
        self.assertTrue(scope["complete_to_callsite"])
        self.assertEqual(stream[-1]["mnemonic"], "bl")

    @mock.patch.object(target, "elf_function_symbols", return_value=[])
    @mock.patch.object(target, "one_hop", return_value=fake_hop1())
    @mock.patch.object(target.hashlib, "sha256")
    def test_second_hop_counts_edges_and_reuses_hop1(self, sha, hop1, syms):
        sha.return_value.hexdigest.return_value = target.SHA
        with mock.patch.object(Path, "read_bytes", return_value=b"fixture"), \
             mock.patch.object(target, "disassemble_to_call",
                                return_value=([], {"complete_to_callsite": False,
                                                    "truncated": False,
                                                    "owner_start": "0",
                                                    "reason": "x"})):
            data = target.second_hop(Path("synthetic.elf"))
        self.assertEqual(data["total_second_hop_edges"], 3)
        self.assertTrue(all(e["candidate_source_kind"] == "undecodable_context"
                             for e in data["edges"]))
        self.assertEqual(data["bounded_nul_sources_proven"], 0)
        self.assertEqual(data["new_certificates"], 0)
        self.assertFalse(data["global_reachability_verified"])

    @mock.patch.object(target, "elf_function_symbols", return_value=[])
    @mock.patch.object(target, "one_hop",
                        return_value={"total_source_to_function_a32_edges": 1,
                                      "records": [
                            {"downstream_callsite": "x", "source_abi_register": "r0",
                             "sample_upstream_callers": []}]})
    @mock.patch.object(target.hashlib, "sha256")
    def test_edge_count_baseline_enforced(self, sha, hop1, syms):
        sha.return_value.hexdigest.return_value = target.SHA
        with mock.patch.object(Path, "read_bytes", return_value=b"fixture"):
            with self.assertRaisesRegex(ValueError, "diverged from hop-1 edge total"):
                target.second_hop(Path("synthetic.elf"))

    @mock.patch.object(target.hashlib, "sha256")
    def test_original_sha_mismatch_rejected(self, sha):
        sha.return_value.hexdigest.return_value = "bad"
        with mock.patch.object(Path, "read_bytes", return_value=b"fixture"):
            with self.assertRaisesRegex(ValueError, "ELF SHA changed"):
                target.second_hop(Path("wrong.elf"))


if __name__ == "__main__":
    unittest.main()
