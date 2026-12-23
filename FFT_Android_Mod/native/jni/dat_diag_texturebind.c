/* #882 probe: instrument the single glBindTexture call site inside
 * CEGL2_IF::DrawPacket (Ghidra 0xba190, raw vaddr 0xaa190) that flushes
 * queued 2D UI sprites to the GPU (Ghidra call site 0xba3e8, raw vaddr
 * 0xaa3e8; target glBindTexture raw vaddr 0x71758). Each queued sprite
 * carries its own GL texture id via CEGL_PACKET::GetTexture, so this is
 * where whatever texture a given icon/sprite actually uses gets bound --
 * the "mix-up" (if the #882 fragment is a stale/misassigned texture
 * handle rather than a UV-rect bug on a shared atlas) would show up here
 * as an unexpected distinct id. Logs each DISTINCT texture id the first
 * time it is seen (bounded list), so the log stays short regardless of
 * how many times per frame the same ids repeat. */
#include "dat_diag.h"
#include "splice_runtime.h"
#include <android/log.h>
#include <stdint.h>

#define LOG(...) __android_log_print(ANDROID_LOG_INFO, "FFT_DIAG_TEXBIND", __VA_ARGS__)

static uintptr_t orig_bindtexture_addr;

#define MAX_SEEN 64
static unsigned g_seen[MAX_SEEN];
static int g_seen_count = 0;
static unsigned g_total_calls = 0;

/* First texture id considered "post-boot" (the id seen once Main mode's own
 * atlas is first bound, i.e. the title screen is up) -- any later bind of
 * an id below this, once set, means an older (logo/movie-era) texture got
 * rebound during steady-state title-screen rendering. */
static unsigned g_main_mode_first_id = 0;
static unsigned g_old_id_rebind_logs = 0;

static void hook_bindtexture(unsigned target, unsigned texture) {
    g_total_calls++;
    int known = 0;
    for (int i = 0; i < g_seen_count; i++) {
        if (g_seen[i] == texture) {
            known = 1;
            break;
        }
    }
    if (!known && g_seen_count < MAX_SEEN) {
        g_seen[g_seen_count++] = texture;
        LOG("NEW texture id=%u (distinct count=%d, total binds so far=%u)",
            texture, g_seen_count, g_total_calls);
        if (g_seen_count == 4 && g_main_mode_first_id == 0) {
            g_main_mode_first_id = texture;
        }
    } else if (g_main_mode_first_id != 0 && texture < g_main_mode_first_id &&
               g_old_id_rebind_logs < 20) {
        g_old_id_rebind_logs++;
        LOG("OLD texture id=%u rebound AFTER main-mode id=%u first appeared (hit #%u)",
            texture, g_main_mode_first_id, g_old_id_rebind_logs);
    }
    ((void (*)(unsigned, unsigned))orig_bindtexture_addr)(target, texture);
}

void fft_diag_texturebind_install(uintptr_t base) {
    orig_bindtexture_addr = base + 0x71758;
    if (fft_splice_patch_bl(base + 0xaa3e8, orig_bindtexture_addr, (uintptr_t)hook_bindtexture))
        LOG("patch failed at DrawPacket glBindTexture site");
    else
        LOG("installed at DrawPacket glBindTexture site");
}
