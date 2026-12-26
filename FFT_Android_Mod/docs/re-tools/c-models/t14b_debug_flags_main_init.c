/* T14 (boot slice, continuação de #704/R03): dois setters de flag de debug
 * chamados por Main_Init() (NOTES sec. 64) -- Debug_SetDebugDirectBtn(int)
 * (0x2bf32c, 56 B) e Debug_SetMapPolyCheck(int) (0x2bf364, 132 B). Ambos
 * escrevem o mesmo valor recebido em várias entradas de uma tabela indexada
 * (o setter real, 0xb546c, é tratado como caixa-preta nos dois lados, como
 * CTHREAD::Sync em t14_boot_framemove.c), e SetMapPolyCheck faz uma chamada
 * extra a um segundo setter de array plano (0x2b9cac, id fixo 0xa4) antes
 * do laço. Índices lidos diretamente dos bytes reais, não inferidos. */
#include <stdint.h>

typedef void (*set_field_fn)(void *base, int32_t index, int32_t value);
typedef void (*set_debug_fn)(int32_t id, int32_t value);

void Debug_SetDebugDirectBtn_model(int32_t val, void *base, set_field_fn set_field) {
    for (int32_t idx = 0xf; idx != 0x13; idx++)
        set_field(base, idx, val);
}

void Debug_SetMapPolyCheck_model(int32_t val, void *base, set_field_fn set_field,
                                 set_debug_fn set_debug) {
    set_debug(0xa4, val);
    for (int32_t idx = 0x13; idx <= 0x18; idx++)
        set_field(base, idx, val);
}
