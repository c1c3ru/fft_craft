/* T33 (4o passo) -- ver splice_t33_stop.h e
 * docs/re-baseline/T33_SHIM_SPLICE_INTEGRATION_PRD.md secao 8.
 *
 * Offsets de native/splice/t33_stop_replacement.c (passo 2 de T33,
 * ja provado via Unicorn). A LOGICA abaixo e a MESMA ja provada ali
 * -- NAO reaproveitada por inclusao direta (como foi feito com
 * GetSLFormat) porque os 3 alvos internos (GetEnable, SL::Stop,
 * memset) sao enderecos fixos ASSUMINDO que a .so original esta
 * mapeada na base 0 (convencao do teste Unicorn de T33 passo 2);
 * num processo real, sob ASLR, precisam ser base_real + offset,
 * resolvida em tempo de execucao -- e esse arquivo nao pode ganhar
 * uma segunda funcao exportada pra receber a base como parametro,
 * porque docs/re-tools/test_t33_stop_splice_poc.py::compile_arm_function
 * (ja mergeado) exige exatamente 1 simbolo de funcao no .text
 * compilado. Por isso a logica foi reescrita aqui, nao
 * referenciada -- sem prova independente nova da logica em si
 * (essa ja e de T33 passo 2); o que esta fatia testa e so o
 * mecanismo de integracao (resolucao de base + patch real), igual
 * ao que foi feito pra GetSLFormat. */
#include "splice_t33_stop.h"
#include "splice_runtime.h"

#define T33_STOP_CALL_SITE_OFFSET 0x2B2FBCu
#define T33_STOP_OFFSET 0xBA684u
#define T33_GET_ENABLE_OFFSET 0xBA308u
#define T33_SL_STOP_OFFSET 0xBB838u
#define T33_MEMSET_OFFSET 0x714C4u

#if defined(__arm__)

#include <stdint.h>

typedef int32_t (*get_enable_fn)(void *this_);
typedef int32_t (*sl_stop_fn)(void *this_sl, int32_t channel);
typedef void *(*memset_fn)(void *dst, int32_t value, uint32_t count);

static uintptr_t g_t33_stop_original_base;

static int32_t t33_stop_entry_core(void *this_, int32_t channel) {
    uint8_t *base = (uint8_t *)this_;
    void **entries = *(void ***)(base + 0x124);
    void *entry = entries[channel];

    get_enable_fn get_enable =
        (get_enable_fn)(g_t33_stop_original_base + T33_GET_ENABLE_OFFSET);
    int32_t enabled = get_enable(this_);
    if (!enabled) return enabled;
    if (!entry) return enabled;

    uint8_t *e = (uint8_t *)entry;
    if (e[0x4a] <= 1) return enabled;

    int32_t mode = *(int32_t *)base;
    if (mode == 4) {
        void *sl_this = *(void **)(base + 4);
        sl_stop_fn sl_stop = (sl_stop_fn)(g_t33_stop_original_base + T33_SL_STOP_OFFSET);
        sl_stop(sl_this, channel);
    }

    e[0x4a] = 1;
    e[0x49] = (uint8_t)(e[0x49] & ~1);
    memset_fn do_memset = (memset_fn)(g_t33_stop_original_base + T33_MEMSET_OFFSET);
    void *ret = do_memset(e + 0x54, 0, 0x1c);
    return (int32_t)(intptr_t)ret;
}

/* Entrada com a convencao padrao ARM AAPCS exata que o call site
 * real espera (this em r0, channel em r1, retorno em r0) -- sem
 * excentricidade de registrador (ao contrario de GetSLFormat), por
 * isso nenhum trampolim de troca de registrador e necessario aqui;
 * o `bl` patchado pode apontar direto pra esta funcao. */
int32_t fft_splice_t33_stop_entry(void *this_, int32_t channel) {
    return t33_stop_entry_core(this_, channel);
}

int fft_splice_install_stop(uintptr_t original_base) {
    g_t33_stop_original_base = original_base;
    uintptr_t call_site = original_base + T33_STOP_CALL_SITE_OFFSET;
    uintptr_t original_target = original_base + T33_STOP_OFFSET;
    uintptr_t new_target = (uintptr_t)&fft_splice_t33_stop_entry;
    return fft_splice_patch_bl(call_site, original_target, new_target);
}

#else /* !__arm__ */

int fft_splice_install_stop(uintptr_t original_base) {
    (void)original_base;
    return -1;
}

#endif
