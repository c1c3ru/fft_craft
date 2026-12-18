"""Every BL to CFILE_DAT::Decode in the pinned ELF is either bounded by the
Android adapter or explicitly left on the legacy decoder (RAW_GetBuf)."""
import pathlib
import re
import struct
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"
SOURCE = ROOT / "native/jni/dat_android.c"
DECODE = 0xB6E70
# Destination is CEGL2_TEX_HYBRID::RAW_GetBuf (131072 B), not m_WorkMem.
LEGACY = {0x2AFEE8, 0x2AFF78}


def bl_callers(data, target):
    found = set()
    for at in range(0, len(data) - 3, 4):
        word = struct.unpack_from("<I", data, at)[0]
        if word >> 24 != 0xEB:
            continue
        offset = word & 0xFFFFFF
        if offset & 0x800000:
            offset -= 1 << 24
        if at + 8 + 4 * offset == target:
            found.add(at)
    return found


def adapter_sites():
    text = SOURCE.read_text()
    body = re.search(r"sites\[\]\s*=\s*\{(.*?)\}", text, re.S).group(1)
    return {int(value, 16) for value in re.findall(r"0x[0-9a-fA-F]+", body)}


class AdapterSites(unittest.TestCase):
    def test_bounded_and_legacy_sites_cover_every_decode_call(self):
        callers = bl_callers(ELF.read_bytes(), DECODE)
        self.assertEqual(len(callers), 14)
        self.assertEqual(
            {hex(a) for a in adapter_sites()},
            {hex(a) for a in callers - LEGACY},
        )


if __name__ == "__main__":
    unittest.main()
