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
    /* SettingsWnd_Init (options inside a game): 70-87 or 88-105 by
     * device scale; the pinned g2d.dat has them at 73-90 and 91-108. On the Xiaomi
     * (29/12/2026) identity drew the iCloud notice over a scrambled window. */
    if (caller == 0x2c75c4 && index >= 70 && index <= 105)
        return index + 3;
    /* GuEmu_libgu_to_gl, selector at +0x44c. Tables at 0x33a3fc (1002)
     * and 0x117ddc (202000). The loop at 0x2af700 consumes packed 4bpp
     * indices, 512*512/2 bytes, even though its scratch buffer is larger. */
    if (caller == 0x2af6c8 &&
        (index == 153 || index == 160 || index == 161 || index == 157))
        return index - 15;
    /* Battle portrait / palette rows. Both Decode paths join at 0x2af4fc.
     * Tutorial slot 155 needs the 4608-byte indexed page, not a TGA.
     * Keep packet IDs intact: GuEmu tests the old IDs after decoding.
     * 191-317 are the 127 location names (records 176-302, 512x80 TGA).
     * Untranslated, 212 loaded "Ruins outside Zaland", not "Gariland".
     * #916: 154 is the monster egg (record 139; 155/140 is the cracked one)
     * and the 4608-byte unit pages end at 827 (record 812), not 819: 820-827
     * are Dark Knight, Onion Knight, Balthier and Luso. On the Xiaomi
     * (28/12/2026) identity gave 822 a RAW sheet and 154 a 4 MiB TGA. */
    if ((caller == 0x2af4f0 || caller == 0x2afa74) &&
        (index == 154 || index == 155 || (index >= 191 && index <= 827)))
        return index - 15;
    /* RAW character sheets: paired pages (1002 table 0x331170) and
     * individual pages (0x331cc4, where 1144 sits out of order at 123).
     * 1130-1143 was left out of the window ("do not interpolate across the
     * gap") and fell through to identity, i.e. records 1130-1143, which are
     * NPC/story sheets. Live capture (28/12/2026, battle vs Bomb, APK
     * 0a89cf32): the RAW site asked for index 1132 and got record 1132 (a
     * humanoid/speech-bubble sheet); the -15 record, 1117, is the spiked
     * monster sheet (visual identification of the decoded 4bpp page, no
     * palette). Only 1132 was observed live; the rest of 1130-1143 is
     * extended by the same uniform -15 shift, and records 1115-1128 are all
     * 131072 B inflated (RAW family), so the bounded buffer still fits.
     * #738: 154 and 155 are excluded from the 152-161 window. Both decode
     * (via menu_record()-15, same as everything else in that window) to
     * the "indexed page" family (declared==4608 B; records 139/140), not
     * the "raw 128 KiB" family (declared==0x20000) every other index in
     * 152-161/828-1283 decodes to -- confirmed by sweeping every
     * index in these ranges through the real fft_dat_decode_raw against
     * the pinned OBB's g2d.dat (audit_dat_raw_adapter.py --full-range).
     * 155 is already known to be the OTHER caller's (0x2af4f0/0x2afa74)
     * tutorial indexed-page slot, just above; 154 is presumably its
     * neighbor in the same family (record 139, next to 140), not checked
     * live. If these two RAW sites ever actually request 154/155 (not
     * confirmed either way -- no table enumerating their live index set
     * was found), decode_record would silently write only 4608 of the
     * 131072 B this call site's caller expects, leaving the rest of the
     * destination buffer unwritten -- worse than the clean -1/Error_SetError
     * failure identity gave before #725/#738's menu_record() widening. */
    if ((caller == 0x2afeec || caller == 0x2aff7c) &&
        ((index >= 152 && index <= 161 && index != 154 && index != 155) ||
         (index >= 828 && index <= 1283)))
        return index - 15;
    return index;
}

#endif
