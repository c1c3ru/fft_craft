"""Tests for b01_obb_xref_733.py: synthetic logic + real-ELF/OBB/Smali evidence checks."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import b01_obb_xref_733 as xref

ROOT = Path(__file__).resolve().parents[2]
# CI's regular unit-tests job checks out the OBB's Git LFS *pointer* file, not
# the real 815 MB object (`lfs: false` on every re-*.yml workflow; only the
# dedicated workflow_dispatch-only re-b01-obb-lfs-manual.yml materializes it).
# Skip the real-OBB tests there instead of failing, same reasoning
# test_b01_obb_metadata.py documents for why it never reads the real OBB.
OBB_MATERIALIZED = xref.obb.OBB.is_file() and xref.obb.OBB.stat().st_size == xref.obb.SIZE


class ClassifySyntheticTests(unittest.TestCase):
    def test_known_evidence_requires_basename_token_match(self):
        # fftpack.bin is in KNOWN_EVIDENCE; if the token scan disagrees, that is
        # an internal inconsistency this tool must refuse to paper over.
        with self.assertRaises(xref.ObbXrefError):
            xref.classify({"/base/fftpack.bin": 10}, {"elf": set(), "smali": set()})

    def test_found_entry_carries_evidence_and_unresolved_does_not(self):
        files = {"/base/fftpack.bin": 10, "/base/unknown.pak": 5}
        tokens = {"elf": {"fftpack.bin"}, "smali": set()}
        entries = xref.classify(files, tokens)
        found, unresolved = entries
        self.assertEqual(found["reference"], "found")
        self.assertIn("evidence", found)
        self.assertEqual(unresolved["reference"], "unresolved")
        self.assertNotIn("evidence", unresolved)

    def test_unresolved_entries_never_carry_the_real_path(self):
        files = {"/base/some/secret_name.pak": 7}
        tokens = {"elf": set(), "smali": set()}
        entries = xref.classify(files, tokens)
        self.assertEqual(len(entries), 1)
        self.assertNotIn("path", entries[0])
        self.assertNotIn("secret_name", str(entries[0]))

    def test_candidate_matches_on_basename_not_full_path(self):
        files = {"/dir_a/music.dat": 1, "/dir_b/music.dat": 2}
        tokens = {"elf": {"music.dat"}, "smali": set()}
        entries = xref.classify(files, tokens)
        self.assertTrue(all(e["reference"] == "found" for e in entries))
        self.assertEqual(entries[0]["exact_sources"], [])


class RealEvidenceTests(unittest.TestCase):
    def test_elf_sha256_pinned(self):
        import hashlib
        self.assertEqual(hashlib.sha256(xref.ELF.read_bytes()).hexdigest(), xref.ELF_SHA256)

    def test_elf_evidence_verifies_against_real_binary(self):
        result = xref.verify_elf_evidence(xref.ELF)
        self.assertEqual(result["table_order"], ["sound.dat", "g2d.dat", "music.dat"])
        self.assertEqual(result["table_base"], "0034490c")

    def test_elf_evidence_rejects_wrong_table_order(self):
        with patch.object(xref, "TABLE_NAMES", ["g2d.dat", "sound.dat", "music.dat"]):
            with self.assertRaises(xref.ObbXrefError):
                xref.verify_elf_evidence(xref.ELF)

    def test_elf_evidence_rejects_wrong_string_address(self):
        with patch.object(xref, "STRING_VAS", {**xref.STRING_VAS, "g2d.dat": 0x2DF339}):
            with self.assertRaises(xref.ObbXrefError):
                xref.verify_elf_evidence(xref.ELF)

    def test_smali_evidence_verifies_against_real_file(self):
        result = xref.verify_smali_evidence()
        self.assertEqual(result["file"], "GL2JNIActivity$9$3.smali")

    def test_smali_evidence_rejects_unrelated_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.smali"
            fake.write_text(".method public foo()V\n    return-void\n.end method\n")
            with patch.object(xref, "MOVIE_SMALI", fake):
                with self.assertRaises(xref.ObbXrefError):
                    xref.verify_smali_evidence()

    @unittest.skipUnless(OBB_MATERIALIZED, "real OBB not materialized (Git LFS pointer only)")
    def test_build_matches_the_documented_5_found_18_unresolved_split(self):
        result = xref.build()
        self.assertEqual(result["entry_count"], 23)
        self.assertEqual(result["found"], 5)
        self.assertEqual(result["unresolved"], 18)
        self.assertFalse(result["acceptance"]["promoted_by_name_match_alone"])

    @unittest.skipUnless(OBB_MATERIALIZED, "real OBB not materialized (Git LFS pointer only)")
    def test_committed_artifact_matches_regeneration(self):
        import json
        artifact = ROOT / "docs/re-results/B01_OBB_XREF_733.json"
        committed = json.loads(artifact.read_text())
        self.assertEqual(committed, xref.build())

    @unittest.skipUnless(OBB_MATERIALIZED, "real OBB not materialized (Git LFS pointer only)")
    def test_build_never_leaks_an_unresolved_path(self):
        import json
        result = xref.build()
        dumped = json.dumps(result)
        for entry in result["entries"]:
            self.assertNotIn("path", entry)
        # None of the known, already-public names should appear attached to an
        # *unresolved* entry's own fields (only inside the found/evidence text).
        unresolved_blobs = [json.dumps(e) for e in result["entries"] if e["reference"] == "unresolved"]
        for blob in unresolved_blobs:
            for name in ("fftpack.bin", "sound.dat", "g2d.dat", "music.dat", "09.mp4"):
                self.assertNotIn(name, blob)


if __name__ == "__main__":
    unittest.main()
