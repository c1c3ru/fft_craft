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

#endif
