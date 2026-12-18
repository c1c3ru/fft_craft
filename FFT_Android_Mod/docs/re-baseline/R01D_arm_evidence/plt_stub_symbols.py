import sys
from elftools.elf.elffile import ELFFile
from elftools.elf.relocation import RelocationSection
f = ELFFile(open(sys.argv[1], 'rb'))
slots = {}
dyn = f.get_section_by_name('.dynsym')
for s in f.iter_sections():
    if isinstance(s, RelocationSection):
        for r in s.iter_relocations():
            sym = dyn.get_symbol(r['r_info_sym']).name if r['r_info_sym'] else ''
            slots[r['r_offset']] = sym
for a in sys.argv[2:]:
    pass
# stub address -> got slot. Each stub: add ip,pc,#0,#12 ; add ip,ip,#hi ; ldr pc,[ip,#lo]!
import struct
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
data = open(sys.argv[1], 'rb').read()
md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
md.detail = True
for a in sys.argv[2:]:
    addr = int(a, 16)
    ins = list(md.disasm(data[addr:addr+12], addr))
    ip = addr + 8
    import re
    m = re.search(r'#(0x[0-9a-f]+|\d+)', ins[1].op_str)
    # capstone prints weird operand form; recompute from raw encodings
    w1 = struct.unpack('<I', data[addr+4:addr+8])[0]
    rot = (w1 >> 8) & 0xf
    imm = w1 & 0xff
    val = ((imm >> (2*rot)) | (imm << (32-2*rot))) & 0xffffffff if rot else imm
    w2 = struct.unpack('<I', data[addr+8:addr+12])[0]
    off = w2 & 0xfff
    slot = ip + val + off
    print(hex(addr), hex(slot), slots.get(slot))
