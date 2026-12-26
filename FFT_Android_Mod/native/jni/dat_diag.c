/* Default: observe the original unchanged. FFT_RAW_BOUNDED explicitly enables
 * the experimental bounded RAW route. Failed patches are logged.
 *
 * The RAW Decode hook used to live here (raw_decode, sites 0x2afee8 /
 * 0x2aff78, tag FFT_DIAG). It moved to the default path in dat_android.c
 * (#725 battle logs), so the RAW sites are logged in the standard build;
 * this file keeps only the sound hooks. */
#include "dat_diag.h"
#include "splice_runtime.h"
#include <android/log.h>

#define LOG(...) __android_log_print(ANDROID_LOG_INFO, "FFT_DIAG", __VA_ARGS__)

extern int original_se_double(void) __asm__("_Z11chkSeDoublev");
extern int original_get_param(void *, int)
    __asm__("_ZN10CFFT_STATE8GetParamEi");

static uintptr_t game_base;

#define CALLER() ((unsigned)((uintptr_t)__builtin_return_address(0) - game_base))

/* #702: non-zero makes SysSE_Play return before loading the sound. */
static int se_double(void) {
    unsigned caller = CALLER();
    int result = original_se_double();
    LOG("chkSeDouble caller=%x result=%d", caller, result);
    return result;
}

/* #702: GetParam(40) gates the path that reaches the BL at 0x2b2bac. */
static int se_gate(void *state, int id) {
    int result = original_get_param(state, id);
    LOG("SysSE_Play GetParam(%d)=%d", id, result);
    return result;
}

static void patch(uintptr_t site, uintptr_t original, uintptr_t hook) {
    if (fft_splice_patch_bl(game_base + site, original, hook))
        LOG("patch failed site=%x", (unsigned)site);
    else
        LOG("patched site=%x", (unsigned)site);
}

void fft_diag_install(uintptr_t base) {
    game_base = base;
#ifdef FFT_RAW_BOUNDED
    LOG("RAW decoder=bounded capacity=131072 index_map=menu_record");
#else
    LOG("RAW decoder=legacy");
#endif
    patch(0x2b2838, (uintptr_t)original_se_double, (uintptr_t)se_double);
    patch(0x2b2bac, (uintptr_t)original_se_double, (uintptr_t)se_double);
    patch(0x2b2b98, (uintptr_t)original_get_param, (uintptr_t)se_gate);
#ifdef FFT_DIAG_ALLOC
    fft_diag_alloc_test(base);
#endif
#ifdef FFT_DIAG_ICONDRAW
    fft_diag_icondraw_install(base);
#endif
#ifdef FFT_DIAG_FBOWRAP
    fft_diag_fbowrap_install(base);
#endif
#ifdef FFT_DIAG_SQEXBANNER
    fft_diag_sqexbanner_install(base);
#endif
#ifdef FFT_DIAG_SETTINGSICON
    fft_diag_settingsicon_install(base);
#endif
#ifdef FFT_DIAG_CRECTRECT
    fft_diag_crectrect_install(base);
#endif
#ifdef FFT_DIAG_RETINA4INCH
    fft_diag_retina4inch_install(base);
#endif
#ifdef FFT_DIAG_TGAICON
    fft_diag_tgaicon_install(base);
#endif
#ifdef FFT_DIAG_TEXBIND
    fft_diag_texturebind_install(base);
#endif
#ifdef FFT_DIAG_SETTINGSICON2
    fft_diag_settingsicon2_install(base);
#endif
}
