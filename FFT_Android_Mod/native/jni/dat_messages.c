/* O jogo guarda as mensagens em blocos e chega à de número N contando os fins
 * de mensagem (FE ou FF). As traduções podem ser maiores, então os blocos ficam
 * como estão: estas funções contam igual às originais e, no fim, trocam o
 * endereço da mensagem em inglês pelo da tradução, quando existe. */
#include "dat_messages.h"

#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

static uintptr_t image;

static char *translated(char *text) {
    uintptr_t address = (uintptr_t)text - image;
    unsigned low = 0, high = fft_message_count;
    while (low < high) {
        unsigned middle = (low + high) / 2;
        if (fft_messages[middle].address < address) low = middle + 1;
        else high = middle;
    }
    if (low < fft_message_count && fft_messages[low].address == address)
        return fft_message_text + fft_messages[low].offset;
    return text;
}

/* Quem continua contando a partir de uma tradução precisa do bloco original. */
static char *original(char *text) {
    uintptr_t offset = (uintptr_t)text - (uintptr_t)fft_message_text;
    if (offset < fft_message_text_size)
        for (unsigned i = 0; i < fft_message_count; i++)
            if (fft_messages[i].offset == offset)
                return (char *)(image + fft_messages[i].address);
    return text;
}

char *fft_search_message(char *text, int number) {
    if (!number) return translated(text);
    text = original(text);
    for (int seen = 0; seen != number;)
        if ((unsigned char)*text++ >= 0xfe) seen++;
    return translated(text);
}

char *fft_get_message(char *text, short number, int unused) {
    (void)unused;
    if (!number) return translated(text);
    text = original(text);
    while (number) {
        unsigned char code = (unsigned char)*text++;
        if (code >= 0xfe) number--;
        else if (code >= 0xd0 && code <= 0xdf) text++;
    }
    return translated(text);
}

static const struct { uint32_t address; int counts_codes; } functions[] = {
    {0x159a78, 0}, {0x16204c, 0},                /* [w]asmSerchMessagePointer */
    {0x173720, 1}, {0x179e78, 1}, {0x18ed9c, 1}, /* cGetMesAdr, bGetMesAdr, eGetMesAdr */
    {0x196108, 1}, {0x1b672c, 1},                /* jGetMesAdr, GetMesAdr */
};
#define FUNCTIONS (sizeof functions / sizeof *functions)

int fft_messages_install(uintptr_t base) {
    /* As três primeiras instruções de cada formato. */
    static const uint32_t start[2][3] = {
        {0xe3510000, 0xe5d02000, 0x012fff1e},  /* cmp r1, #0; ldrb r2, [r0]; bxeq lr */
        {0xe3510000, 0xe1a03000, 0x0a00000e}}; /* cmp r1, #0; mov r3, r0; beq fim */
    uintptr_t page = (uintptr_t)sysconf(_SC_PAGESIZE);

    for (unsigned i = 0; i < FUNCTIONS; i++)
        if (memcmp((void *)(base + functions[i].address), start[functions[i].counts_codes],
                   sizeof *start)) return -1;
    image = base;
    for (unsigned i = 0; i < FUNCTIONS; i++) {
        uintptr_t at = base + functions[i].address;
        uint32_t jump[2] = {0xe51ff004, /* ldr pc, [pc, #-4] */
            (uint32_t)(functions[i].counts_codes ? (uintptr_t)fft_get_message
                                                 : (uintptr_t)fft_search_message)};
        void *first = (void *)(at & ~(page - 1));
        size_t size = at + sizeof jump - (uintptr_t)first;
        if (mprotect(first, size, PROT_READ | PROT_WRITE | PROT_EXEC)) return -1;
        memcpy((void *)at, jump, sizeof jump);
        __builtin___clear_cache((char *)at, (char *)at + sizeof jump);
        mprotect(first, size, PROT_READ | PROT_EXEC);
    }
    return 0;
}
