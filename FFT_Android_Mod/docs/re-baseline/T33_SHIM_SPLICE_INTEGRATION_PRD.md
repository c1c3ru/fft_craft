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

## 6. Escopo desta fatia (o que fica de fora, de propósito)

- Só o alvo `GetSLFormat` (passo 1). Stop/Play (passos 2-3) ficam
  pra uma fatia seguinte, só depois de confirmar que o mecanismo
  básico funciona num processo real.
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
