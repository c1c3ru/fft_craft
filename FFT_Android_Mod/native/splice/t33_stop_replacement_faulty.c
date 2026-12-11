/* Variante deliberadamente com bug de t33_stop_replacement.c, só para o
 * teste de fault injection: ignora o guard "mode == 4" e chama
 * CSOUND_IF_SL::Stop incondicionalmente. A divergencia correspondente nao
 * aparece no valor de retorno (igual nos dois ramos), so na contagem de
 * chamadas ao stub de SL_STOP -- ver T33_STOP_SPLICE_POC_PRD.md.
 */
#include <stdint.h>

#define GET_ENABLE_ADDR  0xba308u
#define SL_STOP_ADDR     0xbb838u
#define MEMSET_ADDR      0x714c4u

typedef int32_t (*get_enable_fn)(void *this_);
typedef int32_t (*sl_stop_fn)(void *this_sl, int32_t channel);
typedef void *(*memset_fn)(void *dst, int32_t value, uint32_t count);

int32_t t33_stop_replacement_faulty(void *this_, int32_t channel) {
    uint8_t *base = (uint8_t *)this_;
    void **entries = *(void ***)(base + 0x124);
    void *entry = entries[channel];

    int32_t enabled = ((get_enable_fn)GET_ENABLE_ADDR)(this_);
    if (!enabled) return enabled;
    if (!entry) return enabled;

    uint8_t *e = (uint8_t *)entry;
    if (e[0x4a] <= 1) return enabled;

    void *sl_this = *(void **)(base + 4);
    ((sl_stop_fn)SL_STOP_ADDR)(sl_this, channel);  /* BUG: sem o guard mode == 4 */

    e[0x4a] = 1;
    e[0x49] = (uint8_t)(e[0x49] & ~1);
    void *ret = ((memset_fn)MEMSET_ADDR)(e + 0x54, 0, 0x1c);
    return (int32_t)(intptr_t)ret;
}
