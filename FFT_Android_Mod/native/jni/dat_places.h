/* Nomes de lugares do mapa-múndi em PT-BR. Ver dat_places.c. */
#ifndef FFT_DAT_PLACES_H
#define FFT_DAT_PLACES_H

#include <stdint.h>

#define FFT_PLACES 54 /* 10 signos e 44 lugares */
#define FFT_PLACES_RECORD 142 /* folha de palavras no g2d.dat */
#define FFT_PLACES_BYTES 0x20000

struct fft_place {
    uint32_t frame;   /* posição na tabela de quadros */
    uint32_t english; /* lista de recortes original na libgl2jni.so */
    uint32_t offset;  /* lista em português, em fft_place_frames */
};

/* Gerados por translation/tools/place_names.py. */
extern const struct fft_place fft_places[FFT_PLACES];
extern const uint32_t fft_place_frames[];
extern const unsigned char fft_places_z[], fft_places_z_end[];

/* Confere os ponteiros e abre a folha antes de escrever; -1 se algo for inesperado. */
int fft_places_install(uintptr_t base);

/* Troca a folha recém-lida do g2d.dat (size bytes em dst), só depois de instalado. */
void fft_places_sheet(void *dst, int size);

#endif
