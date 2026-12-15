#!/usr/bin/env python3
"""#720 item (ii), host-only: real C decoder (decode_record.c, o mesmo do adaptador)
sobre registros reais de base/g2d.dat do OBB 202000, com capacidade exata, exata-1
e as capacidades das familias m_WorkMem (4195328) e RAW_GetBuf (131072).
Imprime so numeros (retorno, escrito, guarda intacta); nao exporta payload.
Isto NAO exercita o jogo nem o adaptador dat_android.c (que so compara com m_WorkMem).
Uso: b01_g2d_limits_720.py <obb>"""
import ctypes as c
import json
import os
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

import b01_g2d_capacity_720 as cap

ROOT = Path(__file__).resolve().parents[2]
NAMES = {0: "OK", 1: "HEADER", 2: "SHORT_INPUT", 3: "SHORT_OUTPUT", 4: "FORMAT",
         5: "TRAILING", 6: "SIZE"}
RECORDS = [3, 130, 132, 133, 149, 160]
FAMILIES = {"m_WorkMem": cap.WORKMEM_USABLE, "RAW_GetBuf": cap.RAW_GETBUF_CAPACITY}


def main():
    dat = cap.read_g2d(Path(sys.argv[1]))
    with tempfile.TemporaryDirectory() as d:
        lib = Path(d) / "dec.so"
        subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-O2", "-shared", "-fPIC",
                        str(ROOT / "native/decoder/decode_record.c"), "-lz", "-o", str(lib)],
                       check=True)
        f = c.CDLL(str(lib)).fft_decode_record
        f.argtypes = [c.c_void_p, c.c_size_t, c.c_size_t, c.c_void_p, c.c_size_t,
                      c.c_size_t, c.POINTER(c.c_size_t)]
        f.restype = c.c_int
        table, _ = struct.unpack_from("<II", dat, 8)
        out = []
        for r in RECORDS:
            off, n = struct.unpack_from("<II", dat, table + 16 * r)
            rec = dat[off:off + n]
            inflated = len(zlib.decompress(rec[16:], 15))
            caps = {"exact": inflated, "exact-1": inflated - 1, **FAMILIES}
            row = {"record": r, "inflated": inflated, "cases": {}}
            for label, cp in caps.items():
                guard = b"\xa5" * 64
                buf = c.create_string_buffer(guard + bytes(cp) + guard, cp + 128)
                w = c.c_size_t(0)
                rc = f(rec, len(rec), len(rec), c.byref(buf, 64), cp, 0, c.byref(w))
                raw = buf.raw
                row["cases"][label] = {"capacity": cp, "rc": NAMES.get(rc, rc),
                                       "written": w.value,
                                       "guards_intact": raw[:64] == guard and raw[-64:] == guard}
            out.append(row)
        print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
