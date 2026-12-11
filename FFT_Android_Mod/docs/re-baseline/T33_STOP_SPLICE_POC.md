# T33 — Segundo passo: prova de splicing de uma função com chamadas externas reais

Depende de T33 (primeiro passo, [`T33_GETSLFORMAT_SPLICE_POC.md`](T33_GETSLFORMAT_SPLICE_POC.md)) e dos
PRD/Spec em [`T33_STOP_SPLICE_POC_PRD.md`](T33_STOP_SPLICE_POC_PRD.md)/
[`T33_STOP_SPLICE_POC_SPEC.md`](T33_STOP_SPLICE_POC_SPEC.md). Executado em 2026-12-11.

**Estado: `in_progress`** (mesma ressalva do primeiro passo: prova pontual, não fatia jogável real,
não integrada ao shim de T32 nem ao APK).

## 1. O que faltava depois do primeiro passo

O PoC anterior (`GetSLFormat`) prova splice de uma função **sem nenhuma chamada**. Isso deixava em
aberto a pergunta mais importante pra qualquer migração de verdade: a maioria das funções do motor
chama outras funções — o código splicado precisa conseguir fazer o mesmo, emitindo chamadas reais de
volta pro binário original a partir de um endereço de scratch arbitrário.

## 2. Alvo e achado de pesquisa (delegado ao subagente `inventario`, não investigado à mão)

`CSOUND_IF::Stop(int)` (`0xba684`-`0xba700`, 124 B). Confirmado por desmontagem Capstone (não suposto):
faz exatamente 2 chamadas `bl` a endereço fixo — `CSOUND_IF::GetEnable()` (`0xba308`) sempre, e
`CSOUND_IF_SL::Stop(int)` (`0xbb838`) só quando `this->mode == 4` — e termina com um tail call
(`b`, não `bl`) pra `memset@plt` (`0x714c4`, confirmado thunk PLT real por desmontagem, não
executável sob Unicorn sem simular o linker dinâmico). Nenhuma fatia reconstruída existia pra ela.

Call site real usado: `0x2b2fbc` (`bl 0xba684`), dentro de `musicPlayer_Stop()` (`0x2b2f7c`) — uma
função de alto nível, bem distante do cluster `CSOUND_IF` (~526 KB), confirmando que o splice funciona
a qualquer distância dentro do alcance de 24 bits de um `bl` (±32 MB), não só dentro da mesma página
como no primeiro passo.

## 3. Mecanismo: chamada de volta sem assembly inline

A reimplementação (`native/splice/t33_stop_replacement.c`) chama `GetEnable`/`CSOUND_IF_SL::Stop`/
`memset` via **ponteiros de função cast pro endereço absoluto fixo** (`((get_enable_fn)0xba308)(this)`),
não assembly inline — confirmado compilando de verdade: o NDK clang gera `movw`/`movt` pra carregar a
constante num registrador seguido de `blx`, exatamente a mesma técnica que o binário original usaria
pra uma chamada indireta. As 3 convenções de registrador (`this` em r0, 2º argumento em r1, retorno em
r0) são o AAPCS padrão — sem a excentricidade de registrador do `GetSLFormat` (r1 em vez de r0).

As 3 chamadas de saída são sempre stubadas no teste (nunca executadas de verdade): `GetEnable` por
uniformidade com o padrão já usado em `test_t25_csoundif_suspend_resume.py`; `CSOUND_IF_SL::Stop`
porque rodá-la de verdade puxaria a vtable que o primeiro passo já deixou documentada como pendência;
`memset@plt` porque é um thunk PLT real. Os 3 stubs reusam literalmente a semântica já testada em
`test_t08_makeheader.py:117-120` (memset real em Python) e `test_t25_csoundif_suspend_resume.py:77-91`
(GetEnable por valor), não reinventada.

## 4. Testes (5, todos passando, 0,612 s, sem retrabalho desta vez)

5 casos cobrindo as desmontagem da seção 2 do PRD: desabilitado, sem entry, já parado (ambos early-exit
com `r0` = valor de `GetEnable`), `mode != 4` (chega ao rabo comum SEM chamar `SL_STOP`) e `mode == 4`
(chama `SL_STOP` exatamente uma vez, com os argumentos corretos, ANTES de cair no mesmo rabo).

1. `test_baseline_matches_known_semantics` — `.so` real, sem patch, confirmando `r0` E a contagem
   exata de chamadas a `SL_STOP` (0 ou 1) pra cada um dos 5 casos, mais o conteúdo final da entry
   (`0x49`/`0x4a` marcados, `0x54..0x70` zerado) nos casos que chegam ao rabo.
2. `test_spliced_call_site_matches_baseline_for_every_case` — call site patchado pro replacement
   cross-compilado; `r0`, contagem de chamadas a `SL_STOP` e bytes finais da entry batem com o
   baseline em todos os 5 casos — **inclusive no caso `mode != 4`, onde a contagem esperada é ZERO**
   (prova que a chamada condicional foi reproduzida, não "sempre chama" ou "nunca chama").
3. `test_faulty_replacement_always_calls_sl_stop_is_detected` — fault injection: uma variante que
   ignora o guard `mode == 4` e chama `SL_STOP` incondicionalmente diverge na CONTAGEM de chamadas
   (1 faulty vs. 0 real), mesmo quando o valor de retorno final poderia coincidir — prova que a
   divergência é genuína, não um acidente de `r0`.
4. `test_memset_tail_runs_for_every_terminal_case` — confirma os 28 bytes zerados e o retorno
   `entry+0x54` (convenção real de retorno do `memset`) nos 2 casos que chegam ao rabo.
5. `test_patch_bl_rejects_out_of_range_target` — guarda de alcance do `bl`, reconfirmada pra esta
   nova distância real (~526 KB).

Harness dedicado (não `differential_harness.run_original` — ver PRD seção 4: seu modelo de um único
intervalo `[start, end)` não cobre executar a partir de um call site real fora desse intervalo), mas
reaproveitando sem alteração as assinaturas e semânticas de stub já testadas em T08/T25. Nenhum arquivo
existente foi alterado.

## 5. O que isso prova e o que ainda não prova

**Prova, além do primeiro passo:** o código splicado, rodando de um endereço de scratch arbitrário,
consegue emitir chamadas reais de volta pro binário original — incluindo uma chamada CONDICIONAL,
reproduzida fielmente (não sempre, não nunca) — sem precisar de assembly inline, usando só ponteiros de
função padrão em C.

**NÃO prova:** o caso de chamada VIRTUAL (vtable) — `CSOUND_IF_SL::Stop` continua sendo stubada, não
executada de verdade, exatamente a mesma pendência que o primeiro passo já deixava. Também não resolve
como simular o linker dinâmico pra deixar um thunk PLT (como `memset@plt`) rodar de verdade em vez de
stubado — se uma migração real precisar chamar uma função de libc, isso ainda terá que ser resolvido.

## 6. Pendências que bloqueiam `done` de T33 completo (atualização da lista do primeiro passo)

- Caso de chamada VIRTUAL (vtable) ainda não resolvido — nem `CSOUND_IF_SL::Stop` nem nenhuma outra
  função com despacho virtual foi splicada de verdade.
- Caso de chamada a função de libc via PLT (dynamic linking) não resolvido — só stubado.
- Nenhuma fatia jogável real migrada ainda (duas funções puntuais, dois call sites, sem integração
  com T32 nem com o APK).
- `StopAll` (`0xba700`) e os outros 2 call sites conhecidos de `GetSLFormat` continuam sem splice.
