/* ARM32 adapter for the pinned Android test build. Keep autosave and other
 * destination types on their own paths. No assumptions about cache extents. */
#include "decode_record.h"
#include "dat_menu.h"
#include "dat_music.h"
#ifdef FFT_DIAG
#include "dat_diag.h"
#endif
#ifdef FFT_HELP_PTBR
#include "dat_help.h"
#include "dat_messages.h"
#include "dat_lessons.h"
#include "dat_places.h"
#include "dat_banners.h"
#endif
#include "splice_runtime.h"
#include <android/log.h>
#include <fcntl.h>
#include <jni.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define LOG(...) __android_log_print(ANDROID_LOG_INFO, "FFT_DAT", __VA_ARGS__)
extern struct work_memory {
    uintptr_t allocation, aligned;
    uint32_t kib;
} m_WorkMem;
extern int original_decode(void *, int, void *, unsigned)
    __asm__("_ZN9CFILE_DAT6DecodeEiPhi");
extern int original_load_end(void *, int, int)
    __asm__("_ZN12CEGL2_SPRITE7LoadEndEii");
extern void original_error_set(int, char *)
    __asm__("_Z14Error_SetErroriPc");
extern void original_clear_backdrop(void *, float, float, float)
    __asm__("_ZN8CEGL2_IF13ClearBackdropEfff");
extern int original_get_device_type(void *)
    __asm__("_ZN9CAPP_INFO13GetDeviceTypeEv");
extern void original_set_v2icon(int, int)
    __asm__("_Z13iOS_setV2Icon11V2ICON_DATAi");
extern void original_sprite_set_alpha(void *, unsigned char)
    __asm__("_ZN12CEGL2_SPRITE8SetAlphaEh");
extern int32_t m_iMode;
#ifdef FFT_HELP_PTBR
extern char *original_help_block(int)
    __asm__("_Z16pspMsgLzwBaseGet14FFTPSP_MSG_LZW");
#endif

static int read_exact(int fd, void *out, size_t size, uint32_t pos) {
    unsigned char *p = out;
    while (size) {
        ssize_t n = pread(fd, p, size, pos);
        if (n <= 0) return 0;
        size -= n;
        p += n;
        pos += n;
    }
    return 1;
}

/* Use an independent file descriptor and a private input allocation. The
 * game's current window may cover only a subset of the DAT. */
static int read_record(int fd, uint32_t index, void *dst, size_t capacity) {
    struct stat st;
    uint32_t header[8], entry[4];
    /* Check the full file extent before narrowing it to 32 bits. Otherwise
     * a larger sparse file can have the expected low 32 size bits. */
    if (fstat(fd, &st) || st.st_size != 22024016 ||
        !read_exact(fd, header, sizeof header, 0)) return -1;
    uint32_t size = (uint32_t)st.st_size, table = header[2], count = header[3];
    if (count != 1269 || table < 32 || table > size || count > (size-table)/16 ||
        index >= count || !read_exact(fd, entry, 16, table + index*16)) return -1;
    uint32_t offset = entry[0], n = entry[1];
    if (offset < 32 || offset > size || n < 16 || n > size-offset ||
        (offset < table+count*16 && offset+n > table)) return -1;
    void *record = malloc(n);
    if (!record) return -1;
    int result = -1;
    size_t written = 0;
    if (read_exact(fd, record, n, offset) &&
        fft_decode_record(record, n, n, dst, capacity, 0, &written) == FFT_DECODE_OK)
        result = (int)written;
    free(record);
    return result;
}

static uintptr_t game_base;

static int is_g2d(void *dat) {
    if (!dat) return 0;
    const char *path = (const char *)dat + 0x18;
    size_t len = strnlen(path, 256);
    const char suffix[] = "/base/g2d.dat";
    return len < 256 && len >= sizeof suffix-1 &&
        !strcmp(path+len-(sizeof suffix-1), suffix);
}

static int decode_g2d(void *dat, int index, void *dst, size_t capacity,
                      uintptr_t caller) {
    const char *path = (const char *)dat + 0x18;
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) { LOG("open failed index=%d", index); return -1; }
    int record = menu_record(caller, index);
    int result = read_record(fd, record, dst, capacity);
    close(fd);
#ifdef FFT_HELP_PTBR
    if (record == FFT_PLACES_RECORD) fft_places_sheet(dst, result);
#endif
    LOG("caller=%x index=%d record=%d capacity=%u result=%d", (unsigned)caller, index, record, (unsigned)capacity, result);
    return result;
}

static int decode(void *dat, int index, void *dst, unsigned mode) {
    const struct work_memory work = m_WorkMem;
    if (mode > 9 || (uintptr_t)dst != work.aligned)
        return original_decode(dat, index, dst, mode);
    if (!dat || !dst || index < 0 || !work.allocation ||
        work.aligned - work.allocation > 63 || (work.aligned & 63) ||
        !work.kib || work.kib > INT32_MAX/1024) return -1;
    if (!is_g2d(dat)) return original_decode(dat, index, dst, mode);
    uintptr_t caller = (uintptr_t)__builtin_return_address(0) - game_base;
    return decode_g2d(dat, index, dst, work.kib*1024, caller);
}

#ifdef FFT_RAW_BOUNDED
int fft_dat_decode_raw(void *dat, int index, void *dst, unsigned mode,
                       uintptr_t caller) {
    /* Both BLs get dst directly from RAW_GetBuf (0xaf118). Its allocation
     * is 0x20000 bytes (0xaf5b0), offset zero; never use m_WorkMem's size. */
    if ((caller != 0x2afeec && caller != 0x2aff7c) || mode > 9 || !is_g2d(dat))
        return original_decode(dat, index, dst, mode);
    if (!dst || index < 0) return -1;
    return decode_g2d(dat, index, dst, 0x20000, caller);
}
#endif

/* #725: RAW_GetBuf destinations hold 131072 bytes. Log every RAW Decode in
 * the default build; the two sites were blind without FFT_DIAG. */
static int raw_decode(void *dat, int index, void *dst, unsigned mode) {
    uintptr_t caller = (uintptr_t)__builtin_return_address(0) - game_base;
    int result;
#ifdef FFT_RAW_BOUNDED
    result = fft_dat_decode_raw(dat, index, dst, mode, caller);
#else
    result = original_decode(dat, index, dst, mode);
#endif
    LOG("raw caller=%x index=%d mode=%d result=%d over=%d", (unsigned)caller,
        index, mode, result, result > 131072);
    return result;
}

/* Observe the existing sprite loader. Preserve its return and arguments. */
extern int original_sprite(void *, char *, unsigned char *, unsigned, unsigned, int)
    __asm__("_ZN12CEGL2_SPRITE9LoadBeginEPcPhjji");
static int sprite(void *self, char *name, unsigned char *data, unsigned a,
                  unsigned b, int c) {
    uintptr_t caller = (uintptr_t)__builtin_return_address(0) - game_base;
    int result = original_sprite(self, name, data, a, b, c);
    LOG("sprite LoadBegin caller=%x result=%d", (unsigned)caller, result);
    return result;
}

/* Observe CEGL2_SPRITE::LoadEnd. Preserve its return and arguments. */
static int sprite_end(void *self, int a, int b) {
    uintptr_t caller = (uintptr_t)__builtin_return_address(0) - game_base;
    int result = original_load_end(self, a, b);
    LOG("sprite LoadEnd caller=%x result=%d", (unsigned)caller, result);
    return result;
}

/* Observe Error_SetError. The message is a game string; log it as-is. */
static void error_set(int code, char *msg) {
    uintptr_t caller = (uintptr_t)__builtin_return_address(0) - game_base;
    original_error_set(code, msg);
    LOG("error code=%d msg=%s caller=%x", code, msg ? msg : "(null)",
        (unsigned)caller);
}

/* Observe CEGL2_IF::ClearBackdrop. The three floats are the clear colour
 * (soft-float ABI: they arrive in r1-r3, as in the game build). */
static void clear_backdrop(void *self, float r, float g, float b) {
    uintptr_t caller = (uintptr_t)__builtin_return_address(0) - game_base;
    original_clear_backdrop(self, r, g, b);
    LOG("clearbackdrop r=%f g=%f b=%f caller=%x", r, g, b, (unsigned)caller);
}

/* #738: AppEngine_FrameStep (0x2b1790) reads m_iMode (0x19db20c) at 0x2b1818
 * and dispatches through a 9-entry jump table (modes 0-8) at 0x2b1828; mode 7
 * has no case body and, like any value outside 0-8, falls straight into the
 * block at 0x2b199c that calls exit(-1) at 0x2b19a0. That call site cannot
 * be hooked safely: the instruction right after it (0x2b19a4) is the entry
 * of an unrelated basic block reached only from a different branch, so a
 * hook that simply returns would fall into code built for different state.
 * Guarding the input instead is safe: 0x2b17e4 (CAPP_INFO::GetDeviceType)
 * is the last call AppEngine_FrameStep makes unconditionally before that
 * dispatch, so a wrapper here can sanitize m_iMode just in time, the same
 * way the other hooks below add a side effect around an existing call. */
static int frame_mode_guard(void *self) {
    int result = original_get_device_type(self);
    if (m_iMode == 7 || (uint32_t)m_iMode > 8) {
        LOG("m_iMode guard: invalid value=%d, forcing to 0 (Boot)", m_iMode);
        m_iMode = 0;
    }
    return result;
}

/* #882: Main_Init's icon-reset sweep calls iOS_setV2Icon(id,0) for a
 * contiguous run of ids but skips 0x2b/0x2c (0x29,0x2a,[gap],0x2d,0x2e,...),
 * leaving the title screen's Square Enix logo with a stray fragment in the
 * corner. The call at 0x2bfb5c (id=0x2a) is the last one before the gap;
 * replaying it plus the two missing ids closes it without moving any other
 * call site, the same trampoline shape validated statically in
 * docs/re-baseline/882_BINARY_PATCH_PLAN.md, done here as a runtime splice
 * instead of an on-disk ELF patch so the pinned baseline hash is untouched. */
static void icon_882_fix(int id, int arg) {
    (void)id;
    LOG("icon 882 fix firing, arg=%d", arg);
    original_set_v2icon(0x2a, arg);
    original_set_v2icon(0x2b, arg);
    original_set_v2icon(0x2c, arg);
}

/* #882 (second mechanism, independent of icon_882_fix above): FUN_002d0b28
 * draws the settings/link button (CRECT 0x29/0x2a) using whatever sprite
 * object currently occupies array slot DAT_019ec814 -- read directly, with
 * no icon-id indirection, unlike every other icon Main_FrameRender draws.
 * Confirmed live via dat_diag_settingsicon2.c: that slot is slot 2, the
 * SAME slot Logo_FrameRender uses for the boot-time SQUARE ENIX splash
 * logo (slot=2 logo_slot=2 match=1 on every sample while the button was
 * visible). FUN_002d0b28 never re-points that sprite's image/UV at the
 * button's own icon before drawing it -- it only adjusts scale, color and
 * alpha -- so the button shows a leftover fragment of the splash logo
 * scaled down to its own small rect. Forcing alpha to 0 at just this one
 * call site (CEGL2_SPRITE::SetAlpha, immediately before the button's own
 * AddSprite, Ghidra 0x2d0d0c) makes the button fully transparent without
 * touching the CRECT hit-test or the Android_Web_Open("http://sqex-bridge
 * .jp/") tap handler, both wired to CRECT 0x29/0x2a independently of this
 * draw call -- the button keeps working, it is just invisible instead of
 * showing the wrong image. */
static void settings_icon_hide(void *sprite, unsigned char alpha) {
    (void)alpha;
    original_sprite_set_alpha(sprite, 0);
}

/* Patch every site in the list with the same hook. Any failure aborts
 * installation, like the sites[] loop below. */
static int patch_sites(uintptr_t base, const uintptr_t *sites, unsigned n,
                       uintptr_t original, uintptr_t hook) {
    for (unsigned i = 0; i < n; i++)
        if (fft_splice_patch_bl(base + sites[i], original, hook)) return -1;
    return 0;
}

JNIEXPORT jint JNICALL JNI_OnLoad(JavaVM *vm, void *reserved) {
    (void)vm; (void)reserved;
    /* Direct calls passing the result of CWORK_MEM::Get. */
    static const uintptr_t sites[] = {0x2af4ec,0x2af6c4,0x2afa70,0x2b00c0,
        0x2b3e28,0x2b5654,0x2b5f7c,0x2b6a24,0x2bc23c,0x2c5958,0x2c5a38,
        0x2c75c0};
    /* #725 battle logs: every BL to each target in the pinned ELF, read
     * back from src/lib/armeabi/libgl2jni.so (see test_logs_batalha.py).
     * Error_FrameRender calls ClearBackdrop with a tail-call `b` at
     * 0x2b3748, not a `bl`, so it cannot be patched by this mechanism
     * and stays unlogged; its blue clear (0,0,255.0f) is not covered. */
    static const uintptr_t raw_sites[] = {0x2afee8, 0x2aff78};
    static const uintptr_t load_end_sites[] = {0xaf8e8,0xaf984,0x2acd7c,
        0x2af558,0x2af788,0x2afbac,0x2afd20,0x2afd98,0x2b019c,0x2b075c,
        0x2b37e8,0x2b38c8,0x2b3a54,0x2b3bd8,0x2b5a20,0x2b6a80,0x2bbc3c,
        0x2bbc60,0x2bc294,0x2c5a70,0x2c5aa4,0x2c7628};
    static const uintptr_t error_sites[] = {0x2afa8c, 0x2aff90, 0x2b00e0};
    static const uintptr_t clear_sites[] = {0x2b35f0,0x2b367c,0x2b4750,
        0x2b4800,0x2b5c94,0x2b5d90,0x2bc108,0x2bc1a0,0x2bc300,0x2bc3b4,
        0x2bd9b0,0x2c14d0,0x2c164c,0x2c454c,0x2c6680,0x2c6b30};
    uintptr_t base = fft_splice_resolve_image_base((void *)original_decode);
    if (!base || (uintptr_t)original_decode != base+0xb6e70 ||
        (uintptr_t)original_load_end != base+0xadcd4 ||
        (uintptr_t)original_error_set != base+0x2b376c ||
        (uintptr_t)original_clear_backdrop != base+0xa7e7c ||
        (uintptr_t)original_get_device_type != base+0x2b0424 ||
        (uintptr_t)original_set_v2icon != base+0x2b9cac ||
        (uintptr_t)original_sprite_set_alpha != base+0xad924 ||
        (uintptr_t)&m_WorkMem != base+0x19db1d0 ||
        (uintptr_t)&m_iMode != base+0x19db20c) {
        LOG("unexpected reference library"); return JNI_ERR;
    }
    game_base = base;
    for (unsigned i=0; i<sizeof sites/sizeof *sites; i++) {
        if (fft_splice_patch_bl(base+sites[i], (uintptr_t)original_decode,
                                (uintptr_t)decode)) {
            LOG("integration failed at %x, distance %d", (unsigned)sites[i],
                (int)((uintptr_t)decode-(base+sites[i])));
            return JNI_ERR;
        }
    }
    if (fft_splice_patch_bl(base+0x2b5f4c, (uintptr_t)original_sprite,
                            (uintptr_t)sprite)) return JNI_ERR;
    if (patch_sites(base, raw_sites, sizeof raw_sites/sizeof *raw_sites,
                    (uintptr_t)original_decode, (uintptr_t)raw_decode)) {
        LOG("integration failed at raw decode site"); return JNI_ERR;
    }
    if (patch_sites(base, load_end_sites,
                    sizeof load_end_sites/sizeof *load_end_sites,
                    (uintptr_t)original_load_end, (uintptr_t)sprite_end)) {
        LOG("integration failed at sprite LoadEnd site"); return JNI_ERR;
    }
    if (patch_sites(base, error_sites, sizeof error_sites/sizeof *error_sites,
                    (uintptr_t)original_error_set, (uintptr_t)error_set)) {
        LOG("integration failed at Error_SetError site"); return JNI_ERR;
    }
    if (patch_sites(base, clear_sites, sizeof clear_sites/sizeof *clear_sites,
                    (uintptr_t)original_clear_backdrop,
                    (uintptr_t)clear_backdrop)) {
        LOG("integration failed at ClearBackdrop site"); return JNI_ERR;
    }
    if (fft_splice_patch_bl(base+0x2b17e4, (uintptr_t)original_get_device_type,
                            (uintptr_t)frame_mode_guard)) {
        LOG("integration failed at m_iMode guard site"); return JNI_ERR;
    }
    if (fft_splice_patch_bl(base+0x2bfb5c, (uintptr_t)original_set_v2icon,
                            (uintptr_t)icon_882_fix)) {
        LOG("integration failed at icon 882 fix site"); return JNI_ERR;
    }
    if (fft_splice_patch_bl(base+0x2c0d0c, (uintptr_t)original_sprite_set_alpha,
                            (uintptr_t)settings_icon_hide)) {
        LOG("integration failed at settings icon hide site"); return JNI_ERR;
    }
    LOG("music lock result=%d", fft_music_install(base));
#ifdef FFT_DIAG
    fft_diag_install(base);
#endif
#ifdef FFT_HELP_PTBR
    LOG("help pt-br result=%d",
        fft_help_install(base, (uintptr_t)original_help_block));
    LOG("font pt-br result=%d", fft_font_install(base));
    LOG("messages pt-br result=%d", fft_messages_install(base));
    LOG("lessons pt-br result=%d", fft_lessons_install(base));
    LOG("places pt-br result=%d", fft_places_install(base));
    LOG("banners pt-br result=%d", fft_banners_install(base));
#endif
    LOG("bounded g2d decoder ready");
    return JNI_VERSION_1_6;
}
