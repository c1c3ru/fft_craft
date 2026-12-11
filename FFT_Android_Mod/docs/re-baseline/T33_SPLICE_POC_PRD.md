# PRD — T33 primeiro passo: prova de splicing binário de um call site real

## Tarefa

`RE_COMPLETUDE_TASKS.md` T33 ("Migrar o motor por fatias validadas") exige, pra cada fatia, trocar
chamadas/dados reais mantendo comparação com o oráculo. Nenhuma das ~30 fatias de P2 faz isso hoje —
todas comparam a reconstrução contra o original **fora** do binário (host x86 via ctypes). T32
(`native/`) criou um shim que delega 100% das 12 funções JNI de topo pro `.so` original, mas também
não troca nenhuma função internamente.

Este PRD cobre só o próximo passo mínimo e verificável: provar que é possível redirecionar, dentro do
próprio `.so` original mapeado em memória, **uma** chamada interna real (`bl`) para uma função já
pequena e pura, fazendo-a executar código compilado a partir de fonte (cross-compilado pra ARM de
verdade) em vez do corpo original — com evidência de que o redirecionamento está genuinamente ativo
(fault injection), não um no-op.

## Escopo (Reflexion: delimitar o alvo)

- **Alvo:** `GetSLFormat(int)`, endereço `0xbbc18`, 20 bytes, ARM, 0 chamadas externas, 0 branches —
  função pura já documentada no cluster `CSOUND_IF_SL` (ver menção em notas anteriores de T25).
- **Critério de aceitação:** para pelo menos um call site real confirmado por bytes, o `.so` original
  patchado em memória (Unicorn) produz, para `channelCount ∈ {-1, 0, 1, 2, 3}`, o mesmo `r0` que o
  `.so` não patchado; e uma versão deliberadamente quebrada da substituição faz o patchado divergir do
  não patchado em pelo menos um desses valores.
- **Fora de escopo:** qualquer integração com o shim de T32, com `scripts/build.sh`/APK, ou com
  qualquer outra função — isto é só a prova do mecanismo de splicing em si.

## Evidência consultada antes de experimentar (Reflexion: consultar evidências existentes)

1. **Convenção de chamada real, confirmada por bytes, não suposta.** Buscas anteriores (fora deste
   PRD) haviam assumido `GetSLFormat(int)` com o argumento em `r0`. Desmontagem real dos 20 bytes em
   `0xbbc18` (via `capstone`, cross-checada manualmente) mostra: `SUB r1,r1,#1` / `CMP r1,#1` /
   `MVNHI r0,#0` / `MOVLS r0,#0` / `BX LR` — **o argumento lido é `r1`, não `r0`**; `r0` nunca é lido
   pelo corpo. Corrigido aqui antes de escrever qualquer substituição, não depois de um teste falhar.
2. **Call sites reais, não inventados.** Varredura palavra-a-palavra de todo `.text` (ARM `B`/`BL`,
   decodificando `imm24` manualmente — evita o problema de desalinhamento ARM/Thumb que `capstone` em
   modo linear único teria ao cruzar regiões Thumb, já documentado em T07) encontra exatamente 3
   instruções `bl 0xbbc18` reais: `0xbbf04`, `0xbc6f4`, `0xbc828`. Desmontagem da janela de 16 bytes
   antes de cada uma confirma o mesmo padrão nas três: `mov r0,<algo>` / `mov r1,<contador>` /
   `bl 0xbbc18` / `cmn r0,#1` (checando `r0==-1` logo depois) — consistente com "fmtCode==-1 é
   inválido" já registrado em notas anteriores.
3. **Reconciliação de ferramenta (Reflexion: não confiar numa fonte só).** `mcp__rea__xrefs` (Ghidra)
   reportou só `0xbbbc8` como referência a `0xbbc18` — desmontagem direta desse endereço mostra
   `mov r1,#0xac00` / `add r1,r1,#0x44` (resultado `0xac44`), **sem relação alguma** com `0xbbc18`;
   falso positivo do xref do Ghidra (ou de alguma heurística de constante), não um 4º call site real.
   Os 3 call sites usados aqui vêm só da varredura de bytes + desmontagem manual confirmada.
4. **Harness reutilizável existente:** `docs/re-tools/differential_harness.py` (`run_original`) já
   resolve o padrão real-ELF-sob-Unicorn-com-sentinela-de-retorno usado em toda fatia de P2, mas não
   expõe um gancho pra patchar bytes antes de rodar. Em vez de alterar a API pública usada por ~30
   testes existentes sem necessidade, este PoC escreve um harness **próprio**, menor, specific a este
   caso — mesmo padrão (mapear ELF real, sentinela em LR, hooks de memória não mapeada), sem tocar no
   módulo compartilhado.

## Abordagem (menor mudança testável)

Em vez de executar a função chamadora inteira (desconhecida, potencialmente grande e com outras
chamadas), o teste executa só a instrução `bl` real em seu endereço real:

1. **Baseline:** mapear o `.so` real sem alteração; `PC = 0xbbf04` (endereço do 1º call site real);
   `LR = sentinela`; `r1 = channelCount` de teste. Rodar até `PC == sentinela`. Isso executa, de
   verdade, a instrução `bl 0xbbc18` real seguida do corpo real de `GetSLFormat` — não uma reconstrução
   nem uma invocação isolada da função por fora do contexto do call site.
2. **Splice:** mesmo mapeamento, mas o `.so` é copiado e os 4 bytes em `0xbbf04` são sobrescritos com
   um novo `bl` cujo destino é uma região de scratch (`0x650000`) contendo os bytes reais de
   `t33_getslformat_replacement.c` cross-compilado pra ARM de verdade (NDK, não host/ctypes). Mesma
   execução; compara `r0` final contra o baseline.
3. **Fault injection:** recompilar a substituição com uma condição deliberadamente errada (aceitar
   `channelCount==3` como válido), repetir o passo 2, confirmar que agora diverge do baseline em
   `channelCount=3` — prova de que o splice está de fato ativo, não um no-op por erro de cálculo do
   offset do `bl`.

## Arquivos relevantes já existentes (não recriar)

- `docs/re-tools/differential_harness.py` — padrão de referência pro loop de execução (não modificado).
- `src/lib/armeabi/libgl2jni.so` — binário real, intocado em disco; o teste trabalha numa cópia dos
  bytes em memória.
- `native/build_ndk.sh` / `native/CMakeLists.txt` (T32) — já provam que o NDK 26.1.10909125 cross-compila
  pra `armeabi-v7a`; reaproveitado aqui só como referência de toolchain (caminho do `clang`), não como
  dependência de build (este PoC compila um único arquivo isolado, sem CMake, pra manter o escopo
  minúsculo).
