# Spec — T33 primeiro passo: prova de splicing binário (implementação)

Baseado em [`T33_SPLICE_POC_PRD.md`](T33_SPLICE_POC_PRD.md). Cada item abaixo é um arquivo, uma ação e
o que fazer nele — sem ambiguidade de decisão deixada pra hora de codar.

## Arquivo 1 — `native/splice/t33_getslformat_replacement.c`

**Ação:** CREATE.

**O que fazer:** reimplementação pura de `GetSLFormat`, com a convenção de chamada REAL confirmada no
PRD (argumento em `r1`, não `r0` — a assinatura C abaixo só existe pra fixar a lógica; a convenção de
registrador real é garantida pelo jeito como o teste chama a função, não por esta assinatura):

```c
int t33_getslformat_replacement(int channelCount) {
    if (channelCount == 1 || channelCount == 2) {
        return 0;
    }
    return -1;
}
```

Sem includes, sem chamadas externas, sem globais — função pura de um único parâmetro inteiro,
compilável standalone. Comentário no topo do arquivo apontando para
`docs/re-baseline/T33_GETSLFORMAT_SPLICE_POC.md` e para o PRD, e deixando explícito que o parâmetro C
`channelCount` é compilado para `r0` (convenção EABI padrão do host de compilação), e que é o TESTE
(não este arquivo) que garante a ponte certa lendo o `.text` compilado e tratando seu primeiro
argumento como indo para onde o `.so` real espera (`r1`) — ver arquivo 3, passo "patch de prólogo".

## Arquivo 2 — `native/splice/t33_getslformat_replacement_faulty.c`

**Ação:** CREATE.

**O que fazer:** cópia do arquivo 1 com exatamente uma mudança deliberada, usada só pelo teste de
fault injection: aceitar `channelCount == 3` como válido também —

```c
int t33_getslformat_replacement_faulty(int channelCount) {
    if (channelCount == 1 || channelCount == 2 || channelCount == 3) {
        return 0;
    }
    return -1;
}
```

## Arquivo 3 — `docs/re-tools/test_t33_getslformat_splice_poc.py`

**Ação:** CREATE.

**O que fazer:**

1. Constantes: `SO` (caminho real do `.so` armeabi), `GETSLFORMAT_ADDR=0xbbc18`,
   `CALL_SITE_ADDR=0xbbf04`, `SCRATCH_ADDR=0x650000`, `NDK_CLANG` (caminho do
   `armv7a-linux-androideabi21-clang` do NDK 26.1.10909125, mesmo usado por `native/build_ndk.sh`).
2. `compile_arm_function(source_path: Path) -> bytes`: roda o `clang` do NDK com
   `-c -O2 -fno-pic -fomit-frame-pointer -mthumb-interwork -o <tmp>.o <source_path>`, abre o `.o`
   resultante com `pyelftools`, localiza a seção `.text` e devolve seus bytes crus. Levanta erro se o
   `.text` tiver mais de uma função/símbolo ou qualquer relocation pendente (a função é pura, não deve
   ter nenhuma — isso é uma checagem de sanidade, não uma hipótese).

   **Ponte de convenção de chamada (r0 do C ↔ r1 do call site real):** como o corpo real espera o
   argumento em `r1` mas o C compilado usa `r0` (convenção padrão), o teste NÃO reescreve o C nem o
   `.o` — em vez disso, antes do `bl` patchado pra `SCRATCH_ADDR`, o próprio call site real (que a
   instrução seguinte já faz, `mov r0, r1`-equivalente não existe) exige um pequeno prólogo de 1
   instrução (`mov r0, r1`) escrito nos primeiros 4 bytes de `SCRATCH_ADDR`, com o corpo compilado
   colado imediatamente depois. Isso é parte explícita do scratch, não do arquivo 1/2 (mantém os
   `.c` como reimplementações "limpas" da função, sem acoplar à posição do registrador do call site
   escolhido).
3. `patch_bl(data: bytearray, at: int, target: int)`: sobrescreve os 4 bytes em `at` (relativo à base
   do `.text`) com a codificação `bl` correta pra `target`, calculando `imm24` a partir da fórmula
   padrão ARM (`target = at + 8 + (imm24 << 2)`); levanta erro se `target`/`at` não permitirem
   alcance de 24 bits (não serve pra qualquer distância, documentado).
4. `run_call_site(so_bytes_override: dict[int, bytes] | None, scratch: MemoryBuffer | None, r1: int) -> int`:
   harness próprio (não reaproveita `differential_harness.run_original`, que não expõe patch de
   bytes — ver PRD) que mapeia as seções ALLOC reais do `.so` (igual ao padrão de
   `differential_harness.py`), aplica `so_bytes_override` (endereço → bytes novos) por cima dos bytes
   reais antes de rodar, mapeia `scratch` se fornecido, define `PC=CALL_SITE_ADDR`,
   `LR=RETURN_SENTINEL`, `r1=r1`, roda via `Uc.emu_start` até `PC==RETURN_SENTINEL` ou erro de memória
   não mapeada (falha explícita, não silenciosa), devolve `r0` final.
5. Testes (`unittest.TestCase`):
   - `test_getslformat_body_reads_r1_not_r0`: baseline sem patch, dois `r1` idênticos mas `r0`
     diferentes entre as duas chamadas, confirma `r0` final igual nos dois casos (a convenção real
     não depende de `r0` de entrada) — fixa a descoberta do PRD como teste, não só como comentário.
   - `test_baseline_matches_known_semantics`: baseline sem patch, `r1 ∈ {-1,0,1,2,3}`, confirma
     `r0 == 0` pra `r1 ∈ {1,2}` e `r0 == -1` pros demais.
   - `test_spliced_call_site_matches_baseline_for_every_tested_value`: compila o arquivo 1,
     monta o scratch (prólogo `mov r0,r1` + corpo), aplica `patch_bl` no byte real do call site,
     roda pros mesmos 5 valores de `r1`, confirma `r0` igual ao baseline em todos.
   - `test_faulty_replacement_diverges_at_the_injected_value`: mesmo processo com o arquivo 2,
     confirma que `r1=3` agora dá `r0==0` (errado) em vez de `-1` — prova que o splice está ativo.
     Confirma também que `r1 ∈ {1,2}` continua correto (a falha é isolada ao valor injetado, não um
     patch quebrado por completo).
   - `test_patch_bl_rejects_out_of_range_target`: `patch_bl` com uma distância fora do alcance de 24
     bits levanta a exceção documentada, não calcula um offset errado silenciosamente.

## Arquivo 4 — `docs/re-baseline/T33_GETSLFORMAT_SPLICE_POC.md`

**Ação:** CREATE. Relatório de evidência no formato já estabelecido pelo projeto (ver
`T26_PSPNETPADREAD_SLICE.md` como referência de estrutura): por quê, achados (convenção de registrador
real, reconciliação do xref do Ghidra), o que foi provado/não provado, pendências. Preencher DEPOIS
dos testes passarem, com números reais (contagem de testes, resultados reais), nunca antes.

## Arquivo 5 — `docs/RE_COMPLETUDE_TASKS.md`

**Ação:** MODIFY. Adicionar uma entrada na seção 7 pro T33 (primeiro passo), mesmo padrão das entradas
de T32/outras fatias — status `in_progress`, nunca `done` (uma função pura, um call site, sem
integração com T32/shim/build real).

## Fora do Spec (explicitamente)

- Não tocar em `native/` (T32) nem em `differential_harness.py`.
- Não tentar outros dos 3 call sites nem outras funções nesta fatia — um call site, uma função, por
  definição de "menor mudança testável" do Reflexion.
- Não escrever `LOOP_STATE.md` como artefato commitado — é um controle de execução desta sessão (ver
  seção de loop engineering), não evidência do projeto; registrar tentativas na resposta final se
  houver retrabalho, não em arquivo novo no repo.
