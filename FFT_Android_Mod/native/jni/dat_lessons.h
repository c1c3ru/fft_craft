/* Lições de batalha do tutorial em PT-BR. Ver dat_lessons.c. */
#ifndef FFT_DAT_LESSONS_H
#define FFT_DAT_LESSONS_H

#include <stdint.h>

#define FFT_LESSONS 8

struct fft_lesson {
    uint32_t english[2]; /* textos em inglês nas tabelas de batalha e de mapa */
    uint32_t offset;     /* tradução, em fft_lesson_text */
};

/* Gerados por translation/tools/build_battle_lessons.py. */
extern const struct fft_lesson fft_lessons[FFT_LESSONS];
extern const char fft_lesson_text[];

/* Confere os 16 ponteiros antes de escrever; -1 se algum for inesperado. */
int fft_lessons_install(uintptr_t base);

#endif
