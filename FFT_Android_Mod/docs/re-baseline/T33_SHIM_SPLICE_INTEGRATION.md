# T33 (4o passo) — evidência: mecanismo de splicing ligado ao shim real de T32

Ver plano em [`T33_SHIM_SPLICE_INTEGRATION_PRD.md`](T33_SHIM_SPLICE_INTEGRATION_PRD.md).

## O que foi feito

- `native/jni/splice_runtime.c`/`.h`: mecanismo genérico — `fft_splice_patch_bl`
  (mprotect RW → escreve `bl` ARM → `__builtin___clear_cache` →
  mprotect de volta a RX), `fft_splice_bytes_match_expected_bl`
  (guarda: nunca patcha sem confirmar os bytes atuais) e
  `fft_splice_resolve_image_base` (base de carregamento real via
  `dladdr`).
- `native/jni/splice_t33_getslformat.c`/`.h`: instalador do alvo
  `GetSLFormat` (T33 passo 1) — trampolim ARM de 2 instruções
  (`mov r0, r1; b t33_getslformat_replacement`) pra corrigir o
  registrador do argumento (quirk real do call site, já documentado
  em T33 passo 1), reaproveitando `t33_getslformat_replacement.c`
  por inclusão direta no build, não copiado.
- `native/jni/gl2jni_shim.c`: chama a instalação no fim de
  `fft_shim_resolve_original()`, só se
  `FFT_SPLICE_ENABLE_T33_GETSLFORMAT` estiver definida e não for
  `"0"`/vazia — desligado por padrão, shim continua 100% delegado.
- `native/CMakeLists.txt`: novos fontes adicionados ao alvo
  `gl2jni_shim`; `-marm` forçado em `splice_t33_getslformat.c` e
  `t33_getslformat_replacement.c` **só pra `armeabi-v7a`** (achado
  abaixo); novo alvo host-only `splice_runtime_host` pra testar o
  mecanismo genérico sem precisar linkar o resto do shim.

## Achado corrigido antes de fechar a fatia: ARM vs. Thumb

O NDK compila `armeabi-v7a` em Thumb-2 por padrão. O call site real
que será patchado (`0xbbf04`, na `.so` original) é ARM clássico —
confirmado pela própria aritmética do `bl` (`0xEB000000 | imm24`) já
validada em T33 passo 1 contra os bytes reais. Um `bl` ARM→Thumb sem
troca de modo (sem `blx`) corromperia a execução. Descoberto
desmontando o `.so` cross-compilado de verdade (`llvm-objdump`), não
suposto: a 1ª tentativa produziu o trampolim em Thumb (`4608`/`mov`
de 16 bits seguido de um thunk `b.w` gerado pelo linker). Corrigido
forçando `-marm` nos dois fontes envolvidos — redesmontado depois:
agora são ARM puro (`e1a00001`/`mov`, `ea0000xx`/`b`, símbolos em
endereço par). Nota: o `b` de dentro do trampolim pro alvo público
`t33_getslformat_replacement` passa por um veneer PIC padrão do
linker (indireção via GOT) por ser um símbolo global — comportamento
normal de toolchain, não um bug, e não reaproveita a aritmética do
`bl` que está sendo testada (essa só importa no `bl` *externo*,
patchado na `.so` original).

## Testes (`docs/re-tools/test_t34_shim_splice_integration.py`)

Rodados com NDK 26.1.10909125, na venv do projeto:

```
.venv-re-tools/bin/python3 -m unittest discover -s docs/re-tools \
  -p 'test_t34_shim_splice_integration.py' -v
```

7 testes, todos passando (0,5 s):

1. `test_bytes_match_uses_the_same_delta_already_validated_in_t33_step_1`
   — mesma relação (mesmo delta) de `CALL_SITE_ADDR`/`GETSLFORMAT_ADDR`
   de T33 passo 1, aplicada a um buffer `mmap` real no host.
2. `test_patch_bl_writes_exactly_the_expected_word_and_restores_protection`
   — escreve de verdade (mprotect real), confere os 4 bytes exatos.
3. `test_patch_bl_rejects_when_current_bytes_do_not_match_original_target`
   — guarda rejeita e NÃO escreve nada quando os bytes atuais não
   batem com o alvo original alegado.
4. `test_patch_bl_rejects_out_of_range_new_target` — alcance de 24
   bits do `bl` respeitado.
5. `test_resolves_the_real_mapped_base_of_fake_original` — `dladdr`
   de verdade contra `fake_original.so` (de T32), base confere com a
   posição real do símbolo.
6. `test_returns_zero_for_an_address_that_belongs_to_no_loaded_image`
   — endereço inválido não inventa uma base.
7. `test_always_rejects_on_non_arm_host` — portão de arquitetura: em
   x86/x64 (este host), `fft_splice_install_getslformat` sempre
   recusa, nunca tenta interpretar os offsets da `.so` original.

Regressão de T32 (`test_t32_native_build_scaffold.py`): 16/16
continuam passando — os 12 métodos JNI seguem encaminhados
identicamente, símbolos exportados inalterados, cross-compile pras
2 ABIs (`armeabi-v7a`, `x86`) ok.

## 2a fatia: alvo Stop (passo 2 de T33)

- `native/jni/splice_t33_stop.c`/`.h`: instala `CSOUND_IF::Stop`
  (`0xba684`, chamadas externas reais, sem vtable), opt-in via
  `FFT_SPLICE_ENABLE_T33_STOP`. Convenção de registrador padrão
  (sem a excentricidade de `GetSLFormat`) — nenhum trampolim de
  troca de registrador necessário.
- **Não reaproveitado por inclusão direta** de
  `native/splice/t33_stop_replacement.c`: esse arquivo tem 3
  endereços fixos (`GetEnable`/`SL::Stop`/`memset`) assumindo base 0
  (convenção do teste Unicorn de T33 passo 2); adicionar uma segunda
  função pra receber a base por parâmetro quebraria
  `test_t33_stop_splice_poc.py::compile_arm_function`, que exige
  exatamente 1 símbolo de função no `.text` compilado. A lógica foi
  **reescrita** (relativa à base real) em `splice_t33_stop.c` — sem
  nova prova independente da lógica em si (essa já é de T33 passo
  2); testado aqui é só o mecanismo de integração.

## Achado real: as instalações nunca eram chamadas

Ao escrever o teste de regressão específico pra Stop, descobri que
**a 1a fatia (GetSLFormat) nunca chamava `fft_shim_maybe_install_splice()`
de dentro de `fft_shim_resolve_original()`** — função definida,
nunca invocada. Código morto não detectado antes porque o portão de
arquitetura também retorna -1 no host, mascarando a ausência da
chamada. Corrigido chamando os dois instaladores logo depois de
`g_original.resolved = 1`. Confirmado que o novo teste de regressão
(`test_both_splice_installers_run_when_enabled`) falha de verdade
sem a correção (sanity check manual, removendo as chamadas
temporariamente, antes de restaurar e aceitar).

## 3a fatia: alvo Play (passo 3 de T33)

- `native/jni/splice_t33_play.c`/`.h`: instala `CSOUND_IF_SL::Play`
  (`0xbc0a4`, chamada indireta via vtable), opt-in via
  `FFT_SPLICE_ENABLE_T33_PLAY`. Convenção de registrador padrão
  (sem a excentricidade de `GetSLFormat`) — nenhum trampolim de
  troca de registrador necessário.
- **Dois call sites, uma entrada:** `0xBAE40` (deferred) e `0xBAEFC`
  (immediate) são ambos `bl 0xbc0a4` (confirmado contra os bytes
  reais do ELF: `0xeb000497` e `0xeb000468`) e compartilham o mesmo
  layout de pilha ([sp] = caller_arg, [sp,#4] = loop_flag), por
  isso uma única entrada serve pros dois.
- **Nunca metade instalada:** o instalador pré-verifica os dois
  sites com `fft_splice_bytes_match_expected_bl` antes de patchar
  qualquer um; se o segundo patch falhar depois do primeiro, reverte
  o primeiro pro alvo original e retorna -1.
- **Não reaproveitado por inclusão direta** de
  `native/splice/t33_play_replacement.c`: esse arquivo tem 2
  endereços fixos (guard/helper) assumindo base 0 (convenção do
  teste Unicorn de T33 passo 3); adicionar uma segunda função pra
  receber a base por parâmetro quebraria
  `test_t33_play_splice_poc.py::compile_arm_function`, que exige
  exatamente 1 símbolo de função no `.text` compilado. A lógica foi
  **reescrita** (relativa à base real) em `splice_t33_play.c` — sem
  nova prova independente da lógica em si (essa já é de T33 passo
  3); testado aqui é só o mecanismo de integração. A chamada
  indireta (`SetPlayState` via vtable[0]) é dinâmica — nenhum
  endereço fixo a resolver pra ela.

## Testes (atualização desta fatia)

11 testes em `test_t34_shim_splice_integration.py` (os 10 anteriores
+ 1 novo: portão de arquitetura do Play; o teste de subprocesso real
foi estendido pra ligar também `FFT_SPLICE_ENABLE_T33_PLAY` e
conferir `splice: Play` no stderr). Todos passando. Regressão: T32
(16 testes), T33 passo 1 (5), T33 passo 2 (5) e T33 passo 3 PoC
(baseline; testes com NDK pulam sem NDK) inalterados.

**Limite honesto desta fatia:** a sequência de patch dos dois sites
(pré-verificação + rollback) vive dentro do bloco `#if defined(__arm__)`,
então nenhum teste de host a executa — o portão de arquitetura retorna
-1 antes de qualquer patch. A sequência é verificada por revisão de
código + cross-compile ARM (NDK, pendente nesta VM sem NDK) + a prova
Unicorn dos offsets (passo 3).

## Pendências (não feito nesta fatia)

- **Alcance real do `bl` entre a `.so` do shim e a `.so` original
  sob ASLR real** (±32 MB) — não verificado; risco explícito, não
  testável sem dispositivo/emulador real.
- Comportamento em Bionic (libc do Android) — `dladdr`/`mprotect`
  testados aqui contra glibc (host); mesma API POSIX, não
  reverificado em Bionic.
- Só o alvo `GetSLFormat` (passo 1, função pura). Stop/Play (passos
  2-3, com chamadas externas/virtuais) foram ligados nas 2a e 3a
  fatias; restam os demais call sites conhecidos (`GetSLFormat` x2,
  `StopAll`) e a migração por fatias de T33.
- Execução dentro do APK/JVM real num dispositivo físico — mesma
  lacuna já registrada em T32/T33, deferida em lote único por
  `CLAUDE.md`.
- Nenhuma fatia jogável real foi migrada; isto ainda é mecanismo, não
  produto.
