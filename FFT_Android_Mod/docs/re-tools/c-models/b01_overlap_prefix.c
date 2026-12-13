#include <stdint.h>

// Two A32 instructions per entry. State is R0..R15, CPSR and eight stack
// words, with initial SP at word 4. Only the indicated prefix is modeled.
int prefix(uint32_t *r) {
    const uint32_t sign = UINT32_C(1) << 31;
    uint32_t pc = r[15];
    switch (pc) {
    case 0x2ca8a0:
        r[3] ^= sign;
        r[13] -= 12;
        r[18] = r[4]; r[19] = r[5]; r[20] = r[14];
        break;
    case 0x2cb0c8: case 0x2cb838:
        r[12] = 1; r[15] += 12; return 0;
    case 0x2cb0d0: case 0x2cb840:
        r[12] = 1; r[13] -= 4; r[20] = 1;
        break;
    case 0x2cb158:
        r[12] = r[0]; r[0] = r[2]; break;
    case 0x2cb8a4:
        r[12] = r[0]; r[0] = r[1]; break;
    case 0x2cb2e8:
        r[0] ^= sign; r[15] += 12; return 0;
    case 0x2cb2f0:
        r[1] ^= sign; r[2] = r[0] << 1;
        r[16] = (r[16] & 0x1fffffffU) | (r[2] & sign)
              | (r[2] == 0 ? 0x40000000U : 0) | ((r[0] & sign) >> 2);
        break;
    case 0x2cb484:
        r[3] = 0; r[15] += 16; return 0;
    default: return -1;
    }
    r[15] += 8;
    return 0;
}
