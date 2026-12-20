/* Test hooks: observation by default; FFT_RAW_BOUNDED opts into RAW decoding. */
#ifndef FFT_DAT_DIAG_H
#define FFT_DAT_DIAG_H
#include <stdint.h>

void fft_diag_install(uintptr_t base);

#ifdef FFT_RAW_BOUNDED
/* Experimental RAW route; caller must be one of the two verified BL returns. */
int fft_dat_decode_raw(void *dat, int index, void *dst, unsigned mode,
                       uintptr_t caller);
#endif

#ifdef FFT_DIAG_ALLOC
/* #570 item 3: exercise the real _ZdlPv/_Znaj wrappers with edge-case
 * inputs (null delete, zero-size new[], an impossible new[] size) and log
 * every step. See dat_diag_alloc.c for what each case proves and why the
 * last one is deliberately left uncaught. */
void fft_diag_alloc_test(uintptr_t base);
#endif

#endif
