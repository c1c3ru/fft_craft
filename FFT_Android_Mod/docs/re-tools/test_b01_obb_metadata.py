"""Synthetic FAT metadata only. No LFS or Android dependency."""
import contextlib
import io
import json
import stat
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import b01_obb_metadata as obb


def volume():
    image = bytearray(obb.DATA + obb.CLUSTER)
    struct.pack_into("<HBHBHH", image, 11, 512, 8, 32, 2, 0, 0)
    struct.pack_into("<IIHHI", image, 32, 1593012, 1560, 0, 0, 2)
    image[510:512] = b"\x55\xaa"
    for sector in (32, 1592):
        struct.pack_into("<II", image, sector*512+8, 0x0fffffff, 0x0fffffff)
    name = "sample.dat".encode("utf-16le") + bytes(2) + b"\xff"*4
    entry = bytearray(32)
    entry[:11] = b"SAMPLE  DAT"
    entry[11] = 32
    struct.pack_into("<HI", entry, 26, 3, 9)
    checksum = 0
    for octet in entry[:11]:
        checksum = (checksum // 2 + 128*(checksum % 2) + octet) % 256
    lfn = bytes([65])+name[:10]+bytes([15, 0, checksum])+name[10:22]+bytes(2)+name[22:]
    image[obb.DATA:obb.DATA+64] = lfn + entry
    return image


class MetadataTests(unittest.TestCase):
    def test_only_directory_is_read(self):
        # Payload cluster 3 is deliberately absent from this image.
        self.assertEqual(obb.inventory(io.BytesIO(volume())), ({"/sample.dat": 9}, 1, 2))

    def test_invalid_volume(self):
        for offset, mask in ((510, 128), (32*512, 128), (obb.DATA+13, 128), (obb.DATA+60, 9)):
            with self.subTest(offset=offset):
                data = volume()
                data[offset] ^= mask
                with self.assertRaises(ValueError):
                    obb.inventory(io.BytesIO(data))

    def test_invalid_chains(self):
        for next_cluster in (0, 1, 2, 3, obb.LIMIT, 0xffffff7):
            with self.subTest(next_cluster=next_cluster):
                data = volume()
                for sector in (32, 1592):
                    struct.pack_into("<I", data, sector*512+12, next_cluster)
                with self.assertRaises(ValueError):
                    obb.inventory(io.BytesIO(data))

    def test_no_parsing_before_size_and_digest(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(obb, "inventory") as parse:
            path = Path(tmp) / "fixture"
            path.write_bytes(b"fake")
            with self.assertRaisesRegex(ValueError, "size mismatch"):
                obb.audit(path, path.parent)
            with patch.object(obb, "SIZE", 4), self.assertRaisesRegex(ValueError, "SHA-256"):
                obb.audit(path, path.parent)
            parse.assert_not_called()

    def test_exact_path_and_candidate_are_distinct(self):
        summary, manifest = obb.reports({"/data/sample.dat": 1, "/other/sample.dat": 2},
                                        3, 5, {"smali": {"data/sample.dat"}, "elf": {"sample.dat"}})
        self.assertEqual(summary["exact_path_matches"], 1)
        self.assertEqual(summary["unresolved"], 1)
        self.assertEqual(summary["basename_candidates"], 2)
        self.assertFalse(summary["runtime_reachability_proven"])
        self.assertNotIn("sample.dat", json.dumps([summary, manifest]))
        self.assertNotIn("path_sha256", json.dumps(summary))
        self.assertEqual(manifest["files"][1]["reference"], "unresolved")

    def test_private_manifest_is_exclusive(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "private.json"
            args = ["audit", "--private-manifest", str(target)]
            with patch("sys.argv", args), patch.object(obb, "audit", return_value=({}, {"files": []})):
                with contextlib.redirect_stdout(io.StringIO()) as public:
                    obb.main()
                self.assertEqual(json.loads(public.getvalue()), {})
                self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
                self.assertEqual(json.loads(target.read_text()), {"files": []})
                with self.assertRaises(FileExistsError):
                    obb.main()


if __name__ == "__main__":
    unittest.main()
