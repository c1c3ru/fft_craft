import sys, struct
img = sys.argv[1]
f = open(img, 'rb')
bs = f.read(512)
bps = struct.unpack('<H', bs[11:13])[0]
spc = bs[13]
rsv = struct.unpack('<H', bs[14:16])[0]
nfat = bs[16]
spf = struct.unpack('<I', bs[36:40])[0]
root = struct.unpack('<I', bs[44:48])[0]
fat_off = rsv * bps
data_off = (rsv + nfat * spf) * bps
cs = bps * spc
f.seek(fat_off)
fat = f.read(spf * bps)
def nxt(c): return struct.unpack('<I', fat[c*4:c*4+4])[0] & 0x0FFFFFFF
def chain(c):
    out = []
    while 2 <= c < 0x0FFFFFF8:
        out.append(c); c = nxt(c)
    return out
def rd(c, size=None):
    d = b''
    for cl in chain(c):
        f.seek(data_off + (cl - 2) * cs); d += f.read(cs)
    return d if size is None else d[:size]
def lst(c):
    d = rd(c); res = []; lfn = ''
    for i in range(0, len(d), 32):
        e = d[i:i+32]
        if e[0] == 0: break
        if e[0] == 0xE5: lfn = ''; continue
        if e[11] == 0x0F:
            part = e[1:11] + e[14:26] + e[28:32]
            s = part.decode('utf-16le').split('\x00')[0].replace('￿', '')
            lfn = s + lfn; continue
        name = lfn or (e[0:8].decode('latin1').strip() + ('.' + e[8:11].decode('latin1').strip() if e[8:11].strip() else ''))
        lfn = ''
        cl = (struct.unpack('<H', e[20:22])[0] << 16) | struct.unpack('<H', e[26:28])[0]
        sz = struct.unpack('<I', e[28:32])[0]
        res.append((name, e[11], cl, sz))
    return res
def find(path):
    c = root
    for p in path.strip('/').split('/'):
        for n, a, cl, sz in lst(c):
            if n.lower() == p.lower():
                c, last = cl, (n, a, cl, sz); break
        else:
            return None
    return last
if sys.argv[2] == 'ls':
    c = root
    for n, a, cl, sz in lst(root): print(n, a, cl, sz)
    t = find('base')
    if t:
        for n, a, cl, sz in lst(t[2]): print('base/' + n, a, cl, sz)
elif sys.argv[2] == 'get':
    t = find(sys.argv[3]); open(sys.argv[4], 'wb').write(rd(t[2], t[3])); print(t)
