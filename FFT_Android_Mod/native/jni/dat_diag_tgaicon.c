/* #882 probe: Main_FrameRender has a loop over 12 "iOSTgaIcon" slots
 * (Ghidra 0x2d3248-0x2d3394) -- a dynamically configured promotional/notice
 * icon system (position, size and alpha all read per-slot via
 * iOSTgaIconGetX/Y/SizeW/SizeH/GetAlpha, gated per-slot by
 * iOSTgaIconGetFlagOk) distinct from the static g2d.dat sprite atlas and
 * from the settings/link CRECT button already confirmed. Each active slot
 * draws through its own pre-allocated CEGL2_SPRITE. If a slot's texture
 * binding is stale or mis-assigned, this is a second plausible path to the
 * #882 fragment (separate from the retina4inch block, already ruled out).
 * Hooks the six getter call sites inside this specific loop: raw vaddr
 * 0x1707a8 (GetFlagOk), 0x1707cc (GetX), 0x1707e8 (GetY), 0x170820
 * (GetAlpha), 0x17083c (GetSizeW), 0x170858 (GetSizeH), called from
 * Main_FrameRender at raw call sites 0x2c325c/0x2c326c/0x2c3278/0x2c32b0/
 * 0x2c32c4/0x2c32d0 respectively. Logs geometry (in RETINA_SCALE'd screen
 * points, matching Main_Init's CRECT math) only for slots whose flag is
 * ok, so an inactive slot produces no log line. */
#include "dat_diag.h"
#include "splice_runtime.h"
#include <android/log.h>
#include <stdint.h>

#define LOG(...) __android_log_print(ANDROID_LOG_INFO, "FFT_DIAG_TGAICON", __VA_ARGS__)

static uintptr_t orig_getflagok_addr;
static uintptr_t orig_getx_addr;
static uintptr_t orig_gety_addr;
static uintptr_t orig_getalpha_addr;
static uintptr_t orig_getsizew_addr;
static uintptr_t orig_getsizeh_addr;

static int g_last_idx = -1;
static int g_x, g_y, g_w, g_h, g_alpha;

static int hook_getflagok(int idx) {
    int v = ((int (*)(int))orig_getflagok_addr)(idx);
    if (v != 0) {
        g_last_idx = idx;
    }
    return v;
}

static int hook_getx(int idx) {
    int v = ((int (*)(int))orig_getx_addr)(idx);
    if (idx == g_last_idx) g_x = v;
    return v;
}

static int hook_gety(int idx) {
    int v = ((int (*)(int))orig_gety_addr)(idx);
    if (idx == g_last_idx) g_y = v;
    return v;
}

static int hook_getalpha(int idx) {
    int v = ((int (*)(int))orig_getalpha_addr)(idx);
    if (idx == g_last_idx) g_alpha = v;
    return v;
}

static int hook_getsizew(int idx) {
    int v = ((int (*)(int))orig_getsizew_addr)(idx);
    if (idx == g_last_idx) g_w = v;
    return v;
}

static int hook_getsizeh(int idx) {
    int v = ((int (*)(int))orig_getsizeh_addr)(idx);
    if (idx == g_last_idx) {
        g_h = v;
        LOG("slot idx=%d ACTIVE x=%d y=%d w=%d h=%d alpha=%d (points, pre-RETINA_SCALE)",
            idx, g_x, g_y, g_w, g_h, g_alpha);
    }
    return v;
}

void fft_diag_tgaicon_install(uintptr_t base) {
    orig_getflagok_addr = base + 0x1617a8;
    orig_getx_addr = base + 0x1617cc;
    orig_gety_addr = base + 0x1617e8;
    orig_getalpha_addr = base + 0x161820;
    orig_getsizew_addr = base + 0x16183c;
    orig_getsizeh_addr = base + 0x161858;
    unsigned ok = 0;
    if (fft_splice_patch_bl(base + 0x2c325c, orig_getflagok_addr, (uintptr_t)hook_getflagok))
        LOG("patch failed at GetFlagOk site");
    else
        ok++;
    if (fft_splice_patch_bl(base + 0x2c326c, orig_getx_addr, (uintptr_t)hook_getx))
        LOG("patch failed at GetX site");
    else
        ok++;
    if (fft_splice_patch_bl(base + 0x2c3278, orig_gety_addr, (uintptr_t)hook_gety))
        LOG("patch failed at GetY site");
    else
        ok++;
    if (fft_splice_patch_bl(base + 0x2c32b0, orig_getalpha_addr, (uintptr_t)hook_getalpha))
        LOG("patch failed at GetAlpha site");
    else
        ok++;
    if (fft_splice_patch_bl(base + 0x2c32c4, orig_getsizew_addr, (uintptr_t)hook_getsizew))
        LOG("patch failed at GetSizeW site");
    else
        ok++;
    if (fft_splice_patch_bl(base + 0x2c32d0, orig_getsizeh_addr, (uintptr_t)hook_getsizeh))
        LOG("patch failed at GetSizeH site");
    else
        ok++;
    LOG("installed at %u/6 sites", ok);
}
