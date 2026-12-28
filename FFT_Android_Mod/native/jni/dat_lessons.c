/* wait_direc (batalha) e sua cópia do mapa sobrescrevem o texto da cena com o da
 * libgl2jni.so, achado por duas tabelas de ponteiros. Só os ponteiros mudam: as
 * traduções têm o mesmo tamanho dos textos em inglês. As tabelas ficam na área
 * que o Android deixa somente para leitura depois de carregar a biblioteca. */
#include "dat_lessons.h"

#include <sys/mman.h>
#include <unistd.h>

static const uint32_t tables[2] = {0x343388, 0x3434d4};

int fft_lessons_install(uintptr_t base) {
    uintptr_t page = (uintptr_t)sysconf(_SC_PAGESIZE);
    uintptr_t first = (base + tables[0]) & ~(page - 1);
    size_t size = base + tables[1] + FFT_LESSONS * sizeof(uint32_t) - first;

    for (int t = 0; t < 2; t++)
        for (int i = 0; i < FFT_LESSONS; i++)
            if (((const uint32_t *)(base + tables[t]))[i] != base + fft_lessons[i].english[t])
                return -1;
    if (mprotect((void *)first, size, PROT_READ | PROT_WRITE)) return -1;
    for (int t = 0; t < 2; t++)
        for (int i = 0; i < FFT_LESSONS; i++)
            ((volatile uint32_t *)(base + tables[t]))[i] =
                (uint32_t)(uintptr_t)(fft_lesson_text + fft_lessons[i].offset);
    mprotect((void *)first, size, PROT_READ);
    return 0;
}
