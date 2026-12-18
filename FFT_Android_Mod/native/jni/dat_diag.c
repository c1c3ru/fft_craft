/* Default: observe the original unchanged. FFT_RAW_BOUNDED explicitly enables
 * the experimental bounded RAW route. Failed patches are logged. */
#include "dat_diag.h"
#include "splice_runtime.h"
#include <android/log.h>

#define LOG(...) __android_log_print(ANDROID_LOG_INFO, "FFT_DIAG", __VA_ARGS__)

extern int original_decode(void *, int, void *, unsigned)
    __asm__("_ZN9CFILE_DAT6DecodeEiPhi");
extern int original_se_double(void) __asm__("_Z11chkSeDoublev");
extern int original_get_param(void *, int)
    __asm__("_ZN10CFFT_STATE8GetParamEi");

static uintptr_t game_base;

#define CALLER() ((unsigned)((uintptr_t)__builtin_return_address(0) - game_base))

/* #720: RAW_GetBuf destinations hold 131072 bytes. */
static int raw_decode(void *dat, int index, void *dst, unsigned mode) {
    unsigned caller = CALLER();
    const char *path = dat ? (const char *)dat + 0x18 : "";
    LOG("raw begin caller=%x index=%d mode=%u dst=%p path=%.200s", caller,
        index, mode, dst, path);
#ifdef FFT_RAW_BOUNDED
    int result = fft_dat_decode_raw(dat, index, dst, mode, caller);
#else
    int result = original_decode(dat, index, dst, mode);
#endif
    LOG("raw end caller=%x index=%d result=%d over=%d", caller, index, result,
        result > 131072);
    return result;
}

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
    LOG("RAW decoder=bounded capacity=131072 index_map=identity");
#else
    LOG("RAW decoder=legacy");
#endif
    patch(0x2afee8, (uintptr_t)original_decode, (uintptr_t)raw_decode);
    patch(0x2aff78, (uintptr_t)original_decode, (uintptr_t)raw_decode);
    patch(0x2b2838, (uintptr_t)original_se_double, (uintptr_t)se_double);
    patch(0x2b2bac, (uintptr_t)original_se_double, (uintptr_t)se_double);
    patch(0x2b2b98, (uintptr_t)original_get_param, (uintptr_t)se_gate);
}
