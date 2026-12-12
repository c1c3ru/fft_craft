/* T33 (4o passo) -- ver splice_t33_getslformat.h e
 * docs/re-baseline/T33_SHIM_SPLICE_INTEGRATION_PRD.md.
 *
 * Offsets confirmados por varredura de bytes real em T33 passo 1
 * (docs/re-baseline/T33_GETSLFORMAT_SPLICE_POC.md): CALL_SITE_OFFSET
 * e o `bl` real pra GETSLFORMAT_OFFSET, ambos relativos ao inicio
 * do mapeamento da .so original (nao ao .text -- sao offsets de
 * arquivo/VA do ELF, que para uma .so PIE equivalem ao deslocamento
 * a partir do endereco de carregamento). */
#include "splice_t33_getslformat.h"
#include "splice_runtime.h"

#define T33_CALL_SITE_OFFSET 0xbbf04u
#define T33_GETSLFORMAT_OFFSET 0xbbc18u

#if defined(__arm__)

/* Reimplementacao pura ja provada em T33 passo 1 (zero chamadas de
 * saida) -- reaproveitada por inclusao direta do fonte original no
 * alvo de build (ver native/CMakeLists.txt), nao copiada. */
extern int t33_getslformat_replacement(int channelCount);

/* O call site real passa o argumento em r1, nao r0 (confirmado por
 * desmontagem, native/splice/t33_getslformat_replacement.c secao de
 * comentario) -- no teste Unicorn o harness fazia essa ponte; aqui,
 * num processo real, ninguem mais faz, entao o trampolim faz. Duas
 * instrucoes, nenhuma logica de jogo. */
__attribute__((naked)) static void fft_splice_trampoline_getslformat(void) {
    __asm__ volatile(
        "mov r0, r1\n"
        "b t33_getslformat_replacement\n");
}

int fft_splice_install_getslformat(uintptr_t original_base) {
    uintptr_t call_site = original_base + T33_CALL_SITE_OFFSET;
    uintptr_t original_target = original_base + T33_GETSLFORMAT_OFFSET;
    uintptr_t trampoline = (uintptr_t)&fft_splice_trampoline_getslformat;
    return fft_splice_patch_bl(call_site, original_target, trampoline);
}

#else /* !__arm__ */

int fft_splice_install_getslformat(uintptr_t original_base) {
    (void)original_base;
    /* O binario original e ARM32; noutra arquitetura os offsets nao
     * significam nada -- falha explicita, nunca tenta patchar. */
    return -1;
}

#endif
