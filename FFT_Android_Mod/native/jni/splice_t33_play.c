/* T33 (4o passo, 3a fatia) -- ver splice_t33_play.h e
 * docs/re-baseline/T33_SHIM_SPLICE_INTEGRATION_PRD.md secao 11.
 *
 * Offsets de native/splice/t33_play_replacement.c (passo 3 de T33,
 * ja provado via Unicorn). A LOGICA abaixo e a MESMA ja provada ali
 * -- NAO reaproveitada por inclusao direta (como foi feito com
 * GetSLFormat) porque os 2 alvos internos (guard, helper) sao
 * enderecos fixos ASSUMINDO que a .so original esta mapeada na
 * base 0 (convencao do teste Unicorn de T33 passo 3); num processo
 * real, sob ASLR, precisam ser base_real + offset, resolvida em
 * tempo de execucao -- e esse arquivo nao pode ganhar uma segunda
 * funcao exportada pra receber a base como parametro, porque
 * docs/re-tools/test_t33_play_splice_poc.py::compile_arm_function
 * (ja mergeado) exige exatamente 1 simbolo de funcao no .text
 * compilado. Por isso a logica foi reescrita aqui, nao
 * referenciada -- sem prova independente nova da logica em si
 * (essa ja e de T33 passo 3); o que esta fatia testa e so o
 * mecanismo de integracao (resolucao de base + patch real), igual
 * ao que foi feito pra GetSLFormat e Stop.
 *
 * Diferenca central em relacao a Stop: Play tem DOIS call sites
 * reais para o mesmo corpo (0xBC0A4) -- 0xBAE40 (deferred: passa 1
 * em [sp,#4], adia a reproducao) e 0xBAEFC (immediate: passa 0,
 * permite a chamada indireta). Os dois sao `bl 0xbc0a4`
 * confirmados contra os bytes reais do ELF (0xeb000497 e
 * 0xeb000468). O layout de pilha e o mesmo nos dois sites
 * ([sp] = caller_arg, [sp,#4] = loop_flag), por isso uma unica
 * entrada serve pros dois -- e a pre-verificacao de guarda roda
 * nos dois sites antes de patchar qualquer um, pra nunca deixar
 * metade instalada por rejeicao.
 *
 * A chamada indireta (SetPlayState via vtable[0] de play_itf) e
 * dinamica -- nenhum endereco fixo a resolver pra ela. */
#include "splice_t33_play.h"
#include "splice_runtime.h"

#define T33_PLAY_DEFERRED_CALL_SITE_OFFSET 0xBAE40u
#define T33_PLAY_IMMEDIATE_CALL_SITE_OFFSET 0xBAEFCu
#define T33_PLAY_OFFSET 0xBC0A4u
#define T33_PLAY_GUARD_OFFSET 0xBB9B4u
#define T33_PLAY_HELPER_OFFSET 0xBC03Cu

#if defined(__arm__)

#include <stdint.h>

typedef int32_t (*guard_fn)(void *this_, int32_t channel);
typedef int32_t (*helper_fn)(void *this_, int32_t channel);
typedef int32_t (*set_play_state_fn)(void *play_itf, int32_t state);

static uintptr_t g_t33_play_original_base;

static int32_t t33_play_entry_core(void *this_, int32_t channel, int32_t vol,
                                   int32_t pan, int32_t caller_arg,
                                   int32_t loop_flag) {
    (void)pan;
    (void)caller_arg;

    uint8_t *channels = *(uint8_t **)((uint8_t *)this_ + 0x10);
    uint8_t *chan = channels + channel * 0x88;
    int32_t field4 = *(int32_t *)(chan + 0x4);
    if (field4 != 0) {
        return (int32_t)(intptr_t)this_; /* retrigger branch, fora do escopo */
    }

    int32_t field3c = *(int32_t *)(chan + 0x3c);
    if (field3c == 0) {
        return (int32_t)(intptr_t)this_; /* r0 nunca reescrito, mesmo quirk de CSOUND_IF_SL::Stop */
    }

    guard_fn guard = (guard_fn)(g_t33_play_original_base + T33_PLAY_GUARD_OFFSET);
    int32_t guard_result = guard(this_, channel);
    if (guard_result != 0) {
        return guard_result; /* reintentaria via Stop(); fora do escopo */
    }

    *(int32_t *)(chan + 0x4c) = vol;
    *(int64_t *)(chan + 0x28) = -1;
    *(int64_t *)(chan + 0x30) = -1;

    if (loop_flag != 0) {
        *(int32_t *)(chan + 0x48) = 3;
        *(int32_t *)(chan + 0x58) = 0;
        return guard_result; /* pula a chamada virtual */
    }

    *(int32_t *)(chan + 0x58) = vol != 0;

    helper_fn helper = (helper_fn)(g_t33_play_original_base + T33_PLAY_HELPER_OFFSET);
    int32_t helper_result = helper(this_, channel);

    int32_t field74 = *(int32_t *)(chan + 0x74);
    if (field74 == 0) {
        return helper_result;
    }

    void *play_itf = *(void **)(chan + 0x78);
    *(int32_t *)(chan + 0x48) = 2;

    void *itf_struct = *(void **)play_itf;
    set_play_state_fn fn = *(set_play_state_fn *)itf_struct;
    int32_t result = fn(play_itf, 3);
    if (result != 0) {
        return result;
    }

    *(int32_t *)(chan + 0x50) = 3;
    *(int32_t *)(chan + 0x58) = 0;
    return result;
}

/* Entrada com a convencao padrao ARM AAPCS exata que os call sites
 * reais esperam (this em r0, channel em r1, vol em r2, pan em r3,
 * caller_arg em [sp], loop_flag em [sp,#4], retorno em r0) -- sem
 * excentricidade de registrador (ao contrario de GetSLFormat), por
 * isso nenhum trampolim de troca de registrador e necessario aqui;
 * os `bl` patchados podem apontar direto pra esta funcao. */
int32_t fft_splice_t33_play_entry(void *this_, int32_t channel, int32_t vol,
                                  int32_t pan, int32_t caller_arg,
                                  int32_t loop_flag) {
    return t33_play_entry_core(this_, channel, vol, pan, caller_arg, loop_flag);
}

int fft_splice_install_play(uintptr_t original_base) {
    g_t33_play_original_base = original_base;
    uintptr_t original_target = original_base + T33_PLAY_OFFSET;
    uintptr_t new_target = (uintptr_t)&fft_splice_t33_play_entry;
    uintptr_t deferred_site = original_base + T33_PLAY_DEFERRED_CALL_SITE_OFFSET;
    uintptr_t immediate_site = original_base + T33_PLAY_IMMEDIATE_CALL_SITE_OFFSET;

    /* Pre-verifica os dois sites antes de patchar qualquer um: a
     * guarda de fft_splice_patch_bl ja rejeita sem escrever, mas
     * sem essa pre-verificacao um segundo site rejeitado deixaria
     * o primeiro patchado sozinho (metade instalada). */
    if (!fft_splice_bytes_match_expected_bl(deferred_site, original_target)) {
        return -1;
    }
    if (!fft_splice_bytes_match_expected_bl(immediate_site, original_target)) {
        return -1;
    }
    if (fft_splice_patch_bl(deferred_site, original_target, new_target) != 0) {
        return -1;
    }
    if (fft_splice_patch_bl(immediate_site, original_target, new_target) != 0) {
        /* Reverte o primeiro site pro alvo original (o estado atual
         * dele e `bl` pra entrada, entao a guarda aceita a volta). */
        fft_splice_patch_bl(deferred_site, new_target, original_target);
        return -1;
    }
    return 0;
}

#else /* !__arm__ */

int fft_splice_install_play(uintptr_t original_base) {
    (void)original_base;
    return -1;
}

#endif
