/* T33 (4o passo): instalador especifico do alvo CSOUND_IF::Stop
 * (passo 2 de T33, com chamadas externas reais) ligado ao shim
 * real. Ver docs/re-baseline/T33_SHIM_SPLICE_INTEGRATION_PRD.md
 * secao 8. */
#ifndef FFT_SPLICE_T33_STOP_H
#define FFT_SPLICE_T33_STOP_H

#include <stdint.h>

/* Tenta instalar o splice de Stop na .so original carregada em
 * original_base. Retorna 0 em sucesso, -1 se a guarda de
 * bytes-esperados rejeitar ou se a arquitetura nao for ARM32. Nunca
 * aborta o processo. */
int fft_splice_install_stop(uintptr_t original_base);

#endif /* FFT_SPLICE_T33_STOP_H */
