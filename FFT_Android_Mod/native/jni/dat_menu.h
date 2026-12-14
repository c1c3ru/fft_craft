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
    return index;
}

#endif
