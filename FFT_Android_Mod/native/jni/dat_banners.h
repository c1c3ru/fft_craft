/* Avisos grandes da batalha ("COMMENCE!", "THE BATTLE IS WON!"...) em PT-BR.
 * Ver dat_banners.c. */
#ifndef FFT_DAT_BANNERS_H
#define FFT_DAT_BANNERS_H

#include <stdint.h>

/* Confere as palavras em inglês antes de escrever; -1 se alguma for inesperada. */
int fft_banners_install(uintptr_t base);

#endif
