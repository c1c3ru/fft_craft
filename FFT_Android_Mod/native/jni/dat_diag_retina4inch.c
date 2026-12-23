/* #882 probe: Main_FrameRender (Ghidra 0x2d18ac-0x2d18dc) has an inline block,
 * separate from any CRECT/settings-button code, that draws two sprites
 * (m_pSprite[DAT_019ec898] and m_pSprite[DAT_019ec8a4]) gated on
 * iOS_getV2Icon(0x21) != 0 AND CAPP_INFO::IsDeviceiPhoneRetina4inch() != 0.
 * The second sprite is positioned at x = m_iScreenW - 0x58 (88), i.e. the
 * top-right corner where the #882 fragment appears. CAPP_INFO::Init
 * (Ghidra 0x2c052c) unconditionally zeroes the backing field (this+0x4c)
 * with no named setter found elsewhere, so this block should never fire on
 * Android -- this probe checks live whether it does. Hooks the three call
 * sites back-to-back: iOS_getV2Icon(0x21) at raw vaddr 0x2c18b0,
 * IsDeviceiPhoneRetina4inch() at raw vaddr 0x2c18c8, iOS_getV2Icon(0x22) at
 * raw vaddr 0x2c18dc (icon 0x22 doubles as an RGB tint value here, not a
 * boolean). Logs are rate-limited to avoid flooding logcat at 60fps. */
#include "dat_diag.h"
#include "splice_runtime.h"
#include <android/log.h>
#include <stdint.h>

#define LOG(...) __android_log_print(ANDROID_LOG_INFO, "FFT_DIAG_RETINA4INCH", __VA_ARGS__)

extern int original_get_v2icon(int) __asm__("_Z13iOS_getV2Icon11V2ICON_DATA");

static uintptr_t orig_getv2icon_addr;
static uintptr_t orig_isretina4inch_addr;

static int g_icon21 = -1;
static int g_retina4inch = -1;
static int g_icon22 = -1;
static unsigned g_frame = 0;

static int hook_icon21(int id) {
    int v = ((int (*)(int))orig_getv2icon_addr)(id);
    g_icon21 = v;
    g_frame++;
    if ((g_frame % 60) == 1) {
        LOG("icon(0x21)=%d (retina4inch check %s)", g_icon21,
            g_icon21 != 0 ? "reached" : "SKIPPED -- block never checked");
    }
    return v;
}

static int hook_isretina4inch(void *thiz) {
    int v = ((int (*)(void *))orig_isretina4inch_addr)(thiz);
    g_retina4inch = v;
    g_frame++;
    if ((g_frame % 60) == 1) {
        LOG("icon(0x21)=%d retina4inch=%d (block %s)", g_icon21, g_retina4inch,
            (g_icon21 != 0 && g_retina4inch != 0) ? "WILL DRAW" : "skipped");
    }
    return v;
}

static int hook_icon22(int id) {
    int v = ((int (*)(int))orig_getv2icon_addr)(id);
    g_icon22 = v;
    LOG("icon(0x22) tint = %d [block DRAWS this frame]", g_icon22);
    return v;
}

void fft_diag_retina4inch_install(uintptr_t base) {
    orig_getv2icon_addr = base + 0x2b7ccc;
    orig_isretina4inch_addr = base + 0x2b043c;
    unsigned ok = 0;
    if (fft_splice_patch_bl(base + 0x2c18b0, orig_getv2icon_addr, (uintptr_t)hook_icon21))
        LOG("patch failed at icon(0x21) site");
    else
        ok++;
    if (fft_splice_patch_bl(base + 0x2c18c8, orig_isretina4inch_addr, (uintptr_t)hook_isretina4inch))
        LOG("patch failed at IsDeviceiPhoneRetina4inch site");
    else
        ok++;
    if (fft_splice_patch_bl(base + 0x2c18dc, orig_getv2icon_addr, (uintptr_t)hook_icon22))
        LOG("patch failed at icon(0x22) site");
    else
        ok++;
    LOG("installed at %u/3 sites", ok);
}
