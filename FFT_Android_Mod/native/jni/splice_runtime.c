/* T33 (4o passo) -- ver splice_runtime.h e
 * docs/re-baseline/T33_SHIM_SPLICE_INTEGRATION_PRD.md.
 *
 * _GNU_SOURCE necessario no host (glibc) pra expor Dl_info/dladdr --
 * sao extensoes GNU por tras de feature-test macro ali, diferente de
 * Bionic (Android), onde dladdr() e sempre visivel sem isto. Definido
 * antes de qualquer #include, como as feature-test macros exigem. */
#define _GNU_SOURCE
#include "splice_runtime.h"

#include <dlfcn.h>
#include <stdint.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

/* Mesma aritmetica de patch_bl() em
 * docs/re-tools/test_t33_getslformat_splice_poc.py -- `bl` ARM
 * incondicional, deslocamento de 24 bits assinado em palavras,
 * relativo a (at_addr + 8) por causa do pipeline do ARM classico. */
static int fft_splice_encode_bl(uintptr_t at_addr, uintptr_t target_addr, uint32_t *out_word) {
    int64_t delta = (int64_t)target_addr - (int64_t)(at_addr + 8);
    if (delta % 4 != 0) {
        return -1;
    }
    int64_t imm24 = delta / 4;
    if (imm24 < -(1 << 23) || imm24 >= (1 << 23)) {
        return -1;
    }
    *out_word = 0xEB000000u | ((uint32_t)imm24 & 0xFFFFFFu);
    return 0;
}

int fft_splice_bytes_match_expected_bl(uintptr_t at_addr, uintptr_t expected_target_addr) {
    uint32_t expected_word;
    if (fft_splice_encode_bl(at_addr, expected_target_addr, &expected_word) != 0) {
        return 0;
    }
    uint32_t actual_word;
    memcpy(&actual_word, (const void *)at_addr, sizeof(actual_word));
    return actual_word == expected_word;
}

static long fft_splice_page_size(void) {
    long sz = sysconf(_SC_PAGESIZE);
    return sz > 0 ? sz : 4096;
}

int fft_splice_patch_bl(uintptr_t at_addr, uintptr_t original_target_addr,
                         uintptr_t new_target_addr) {
    if (!fft_splice_bytes_match_expected_bl(at_addr, original_target_addr)) {
        return -1; /* nunca patcha sem confirmar o estado atual */
    }

    uint32_t new_word;
    if (fft_splice_encode_bl(at_addr, new_target_addr, &new_word) != 0) {
        return -1; /* novo alvo fora do alcance de 24 bits do bl */
    }

    long page = fft_splice_page_size();
    uintptr_t page_start = at_addr & ~(uintptr_t)(page - 1);
    size_t span = (size_t)((at_addr + sizeof(new_word)) - page_start);
    void *page_ptr = (void *)page_start;

    if (mprotect(page_ptr, span, PROT_READ | PROT_WRITE | PROT_EXEC) != 0) {
        return -1;
    }

    memcpy((void *)at_addr, &new_word, sizeof(new_word));

#if defined(__GNUC__)
    __builtin___clear_cache((char *)at_addr, (char *)(at_addr + sizeof(new_word)));
#endif

    /* Restaura RX (nao falha a instalacao so porque a restauracao
     * nao pode ser feita; o patch em si ja aconteceu). */
    mprotect(page_ptr, span, PROT_READ | PROT_EXEC);

    return 0;
}

uintptr_t fft_splice_resolve_image_base(const void *known_symbol_addr) {
    Dl_info info;
    if (dladdr(known_symbol_addr, &info) == 0 || info.dli_fbase == NULL) {
        return 0;
    }
    return (uintptr_t)info.dli_fbase;
}
