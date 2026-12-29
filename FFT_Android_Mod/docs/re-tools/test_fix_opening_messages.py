"""Regression checks for the New Game message groups in the pinned OBB."""
import json
import shutil
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fix_opening_messages as opening

# CI's regular unit-tests job checks out the OBB's Git LFS *pointer* file, not
# the real 815 MB object (`lfs: false` on every re-*.yml workflow; only the
# dedicated workflow_dispatch-only re-b01-obb-lfs-manual.yml materializes it).
# Skip this class there instead of failing, same reasoning
# test_b01_obb_xref_733.py documents for its own OBB_MATERIALIZED checks.
OBB_MATERIALIZED = opening.fat.OBB.is_file() and opening.fat.OBB.stat().st_size == opening.fat.SIZE


@unittest.skipUnless(OBB_MATERIALIZED, "real OBB not materialized (Git LFS pointer only)")
class TestOpening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with opening.fat.OBB.open("rb") as f:
            cls.translated = {i: data for i, _, data in opening.entries(f)}

    def test_all_groups_against_untranslated_obb(self):
        root = opening.fat.ROOT
        archive = root / "com.square_enix.android_googleplay.FFT_en2.zip"
        with zipfile.ZipFile(archive) as z, tempfile.TemporaryFile() as f:
            member, = [name for name in z.namelist() if name.endswith(".obb")]
            with z.open(member) as source:
                shutil.copyfileobj(source, f, 1024 * 1024)
            seen = []
            for index, _, original in opening.entries(f):
                seen.append(index)
                translated = self.translated[index]
                result = opening.repair(index, translated)
                self.assertEqual(len(result), len(translated))
                old = opening.boundaries(original[128:])
                new = opening.boundaries(result[128:])
                self.assertEqual(len(old), len(new))
                for offset, dest in zip(struct.unpack_from("<32I", original),
                                        struct.unpack_from("<32I", result)):
                    self.assertEqual(old.index(offset), new.index(dest))
                skip = 153 if index == 41 else 128
                if index == 38:
                    self.assertEqual(result[128:], translated[skip:])
                elif index == 42:
                    self.check_birthday(translated[skip:], result[128:])
                else:
                    self.check_join(translated[skip:], result[128:])
            self.assertEqual(seen, [38, 41, 42])

    def check_birthday(self, before, after):
        def messages(body):
            ends = opening.boundaries(body)
            return [opening.decode_bytes(body[a:b - 1]) for a, b in zip(ends, ends[1:])]
        old, new = messages(before), messages(after)
        changed = [i for i, pair in enumerate(zip(old, new)) if pair[0] != pair[1]]
        self.assertEqual(set(changed), set(opening.BIRTHDAY) - {1049, 1052, 1055})  # Aries, Câncer e Libra já estavam certos
        self.assertEqual(new[1046], old[1046].replace("no mes ou", "no mês ou"))
        source = json.loads((opening.TRANSLATION / "ptbr/entry42_help.json").read_text())["strings"]
        for i in opening.BIRTHDAY:
            self.assertEqual(new[i], source[i][0])

    def check_join(self, before, after):
        old = opening.boundaries(before)
        new = opening.boundaries(after)
        source = opening.TRANSLATION / "ptbr/entry41_join.json"
        messages = json.loads(source.read_text())["strings"]
        checked = 0
        for i, (a, b) in enumerate(zip(old, old[1:])):
            value = after[new[i]:new[i + 1]]
            text, term = messages[i + 5]
            if "{font:08}" in text and "{br}{font:00}" in text:
                checked += 1
                self.assertEqual(value, opening.encode_string(text, term))
                lines = text.split("{br}{font:00}")[1].split("{br}")
                self.assertLessEqual(len(lines), 2)
                for line in lines:
                    expanded = line.replace("{EB}", "x"*20).replace("{E4}", "0"*6)
                    self.assertLessEqual(len(expanded), 40, i + 5)
            else:
                self.assertEqual(before[a:b], value, i)
        self.assertEqual(checked, 235)
        self.assertFalse(any(after[new[-1]:]))

    def test_name_and_birthday(self):
        join = opening.repair(41, self.translated[41])
        help_text = opening.repair(42, self.translated[42])
        self.assertEqual(struct.unpack_from("<I", join, 8 * 4)[0], 6244)
        self.assertEqual(struct.unpack_from("<I", help_text, 23 * 4)[0], 8671)
        # Group 8, message 1. Group 23, messages 0, 1 and 2.
        self.assertEqual(join[128 + 6245:128 + 6251], bytes.fromhex("1b24303d24fe"))  # Ramza
        self.assertTrue(help_text[128 + 8671:].startswith(bytes.fromhex(
            "0d2c2a2c372895363824952724372495272895312436262c30283137325f")))
        self.assertEqual(opening.boundaries(join[128 + 6244:])[:3], [0, 1, 7])
        self.assertEqual(opening.boundaries(help_text[128 + 8671:])[:4],
                         [0, 125, 132, 141])

    def test_help_groups_start_at_message_boundaries(self):
        # #917: translated help kept the untranslated offsets from group 12 on.
        before = self.translated[38]
        starts = opening.boundaries(before[128:])
        stale = [g for g, x in enumerate(struct.unpack_from("<32I", before))
                 if x not in starts]
        self.assertEqual(stale, list(range(12, 32)))
        after = opening.repair(38, before)
        for offset in struct.unpack_from("<32I", after):
            self.assertIn(offset, starts)
        # The game reads F0-F3 as back-references; none may enter the header.
        self.assertFalse([b for b in after[:128] if 0xF0 <= b <= 0xF3])

    def test_reject_unknown_prefix_and_missing_terminator(self):
        with self.assertRaises(ValueError):
            opening.repair(41, bytes(len(self.translated[41])))
        with self.assertRaises(ValueError):
            opening.repair(42, self.translated[42].replace(b'\xfe', b'\x00', 1))
        with self.assertRaises(ValueError):
            opening.repair(38, self.translated[38].replace(b'\xfe', b'\x00', 1))


if __name__ == "__main__":
    unittest.main()
