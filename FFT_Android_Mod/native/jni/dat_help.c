/* #917: a ajuda não vem do fftpack.bin, e sim de dois blocos em inglês dentro
 * da libgl2jni.so. Os traduzidos são maiores e não cabem no lugar; ficam nesta
 * biblioteca (translation/tools/build_help_blocks.py) e só os ponteiros mudam:
 *  - worldhelpbuf: todo o código o lê pela mesma entrada da GOT;
 *  - o outro: devolvido por pspMsgLzwBaseGet, que ignora o argumento. */
#include "dat_help.h"
#include "splice_runtime.h"

#include <stddef.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#define WORLD_SLOT 0x346634
#define WORLD_BLOCK 0x38de10

extern char fft_help_world[], fft_help_battle[];

static char *help_block(int kind) {
    (void)kind;
    return fft_help_battle;
}

int fft_help_install(uintptr_t base, uintptr_t get_block) {
    static const uintptr_t help_sites[] = {0x125664, 0x12690c, 0x127404,
        0x17a390, 0x18f328, 0x1964f0};
    const unsigned count = sizeof help_sites / sizeof *help_sites;
    uintptr_t *slot = (uintptr_t *)(base + WORLD_SLOT);

    if (*slot != base + WORLD_BLOCK) return -1;
    for (unsigned i = 0; i < count; i++)
        if (!fft_splice_bytes_match_expected_bl(base + help_sites[i], get_block))
            return -1;

    /* A GOT fica em RELRO: só leitura depois da relocação. */
    uintptr_t page = (uintptr_t)sysconf(_SC_PAGESIZE);
    void *start = (void *)((uintptr_t)slot & ~(page - 1));
    if (mprotect(start, page, PROT_READ | PROT_WRITE)) return -1;
    *slot = (uintptr_t)fft_help_world;
    mprotect(start, page, PROT_READ);

    for (unsigned i = 0; i < count; i++)
        if (fft_splice_patch_bl(base + help_sites[i], get_block,
                                (uintptr_t)help_block)) return -1;
    return 0;
}

/* Letras ã õ ç â ê ô ó (códigos 0x898 a 0x89e). A biblioteca as avança 10
 * colunas, como kanji, e não 4, como as outras letras: "nã o". */
#define LETTERS 7
#define FIRST_LETTER 0x898
#define GLYPH_SIZE 35
#define FONT 0x356e54

extern const unsigned char fft_font_letters[LETTERS * GLYPH_SIZE];

int fft_font_install(uintptr_t base) {
    static const uintptr_t widths[] = {0x373cdc, 0x37f3d0}; /* proport, wproport */
    static const unsigned char old[LETTERS] = {10, 10, 10, 10, 10, 10, 10};

    for (unsigned i = 0; i < 2; i++)
        if (memcmp((void *)(base + widths[i] + FIRST_LETTER), old, LETTERS)) return -1;
    /* Tudo em .data, que já permite escrita. */
    for (unsigned i = 0; i < 2; i++)
        memset((void *)(base + widths[i] + FIRST_LETTER), 4, LETTERS);
    memcpy((void *)(base + FONT + FIRST_LETTER * GLYPH_SIZE), fft_font_letters,
           sizeof fft_font_letters);
    return 0;
}
