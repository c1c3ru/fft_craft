/* T33 (4o passo, 3a fatia): instalador especifico do alvo
 * CSOUND_IF_SL::Play (passo 3 de T33, chamada indireta via vtable)
 * ligado ao shim real. Ver
 * docs/re-baseline/T33_SHIM_SPLICE_INTEGRATION_PRD.md secao 11. */
#ifndef FFT_SPLICE_T33_PLAY_H
#define FFT_SPLICE_T33_PLAY_H

#include <stdint.h>

/* Tenta instalar o splice de Play na .so original carregada em
 * original_base, patchando os DOIS call sites reais (0xBAE40 e
 * 0xBAEFC) para a mesma entrada. Retorna 0 em sucesso, -1 se a
 * guarda de bytes-esperados rejeitar em qualquer um dos dois sites
 * ou se a arquitetura nao for ARM32. Nunca aborta o processo e
 * nunca deixa metade instalada por rejeicao de guarda. */
int fft_splice_install_play(uintptr_t original_base);

#endif /* FFT_SPLICE_T33_PLAY_H */
