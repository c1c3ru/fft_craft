# T33 (4º passo) — PRD: ligar o mecanismo de splicing ao shim real de T32

## 1. Objetivo

Os 3 passos anteriores de T33 provaram o mecanismo de splicing
inteiramente dentro de Unicorn (emulação, endereços escolhidos pelo
teste). Este passo liga o mecanismo ao **processo real** do shim de
T32 (`native/jni/gl2jni_shim.c`), que já faz `dlopen` de verdade na
`.so` original — a diferença central é que, num processo real, a
`.so` original é carregada num endereço de base que o ASLR escolhe
em tempo de execução, não um endereço fixo escolhido pelo teste.

## 2. O que muda de Unicorn pra um processo real

| | Unicorn (passos 1-3) | Processo real (este passo) |
|---|---|---|
| Endereço base da `.so` | escolhido pelo teste | `dladdr()` sobre um símbolo já resolvido (`dli_fbase`) |
| Escrever o `bl` patchado | `uc.mem_write` direto | `mprotect(RW)` na página, escrever, `mprotect` de volta, `__builtin___clear_cache` (cache de instrução ARM é separado da de dados) |
| Garantia de que os bytes atuais são os esperados | não precisa (o teste controla a memória) | **obrigatório**: ler os 4 bytes atuais no call site e confirmar que já codificam o `bl` esperado pro endereço original, ANTES de sobrescrever — nunca patchar “no escuro” |
| Alcance do `bl` (±32 MB, 24 bits) | sempre dentro de alcance (mesma página) | não garantido — a `.so` do shim e a `.so` original podem carregar >32 MB uma da outra sob ASLR real; **não verificado nesta fatia**, registrado como pendência |

## 3. Quirk reaproveitado de T33 passo 1: argumento em `r1`, não `r0`

`t33_getslformat_replacement.c` já documenta que o call site real
(`0xbbf04`) passa o argumento em `r1`, não `r0` (convenção padrão
AAPCS pro 1º parâmetro). No teste Unicorn, o PRÓPRIO HARNESS fazia
essa ponte manualmente antes de chamar a função compilada. Num
processo real, NINGUÉM faz essa ponte — é preciso um trampolim de
verdade. Resolvido aqui com uma função ARM `naked` de 2 instruções
(`mov r0, r1; b t33_getslformat_replacement`) — não reimplementa
nada do jogo, só corrige o registrador antes de cair no C padrão.

## 4. Alvo escolhido: GetSLFormat (passo 1, função pura)

Reaproveitado de propósito o alvo MAIS SIMPLES já provado (zero
chamadas de saída) — isolando esta fatia ao problema específico de
"patchar de verdade, num processo real, com base ASLR" sem somar o
risco dos alvos com chamada externa/virtual (passos 2-3), que ficam
pra uma fatia posterior se esta funcionar.

- `CALL_SITE_OFFSET = 0xbbf04` (`bl 0xbbc18`, dentro de `GetSLFormat`-caller)
- `TARGET_OFFSET = 0xbbc18` (`CSOUND_IF_SL::GetSLFormat`, 20 B)

## 5. Guarda de segurança: nunca patchar sem confirmar os bytes atuais

Antes de qualquer escrita, o instalador:
1. Resolve `base` via `dladdr` sobre um símbolo já resolvido do shim.
2. Lê os 4 bytes em `base + CALL_SITE_OFFSET`.
3. Calcula o `bl` ESPERADO pro endereço original (`base + TARGET_OFFSET`)
   com a mesma aritmética já testada em T33 (`patch_bl`, replicada em C).
4. Se os bytes não baterem bit a bit — aborta a instalação (loga e
   segue delegando 100% pro original, não derruba o jogo) em vez de
   sobrescrever um byte que não é o que se espera.

## 6. Escopo da 1a fatia (GetSLFormat) — o que ficou de fora, de propósito

- Só o alvo `GetSLFormat` (passo 1). Stop (passo 2, seção 8) e
  Play (passo 3, seção 11) ficam pra fatias seguintes, só depois
  de confirmar que o mecanismo básico funciona num processo real.
- Alcance do `bl` entre as duas `.so`s sob ASLR real **não
  verificado** — só a aritmética e a escrita de memória são
  testadas no host.
- Execução dentro do APK/JVM real num dispositivo **não feita**
  (mesma lacuna já registrada em T32/T33 — precisa de
  dispositivo/emulador, deferido em lote único por `CLAUDE.md`).
- Instalação desligada por padrão (`FFT_SPLICE_ENABLE_T33_GETSLFORMAT`
  não definida) — o shim continua 100% delegado, fronteira zero, até
  alguém ligar explicitamente a variável.

## 7. Teste no host (o que PODE ser validado sem dispositivo ARM)

1. **Aritmética + mecânica de memória** (arquitetura-independente):
   `fft_splice_patch_bl` escreve bytes ARM corretos num buffer
   `mmap` no host, usando `mprotect`+`memcpy`+`__builtin___clear_cache`
   de verdade; bytes resultantes comparados byte a byte com os MESMOS
   valores que o `patch_bl()` de Python já produz nos testes
   existentes de T33 passo 1 (mesmo par de endereços) — ancora a
   nova implementação C num resultado já confiado, não reinventa.
2. **Resolução de base via `dladdr`**: testado de verdade contra
   `fake_original.so` (já existe, de T32) — confirma que a técnica
   funciona neste host (glibc); Bionic (Android real) não verificado
   aqui, registrado como suposição não testada.
3. **Guarda de bytes-esperados funciona**: instalar com
   `fake_original.so` como "original" (que NÃO tem os bytes ARM
   reais nesses offsets, por ser x86/x64 host) deve ser REJEITADO
   pela guarda do item 5 — prova que o mecanismo de segurança
   funciona, sem precisar do binário ARM real pra isso.
4. Regressão de T32: os 12 métodos JNI encaminhados continuam
   idênticos com a variável de ambiente desligada (padrão).

## 8. 2a fatia: extensão pro alvo Stop (passo 2 de T33)

Mesmo mecanismo (`fft_splice_patch_bl`/`fft_splice_resolve_image_base`),
aplicado ao segundo alvo já provado por T33 (`CSOUND_IF::Stop`,
`0xba684`, com 3 chamadas externas reais, sem vtable — mais complexo
que `GetSLFormat`, mais simples que `Play`).

- `CALL_SITE_OFFSET = 0x2B2FBC` (`bl 0xba684`, dentro de `musicPlayer_Stop`).
- Convenção de registrador padrão AAPCS (sem a excentricidade de
  `GetSLFormat`) — nenhum trampolim de troca de registrador
  necessário; o `bl` patchado aponta direto pra uma função ARM com
  assinatura `(void*, int32_t)`.
- **Não reaproveitado por inclusão direta** de
  `native/splice/t33_stop_replacement.c` (como foi feito com
  `GetSLFormat`): esse arquivo tem 3 endereços fixos (`GetEnable`,
  `SL::Stop`, `memset`) embutidos como macros, assumindo que a `.so`
  original está mapeada na base 0 — convenção do teste Unicorn de
  T33 passo 2. Num processo real, sob ASLR, precisam ser
  `base_real + offset`. Adicionar uma segunda função a esse arquivo
  pra receber a base por parâmetro quebraria
  `test_t33_stop_splice_poc.py::compile_arm_function`, que exige
  **exatamente 1 símbolo de função** no `.text` compilado (checado
  no próprio teste, já mergeado). Por isso a lógica foi **reescrita**
  (não copiada por referência) em `native/jni/splice_t33_stop.c` —
  sem prova independente nova da lógica em si nesta fatia (essa já é
  de T33 passo 2); o que esta fatia testa é só o mecanismo de
  integração (resolução de base + patch real), igual ao que foi
  feito pra `GetSLFormat`.

## 9. Achado real: as duas chamadas de instalação nunca eram executadas

Ao escrever o teste de regressão específico pra Stop, descobri que
**a instalação de GetSLFormat (1a fatia, já mergeada) nunca era
chamada de dentro de `fft_shim_resolve_original()`** —
`fft_shim_maybe_install_splice()` existia, mas não havia nenhuma
chamada a ela em lugar nenhum do shim. Código morto, não detectado
pelos testes da 1a fatia porque o portão de arquitetura também
retorna -1 no host, mascarando a ausência da chamada (o teste antigo
só confirmava "nunca instala no host", não "tenta instalar quando
ligado"). Corrigido chamando os dois instaladores
(`fft_shim_maybe_install_splice()`/`_stop()`) no fim de
`fft_shim_resolve_original()`, logo depois de
`g_original.resolved = 1`. Validado com um teste de regressão
dedicado que roda um processo filho de verdade e confere, pelo
stderr real, que ambos os instaladores são de fato invocados quando
as variáveis de ambiente estão ligadas, e que NENHUM dos dois loga
nada quando estão desligadas (padrão) — confirmado falhando sem a
correção antes de ser aceito (sanity check manual, não só confiança
no teste em si).

## 10. Escopo da 2a fatia (Stop) — o que ficou de fora

- Só GetSLFormat + Stop (passos 1-2). `Play` (passo 3, vtable)
  — ver seção 11.
- Mesmas pendências da seção 6 (alcance do `bl` sob ASLR real,
  Bionic não reverificado, execução em dispositivo real).

## 11. 3a fatia: extensão pro alvo Play (passo 3 de T33)

Mesmo mecanismo (`fft_splice_patch_bl`/`fft_splice_resolve_image_base`),
aplicado ao terceiro alvo já provado por T33 (`CSOUND_IF_SL::Play`,
`0xbc0a4`, chamada indireta via vtable — o mais complexo dos 3,
porque tem **dois** call sites reais para o mesmo corpo).

- `DEFERRED_CALL_SITE_OFFSET = 0xBAE40` (`bl 0xbc0a4`, passa 1 em
  `[sp,#4]`, adia a reprodução).
- `IMMEDIATE_CALL_SITE_OFFSET = 0xBAEFC` (`bl 0xbc0a4`, passa 0 em
  `[sp,#4]`, permite a chamada indireta).
- Ambos confirmados contra os bytes reais do ELF (`0xeb000497` e
  `0xeb000468`).
- Convenção de registrador padrão AAPCS (sem a excentricidade de
  `GetSLFormat`) — nenhum trampolim de troca de registrador
  necessário; os `bl` patchados apontam direto pra uma função ARM
  com assinatura `(void*, int32_t, int32_t, int32_t, int32_t,
  int32_t)` (this, channel, vol, pan, caller_arg, loop_flag). O
  layout de pilha ([sp] = caller_arg, [sp,#4] = loop_flag) é o
  mesmo nos dois sites, por isso uma única entrada serve pros dois.
- **Não reaproveitado por inclusão direta** de
  `native/splice/t33_play_replacement.c` (como foi feito com
  `GetSLFormat`): esse arquivo tem 2 endereços fixos (guard,
  helper) embutidos como macros, assumindo que a `.so` original
  está mapeada na base 0 — convenção do teste Unicorn de T33
  passo 3. Num processo real, sob ASLR, precisam ser
  `base_real + offset`. Adicionar uma segunda função a esse arquivo
  pra receber a base por parâmetro quebraria
  `test_t33_play_splice_poc.py::compile_arm_function`, que exige
  **exatamente 1 símbolo de função** no `.text` compilado (checado
  no próprio teste, já mergeado). Por isso a lógica foi **reescrita**
  (não copiada por referência) em `native/jni/splice_t33_play.c` —
  sem prova independente nova da lógica em si nesta fatia (essa já é
  de T33 passo 3); o que esta fatia testa é só o mecanismo de
  integração (resolução de base + patch real), igual ao que foi
  feito pra `GetSLFormat` e `Stop`.
- **Nunca metade instalada:** `fft_splice_install_play` pré-verifica
  os dois sites com `fft_splice_bytes_match_expected_bl` antes de
  patchar qualquer um; se o segundo patch falhar depois do primeiro,
  reverte o primeiro pro alvo original e retorna -1. A chamada
  indireta (`SetPlayState` via vtable[0] de `play_itf`) é dinâmica
  — nenhum endereço fixo a resolver pra ela.
- Opt-in via `FFT_SPLICE_ENABLE_T33_PLAY`, instalado por
  `fft_shim_maybe_install_splice_play()` no fim de
  `fft_shim_resolve_original()`, logo depois da de Stop.

## 12. Escopo da 3a fatia (Play) — o que ficou de fora

- Os três alvos provados de T33 (GetSLFormat, Stop, Play) agora
  estão ligados ao shim. Restam os demais call sites conhecidos
  (`GetSLFormat` x2, `StopAll`) e a migração por fatias de T33.
- Mesmas pendências da seção 6 (alcance do `bl` sob ASLR real,
  Bionic não reverificado, execução em dispositivo real).
- Ramos de `Play` fora do escopo da prova do passo 3 (retrigger,
  guard != 0) continuam fora do escopo aqui.
