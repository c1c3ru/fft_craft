import sys
from capstone import *
d = open(sys.argv[1], 'rb').read()
md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
for k in range(2, len(sys.argv), 2):
    a, b = int(sys.argv[k], 16), int(sys.argv[k + 1], 16)
    print('---', hex(a))
    for i in md.disasm(d[a:b], a):
        print(f"{i.address:x}: {i.mnemonic} {i.op_str}")
