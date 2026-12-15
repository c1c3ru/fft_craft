import struct, zlib, sys, collections
p = sys.argv[1]
d = open(p, 'rb').read()
magic, ver, tab, cnt = struct.unpack('<4sIII', d[:16])
print('magic', magic, 'ver', ver, 'table@', hex(tab), 'count', hex(cnt))
ent = [struct.unpack('<IIII', d[tab+16*i:tab+16*i+16]) for i in range(cnt)]
stats = collections.Counter()
bad = []
for i, (off, size, typ, z) in enumerate(ent):
    e = d[off:off+size]
    if e[:3] != b'YOX':
        stats['nohdr'] += 1; continue
    flags = struct.unpack('<I', e[4:8])[0]
    usz = struct.unpack('<I', e[8:12])[0]
    if not (flags & 2):
        stats['uncompressed'] += 1; continue
    # needed bytes: feed progressively to find minimal input length for EOF
    do = zlib.decompressobj()
    try:
        out = do.decompress(e[0x10:])
    except Exception as ex:
        stats['zerr'] += 1; bad.append((i, 'zerr', size)); continue
    used = size - 0x10 - len(do.unused_data)
    app_win = size - 0x20  # janela efetiva observada em 0xb6204 (r7=size-0x10; avail_in=r7-0x10)
    ok_full = do.eof and len(out) == usz
    ok_app = used <= app_win
    stats[('eof' if do.eof else 'noeof', 'app_ok' if ok_app else 'app_short')] += 1
    if not ok_app and len(bad) < 400: bad.append((i, 'short', size, used, app_win))
print(dict(stats))
print('first problematic:', bad[:12])
print('n problematic', len(bad))
