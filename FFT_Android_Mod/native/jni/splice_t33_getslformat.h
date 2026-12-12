/* T33 (4o passo): instalador especifico do alvo GetSLFormat (passo 1
 * de T33, a fatia mais simples -- zero chamadas de saida) ligado ao
 * shim real. Ver docs/re-baseline/T33_SHIM_SPLICE_INTEGRATION_PRD.md. */
#ifndef FFT_SPLICE_T33_GETSLFORMAT_H
#define FFT_SPLICE_T33_GETSLFORMAT_H

#include <stdint.h>

/* Tenta instalar o splice de GetSLFormat na .so original carregada
 * em original_base. Retorna 0 em sucesso, -1 se a guarda de
 * bytes-esperados rejeitar (binario incompativel) ou se a
 * arquitetura nao for ARM32. Nunca aborta o processo. */
int fft_splice_install_getslformat(uintptr_t original_base);

#endif /* FFT_SPLICE_T33_GETSLFORMAT_H */
