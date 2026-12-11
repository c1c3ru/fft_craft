#include <stdint.h>

#define GUARD_ADDR 0xbb9b4u
#define HELPER_ADDR 0xbc03cu

typedef int32_t (*guard_fn)(void *this_, int32_t channel);
typedef int32_t (*helper_fn)(void *this_, int32_t channel);
typedef int32_t (*set_play_state_fn)(void *play_itf, int32_t state);

/* Bug deliberado: ignora o resultado da chamada virtual (*playItf)->SetPlayState
 * e SEMPRE marca o canal como "tocando" (field_0x50 = 3), mesmo quando a
 * chamada virtual falhou. O retorno é preservado para isolar a divergência
 * nas escritas de +0x50 e +0x58. */
int32_t t33_play_replacement_faulty(
    void *this_, int32_t channel, int32_t vol, int32_t pan,
    int32_t caller_arg, int32_t loop_flag) {
    (void)pan;
    (void)caller_arg;

    uint8_t *channels = *(uint8_t **)((uint8_t *)this_ + 0x10);
    uint8_t *chan = channels + channel * 0x88;
    int32_t field4 = *(int32_t *)(chan + 0x4);
    if (field4 != 0) {
        return (int32_t)(intptr_t)this_;
    }

    int32_t field3c = *(int32_t *)(chan + 0x3c);
    if (field3c == 0) {
        return (int32_t)(intptr_t)this_;
    }

    int32_t guard_result = ((guard_fn)GUARD_ADDR)(this_, channel);
    if (guard_result != 0) {
        return guard_result;
    }

    *(int32_t *)(chan + 0x4c) = vol;
    *(int64_t *)(chan + 0x28) = -1;
    *(int64_t *)(chan + 0x30) = -1;

    if (loop_flag != 0) {
        *(int32_t *)(chan + 0x48) = 3;
        *(int32_t *)(chan + 0x58) = 0;
        return guard_result;
    }

    *(int32_t *)(chan + 0x58) = vol != 0;

    int32_t helper_result = ((helper_fn)HELPER_ADDR)(this_, channel);

    int32_t field74 = *(int32_t *)(chan + 0x74);
    if (field74 == 0) {
        return helper_result;
    }

    void *play_itf = *(void **)(chan + 0x78);
    *(int32_t *)(chan + 0x48) = 2;

    void *itf_struct = *(void **)play_itf;
    set_play_state_fn fn = *(set_play_state_fn *)itf_struct;
    int32_t result = fn(play_itf, 3);

    /* BUG: marca como tocando mesmo se result != 0 */
    *(int32_t *)(chan + 0x50) = 3;
    *(int32_t *)(chan + 0x58) = 0;
    return result;
}
