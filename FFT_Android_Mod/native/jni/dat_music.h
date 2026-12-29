/* Trava entre a thread do som e a troca de música. Ver dat_music.c. */
#ifndef FFT_DAT_MUSIC_H
#define FFT_DAT_MUSIC_H

#include <stdint.h>

int fft_music_decode(void *loader, signed char *out, int size,
                     long long loop_in, long long loop_out, int *looped);
int fft_music_open(void *loader, char *path, unsigned char *data,
                   unsigned offset, unsigned size);
void fft_music_unmap(void *map);
int fft_music_clear(void *vorbis);

/* Confere todos os pontos antes de escrever; -1 se algum for inesperado. */
int fft_music_install(uintptr_t base);

#endif
