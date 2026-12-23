/* #882 probe: FUN_002d0b28 (Ghidra 0x2d0b28, raw 0x2c0b28) is the function
 * that actually draws the settings/link button at CRECT 0x29 (or 0x2a when
 * SettingsBundle_IsLeftHand()), confirmed by its own gate:
 *   CRECT::GetEnable(0x29) || CRECT::GetEnable(0x2a) -> ... -> AddSprite(...)
 * Unlike every other icon drawn in Main_FrameRender (which looks its sprite
 * slot up per-icon-id via the DAT_019ebc80 table, see FUN_002c6110), this
 * one reads its sprite-array slot straight out of a bare global,
 * DAT_019ec814 (Ghidra 0x19ec814, raw 0x19dc814) -- no icon-id indirection
 * at all. If anything else in the binary ever writes that global to a slot
 * meant for a different sprite (e.g. one still configured, from Logo mode,
 * to sample the SQUARE ENIX splash texture), this draw call would render
 * that unrelated sprite's content at the settings-button's own screen
 * position -- exactly the #882 symptom. This hooks the single AddSprite
 * call site inside FUN_002d0b28 (Ghidra 0x2d0d9c, raw 0x2c0d9c) and logs
 * the slot index actually in DAT_019ec814, the resulting CEGL2_SPRITE
 * pointer, and the x,y position, every time this button is drawn. */
#include "dat_diag.h"
#include "splice_runtime.h"
#include <android/log.h>
#include <stdint.h>

#define LOG(...) __android_log_print(ANDROID_LOG_INFO, "FFT_DIAG_SETTINGSICON2", __VA_ARGS__)

static uintptr_t orig_addsprite_addr;
static volatile int32_t *g_slot_index_ptr;
/* Logo_FrameRender's own sprite-slot index is the sum of these three
 * globals (DAT_019ebbb8 + DAT_019ebbb0 + DAT_019ebbf0); if the settings
 * button's slot above ever equals this sum, that is the shared-slot
 * mix-up caught in the act. */
static volatile int32_t *g_logo_a, *g_logo_b, *g_logo_c;

static unsigned g_frame = 0;

static void *hook_addsprite(void *this_ptr, int group, void *sprite, float x, float y,
                             void *layout, int flags) {
    g_frame++;
    if ((g_frame % 60) == 1) {
        int slot = g_slot_index_ptr ? *g_slot_index_ptr : -1;
        int logo_slot = (g_logo_a && g_logo_b && g_logo_c)
                             ? (*g_logo_a + *g_logo_b + *g_logo_c)
                             : -1;
        LOG("settings-button draw: slot=%d (logo_slot=%d match=%d) sprite=%p x=%.1f y=%.1f",
            slot, logo_slot, slot == logo_slot, sprite, (double)x, (double)y);
    }
    return ((void *(*)(void *, int, void *, float, float, void *, int))orig_addsprite_addr)(
        this_ptr, group, sprite, x, y, layout, flags);
}

void fft_diag_settingsicon2_install(uintptr_t base) {
    orig_addsprite_addr = base + 0xa8684;
    g_slot_index_ptr = (volatile int32_t *)(base + 0x19dc814);
    g_logo_a = (volatile int32_t *)(base + 0x19dbbb8);
    g_logo_b = (volatile int32_t *)(base + 0x19dbbb0);
    g_logo_c = (volatile int32_t *)(base + 0x19dbbf0);
    if (fft_splice_patch_bl(base + 0x2c0d9c, orig_addsprite_addr, (uintptr_t)hook_addsprite))
        LOG("patch failed at settings-button AddSprite site");
    else
        LOG("installed at settings-button AddSprite site");
}
