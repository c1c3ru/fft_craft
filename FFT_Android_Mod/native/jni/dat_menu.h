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
    /* #725/#738: GuEmu_libgu_to_gl's two RAW_GetBuf call sites. Confirmed on
     * device (FFT_RAW_BOUNDED, Xiaomi, 2026-12-18): raw index 159 fails
     * (fft_decode_record: SHORT_OUTPUT, declared size != 0x20000) and arms
     * Error_SetError. Record 144 (index-15, same offset already used above
     * for the Main-thread UI loader) decodes cleanly to exactly 131072 B
     * with the expected "raw" header (declared == 0x20000) on the host
     * decoder. Not yet confirmed as the semantically correct asset (only
     * that it is a valid record of the right type/size) or exercised live. */
    if ((caller == 0x2afeec || caller == 0x2aff7c) && index == 159)
        return index - 15;
    return index;
}

#endif
