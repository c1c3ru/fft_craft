"""Offline regression checks for the recorded #570 Android run."""
import json
import unittest

import t06_android_allocator as probe


class AndroidAllocator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((probe.HERE.parent / "re-results/T06_570_ANDROID.json").read_text())
        cls.lines = cls.report["trace"]

    def test_original_and_source_binding(self):
        self.assertEqual(probe.digest(probe.ELF), probe.SHA)
        self.assertEqual(self.report["original_elf_sha256"], probe.SHA)
        self.assertEqual(self.report["source_sha256"], probe.digest(probe.SOURCE))
        self.assertEqual(self.report["abi"], "armeabi-v7a")
        self.assertEqual(self.report["new_semantic_certificates"], 0)
        probe.verify(self.lines)

    def test_missing_or_extra_event(self):
        for lines in (self.lines[:-1], self.lines + ["ok"]):
            with self.assertRaises(ValueError):
                probe.verify(lines)

    def test_no_growth_or_leak(self):
        for bad in ("heap 1 1 1", "heap 1 1048577 2"):
            with self.assertRaises(ValueError):
                probe.verify([bad] + self.lines[1:])

    def test_wrong_exit_or_limit(self):
        for i, line in enumerate(self.lines):
            if "status=" in line:
                bad = line.rsplit("=", 1)[0] + "=11"
                with self.subTest(line=line), self.assertRaises(ValueError):
                    probe.verify(self.lines[:i] + [bad] + self.lines[i+1:])
        changed = [s.replace("4294967295", "4294967294") for s in self.lines]
        with self.assertRaises(ValueError):
            probe.verify(changed)

    def test_handler_slot_in_zero_initialized_bss(self):
        from elftools.elf.elffile import ELFFile
        with probe.ELF.open("rb") as stream:
            elf = ELFFile(stream)
            bss = elf.get_section_by_name(".bss")
            stream.seek(next(elf.address_offsets(0x2c99a6)))
            self.assertEqual(stream.read(2), bytes.fromhex("7844"))
            stream.seek(next(elf.address_offsets(0x2c99b0)))
            slot = 0x2c99a6 + 4 + int.from_bytes(stream.read(4), "little")
            self.assertEqual(slot, 0x19de4c8)
            self.assertEqual(bss["sh_type"], "SHT_NOBITS")
            self.assertTrue(bss["sh_addr"] <= slot <= bss["sh_addr"] + bss["sh_size"] - 4)
