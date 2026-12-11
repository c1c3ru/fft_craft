# T33 (segundo passo) — Spec: splice de `CSOUND_IF::Stop` (chamadas externas)

Depende do PRD em [`T33_STOP_SPLICE_POC_PRD.md`](T33_STOP_SPLICE_POC_PRD.md). Segue a mesma estrutura
de arquivos do primeiro passo (`T33_SPLICE_POC_SPEC.md`), adaptada pro caso com chamadas.

## Arquivo 1 — `native/splice/t33_stop_replacement.c` (CREATE)

Reimplementação fiel da desmontagem da seção 2 do PRD, em C puro (sem asm inline): chamadas de volta
pro binário original via ponteiros de função cast pra endereço absoluto fixo (convenção de registrador
padrão ARM AAPCS em todos os 3 casos -- `this` em r0, 2º argumento em r1, retorno em r0 -- confirmada no
PRD, nenhuma excentricidade de registrador como a de `GetSLFormat`).

```c
#include <stdint.h>
#include <string.h>

#define GET_ENABLE_ADDR  0xba308u
#define SL_STOP_ADDR     0xbb838u
#define MEMSET_ADDR      0x714c4u

typedef int32_t (*get_enable_fn)(void *this_);
typedef int32_t (*sl_stop_fn)(void *this_sl, int32_t channel);
typedef void *(*memset_fn)(void *dst, int32_t value, uint32_t count);

int32_t t33_stop_replacement(void *this_, int32_t channel) {
    uint8_t *base = (uint8_t *)this_;
    void **entries = *(void ***)(base + 0x124);
    void *entry = entries[channel];

    int32_t enabled = ((get_enable_fn)GET_ENABLE_ADDR)(this_);
    if (!enabled) return enabled;
    if (!entry) return enabled;

    uint8_t *e = (uint8_t *)entry;
    if (e[0x4a] <= 1) return enabled;

    int32_t mode = *(int32_t *)base;
    if (mode == 4) {
        void *sl_this = *(void **)(base + 4);
        ((sl_stop_fn)SL_STOP_ADDR)(sl_this, channel);
    }

    e[0x4a] = 1;
    e[0x49] = (uint8_t)(e[0x49] & ~1);
    void *ret = ((memset_fn)MEMSET_ADDR)(e + 0x54, 0, 0x1c);
    return (int32_t)(intptr_t)ret;
}
```

## Arquivo 2 — `native/splice/t33_stop_replacement_faulty.c` (CREATE)

Única mudança: ignora o guard `mode == 4` e **sempre** chama `CSOUND_IF_SL::Stop`, independentemente do
modo -- a divergência que o teste de fault injection precisa detectar (não no valor de retorno, que é
igual nos dois ramos, mas na CONTAGEM de chamadas ao stub de `SL_STOP`).

```c
/* idêntico a t33_stop_replacement.c, exceto: */
    ((sl_stop_fn)SL_STOP_ADDR)(sl_this, channel);   /* chamado incondicionalmente, fora do "if (mode == 4)" */
```

## Arquivo 3 — `docs/re-tools/test_t33_stop_splice_poc.py` (CREATE)

Harness dedicado (não estende `differential_harness.py` -- ver seção 4 do PRD), seguindo a mesma forma
de `test_t33_getslformat_splice_poc.py`, com as diferenças:

- `_load_text_window(addr_low, addr_high)`: generaliza o helper anterior pra aceitar duas janelas
  separadas (call site + scratch), já que agora não cabem numa página só.
- `run_call_site(this, channel, entries, mode, byte_override=None, scratch=None)`: monta a struct
  `this` (campos `0x0`=mode, `0x4`=sl_this, `0x124`=ponteiro pra array de entries) e as entries
  (`0x49`, `0x4a`) em memória; mapeia a página do call site (`0x2b2000`-ish) com bytes reais do `.so`;
  roda a 1ª instrução (o `bl` real ou patchado) com LR forçado pra sentinela igual ao PoC anterior;
  depois entra num loop que, a cada passo, se o PC saiu do intervalo declarado E está em
  `stub_calls`, intercepta (lê registradores, escreve r0, pula pro LR real) -- portado de
  `differential_harness.run_original` linhas 168-180, não reinventado.
- `stub_calls` fixo: `{GET_ENABLE_ADDR: get_enable_stub, SL_STOP_ADDR: sl_stop_stub(gravando chamadas em
  uma lista), MEMSET_ADDR: memset_stub}` -- os 2 primeiros e o terceiro copiados literalmente das
  convenções em `test_t25_csoundif_suspend_resume.py`/`test_t08_makeheader.py`.
- `patch_bl(call_site_addr, target_addr)`: reaproveitado (mesma função, copiada) do PoC anterior.

5 testes:
1. `test_baseline_matches_known_semantics` -- 5 casos (seção 5 do PRD: desabilitado, sem entry, já
   parado, mode!=4, mode==4) contra o `.so` real sem patch, confirmando r0 E se `SL_STOP` foi chamado
   (contagem exata: 0 ou 1).
2. `test_spliced_call_site_matches_baseline_for_every_case` -- mesmos 5 casos, call site patchado pra
   `t33_stop_replacement.c` cross-compilado; r0 E contagem de chamadas a `SL_STOP` devem bater com o
   baseline em cada caso (inclusive o caso mode!=4, onde a contagem esperada é ZERO).
3. `test_faulty_replacement_always_calls_sl_stop_is_detected` -- caso `mode != 4`: o real (e o
   replacement correto) NÃO chamam `SL_STOP` (contagem 0); o replacement faulty chama (contagem 1) --
   divergência detectada na contagem, não no r0 (que pode coincidir).
4. `test_memset_tail_runs_for_every_terminal_case` -- confirma que os 28 bytes em `entry+0x54` ficam
   zerados nos casos que atingem o rabo comum (mode!=4 e mode==4), e que o retorno bate com
   `entry+0x54` (convenção de retorno do `memset`).
5. `test_patch_bl_rejects_out_of_range_target` -- reaproveitado do PoC anterior (mesma função
   `patch_bl`), só confirmando que ainda funciona pra esta nova distância real (~526 KB).

## Arquivo 4 — `docs/re-baseline/T33_STOP_SPLICE_POC.md` (CREATE, só depois dos testes passarem)

Relatório final nos mesmos moldes do PoC anterior: o que foi provado, reflexão registrada se houver
retrabalho, pendências (vtable de `CSOUND_IF_SL::Stop` continua não resolvida; `StopAll`/outros
chamadores de `Stop` não tocados).

## Arquivo 5 — `docs/RE_COMPLETUDE_TASKS.md` (MODIFY, só depois)

Acrescentar à entrada de T33 já existente (não duplicar o item), citando o 2º passo.

## Fora do Spec

Não tocar em `differential_harness.py`, no PoC de `GetSLFormat`, nem em `StopAll`/`Jingle_Stop`. Não
resolver a vtable de `CSOUND_IF_SL::Stop`. Sem `LOOP_STATE.md`.
