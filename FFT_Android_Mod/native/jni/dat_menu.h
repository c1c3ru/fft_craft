#ifndef FFT_DAT_MENU_H
#define FFT_DAT_MENU_H
#include <stdint.h>

/* Version 1002 -> 202000. Settings_Init and the main UI have different
 * resource layouts. Match the consumer as well as the DAT index. */
static int menu_record(uintptr_t caller, int index) {
    if (caller == 0x2b5f80 && (index == 142 || index == 145 || index == 146))
        return index - 15;
    if (caller == 0x2b6a28 && (index == 143 || index == 147))
        return index - 15;
    if (caller == 0x2bc240 && (index == 144 || index == 148))
        return index - 15;
    if (caller == 0x2c595c && (index == 9 || index == 29 || index == 30))
        return index + 3;
    if (caller == 0x2c5a3c && ((index >= 10 && index <= 28) ||
                               (index >= 31 && index <= 49)))
        return index + 3;
    /* GuEmu_libgu_to_gl, selector at +0x44c. Tables at 0x33a3fc (1002)
     * and 0x117ddc (202000). The loop at 0x2af700 consumes packed 4bpp
     * indices, 512*512/2 bytes, even though its scratch buffer is larger. */
    if (caller == 0x2af6c8 &&
        (index == 153 || index == 160 || index == 161 || index == 157))
        return index - 15;
    /* Battle portrait / palette rows. Both Decode paths join at 0x2af4fc.
     * Tutorial slot 155 needs the 4608-byte indexed page, not a TGA.
     * Keep packet IDs intact: GuEmu tests the old IDs after decoding. */
    if ((caller == 0x2af4f0 || caller == 0x2afa74) &&
        (index == 155 || (index >= 318 && index <= 819)))
        return index - 15;
    /* RAW character sheets: paired pages (1002 table 0x331170) and
     * individual pages (0x331cc4). Do not interpolate across the gap. */
    if ((caller == 0x2afeec || caller == 0x2aff7c) &&
        ((index >= 152 && index <= 161) ||
         (index >= 828 && index <= 1129) ||
         (index >= 1145 && index <= 1283)))
        return index - 15;
    return index;
}

#endif
