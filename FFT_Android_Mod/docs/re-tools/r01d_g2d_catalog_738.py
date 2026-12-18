#!/usr/bin/env python3
"""R01D / #738 - classifica registros de base/g2d.dat (OBB 202000) pelo cabecalho que
CG2D_LOADER::Load (0xa2240) do ELF ARM 1002 aceita, e compara indice ELF cru x mapeado (-15).

Uso: python3 -I r01d_g2d_catalog_738.py <g2d.dat> [--json saida.json]
Somente numeros/hashes curtos; nenhum payload e gravado.

Predicados reimplementados (leitura do disassembly, ELF bf913415...):
  P1 (0xa341c, decoder tipo 'TGA/BMP' de 0xa3e34): b0|b1<<8 == 0 e (b2|b3<<8) in {1,2}; ou b0='B' b1='M'.
     Condicao NECESSARIA (os checks seguintes de 0xa3518/0xa36e8 nao sao modelados).
  P2 (0xa6618, decoder 0xa6c90): u32 little-endian em +0 == 0x10. Necessaria.
  P3 (0xa574c, decoder 0xa5d90): w=int16@0xc, h=int16@0xe; exige (w-1) <= 0x7ffe (sem sinal) e h > 0.
     Necessaria (a tabela de bpp@0x10 nao e modelada).
Um registro so pode ser aceito se ao menos um predicado passar. 'sem_candidato' = nenhum passa => 0xa2240 devolve 1.
"""
import hashlib
import json
import struct
import sys
import zlib


def load(path):
    d = open(path, 'rb').read()
    magic, ver, tab, cnt = struct.unpack('<4sIII', d[:16])
    ent = [struct.unpack('<IIII', d[tab + 16 * i:tab + 16 * i + 16]) for i in range(cnt)]
    return d, ent


def decode(d, ent, i):
    off, size, _t, _z = ent[i]
    e = d[off:off + size]
    if e[:3] != b'YOX':
        return e
    flags = struct.unpack('<I', e[4:8])[0]
    if flags & 2:
        return zlib.decompressobj().decompress(e[16:])
    return e[16:]


def p1(b):
    if len(b) < 18:
        return False
    if b[0] == 0x42 and b[1] == 0x4d:
        return True
    if (b[0] | (b[1] << 8)) == 0:
        return (b[2] | (b[3] << 8)) in (1, 2)
    return False


def p2(b):
    return len(b) >= 8 and struct.unpack('<I', b[:4])[0] == 0x10


def p3(b):
    if len(b) < 0x12:
        return False
    w, h = struct.unpack('<hh', b[0xc:0x10])
    return ((w - 1) & 0xffffffff) <= 0x7ffe and h > 0


def classify(b):
    return {'P1': p1(b), 'P2': p2(b), 'P3': p3(b)}


def row(d, ent, i):
    b = decode(d, ent, i)
    c = classify(b)
    tga = None
    if p1(b) and b[0] != 0x42:
        w, h = struct.unpack('<HH', b[12:16])
        tga = {'tipo': b[2], 'w': w, 'h': h, 'bpp': b[16], 'desc': b[17]}
    return {'idx': i, 'inflado': len(b), 'sha256_12': hashlib.sha256(b).hexdigest()[:12],
            'hdr8': b[:8].hex(), 'pred': c, 'aceitavel': any(c.values()), 'tga': tga}


def main():
    d, ent = load(sys.argv[1])
    out = {'g2d_sha256': hashlib.sha256(d).hexdigest(), 'entradas': len(ent)}
    # chamador 0x2b5f80 (thread Main): ELF 142/145/146; adaptador: -15
    pares = [(142, 127), (145, 130), (146, 131), (143, 128), (144, 129), (147, 132), (148, 133), (149, 134)]
    out['pares'] = []
    for elf, obb in pares:
        out['pares'].append({'elf_idx': elf, 'cru': row(d, ent, elf), 'mapeado_menos15': row(d, ent, obb)})
    n_ok = sum(1 for i in range(len(ent)) if row(d, ent, i)['aceitavel'])
    out['registros_aceitaveis'] = n_ok
    out['registros_sem_candidato'] = [i for i in range(len(ent)) if not row(d, ent, i)['aceitavel']][:400]
    out['n_sem_candidato'] = len([i for i in range(len(ent)) if not row(d, ent, i)['aceitavel']])
    s = json.dumps(out, indent=1)
    if '--json' in sys.argv:
        open(sys.argv[sys.argv.index('--json') + 1], 'w').write(s)
    for p in out['pares']:
        c, m = p['cru'], p['mapeado_menos15']
        print(f"ELF {p['elf_idx']:3d} cru: {c['inflado']:8d} B hdr={c['hdr8']} aceitavel={c['aceitavel']} | "
              f"-15 -> {m['idx']:3d}: {m['inflado']:8d} B aceitavel={m['aceitavel']} tga={m['tga']}")
    print('registros aceitaveis', n_ok, 'de', len(ent), '; sem candidato', out['n_sem_candidato'])


if __name__ == '__main__':
    main()
