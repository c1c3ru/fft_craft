/* O jogo monta cada nome do mapa com recortes de uma folha de palavras: o registro
 * 142 do g2d.dat. As listas de recortes são os quadros 67-110 de uma tabela da
 * libgl2jni.so; os signos da data são os quadros 44-55. A folha e as listas em português só servem juntas: sem as duas, o
 * jogo fica com as duas originais. */
#include "dat_places.h"

#include <string.h>
#include <zlib.h>

#define FRAME_TABLE 0x3ddb78

static unsigned char sheet[FFT_PLACES_BYTES];
static int ready;

int fft_places_install(uintptr_t base) {
    volatile uint32_t *table = (volatile uint32_t *)(base + FRAME_TABLE);
    uLongf size = sizeof(sheet);

    for (int i = 0; i < FFT_PLACES; i++)
        if (table[fft_places[i].frame] != base + fft_places[i].english) return -1;
    if (uncompress(sheet, &size, fft_places_z, (uLong)(fft_places_z_end - fft_places_z)) != Z_OK ||
        size != sizeof(sheet)) return -1;
    for (int i = 0; i < FFT_PLACES; i++)
        table[fft_places[i].frame] = (uint32_t)(uintptr_t)(fft_place_frames + fft_places[i].offset);
    ready = 1;
    return 0;
}

void fft_places_sheet(void *dst, int size) {
    if (ready && size == FFT_PLACES_BYTES) memcpy(dst, sheet, FFT_PLACES_BYTES);
}
