/* Mensagens de sistema em PT-BR. Ver dat_messages.c. */
#ifndef FFT_DAT_MESSAGES_H
#define FFT_DAT_MESSAGES_H

#include <stdint.h>

struct fft_message {
    uint32_t address; /* mensagem em inglês, relativa à base da libgl2jni.so */
    uint32_t offset;  /* tradução, em fft_message_text */
};

/* Gerados por translation/tools/build_system_messages.py, em ordem de endereço. */
extern const struct fft_message fft_messages[];
extern const unsigned fft_message_count;
extern char fft_message_text[];
extern const unsigned fft_message_text_size;

/* Substitutas de [w]asmSerchMessagePointer e de [bcej]GetMesAdr. */
char *fft_search_message(char *text, int number);
char *fft_get_message(char *text, short number, int unused);

/* Confere as sete funções antes de escrever; -1 se alguma for inesperada. */
int fft_messages_install(uintptr_t base);

#endif
