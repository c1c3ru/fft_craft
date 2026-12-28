/* #917: ajuda de itens, jobs e habilidades em PT-BR. Ver dat_help.c. */
#ifndef FFT_DAT_HELP_H
#define FFT_DAT_HELP_H

#include <stdint.h>

/* Redireciona os dois blocos de ajuda da libgl2jni.so para os traduzidos.
 * Confere tudo antes de escrever; em falha devolve -1 e o jogo segue em inglês. */
int fft_help_install(uintptr_t base, uintptr_t get_block);

/* Corrige largura e desenho de ã õ ç â ê ô ó; -1 se a fonte não for a esperada. */
int fft_font_install(uintptr_t base);

#endif
