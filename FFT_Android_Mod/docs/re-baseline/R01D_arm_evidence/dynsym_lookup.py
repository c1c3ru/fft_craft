import sys
from elftools.elf.elffile import ELFFile
f = ELFFile(open(sys.argv[1], 'rb'))
want = [int(x, 16) for x in sys.argv[2:]]
for secn in ('.dynsym', '.symtab'):
    s = f.get_section_by_name(secn)
    if not s:
        continue
    for sym in s.iter_symbols():
        v = sym['st_value'] & ~1
        if v in want:
            print(secn, hex(sym['st_value']), sym['st_size'], sym.name)
