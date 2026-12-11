# T33 — Primeiro passo: prova de splicing binário de um call site real (`GetSLFormat`)

Depende de T32 (feito, primeiro passo) e T08–T10 (parciais). Executado em 2026-12-11.

**Estado: `in_progress` (prova de conceito pontual, não `ready_for_review` nem `done`).** T33 completo
exige migrar fatias jogáveis reais com rastreabilidade e integração ao pipeline de build; esta tarefa
prova só que o mecanismo central — redirecionar, dentro do `.so` original mapeado em memória, uma
chamada interna real pra código compilado a partir de fonte — funciona, pra uma função e um call site.

## 1. Por que este é o próximo passo depois de T32

T32 criou um shim que delega 100% das 12 funções JNI de topo pro `.so` original — nenhuma função
interna foi trocada. `RE_COMPLETUDE_TASKS.md` T33 exige "substituir chamadas e dados gradualmente,
mantendo comparação com o oráculo" — mas nada no projeto até aqui provava que essa substituição é
tecnicamente possível no nível certo: funções internas do motor são chamadas por `bl` direto (PC
relativo), não por despacho dinâmico que o shim de T32 pudesse interceptar. Sem confirmar que dá pra
reescrever esse `bl` pra apontar pra código novo, "migrar por fatia" não tem como ser mais do que
delegação total (o que T32 já faz). Esta tarefa fecha essa lacuna pro caso mais simples possível antes
de tentar algo maior.

## 2. Escolha do alvo e achado de convenção (Reflexion: confirmar antes de assumir)

`CSOUND_IF_SL::GetSLFormat(int)` (`0xbbc18`, 20 B) foi escolhida por ser pura: 0 chamadas externas, 0
branches, sem ponteiros nem vtables — a única complexidade de uma fatia anterior do cluster
`CSOUND_IF` (vtables, ponteiros ARM de 32 bits) não se aplica aqui.

**Achado corrigido antes de escrever qualquer substituição:** desmontagem real dos 20 bytes mostra que
o argumento é lido em `r1`, não em `r0` como uma leitura anterior havia documentado — confirmado por
instrução (`SUB r1,r1,#1` / `CMP r1,#1` / `MVNHI r0,#0` / `MOVLS r0,#0` / `BX LR`), não suposto. Um
teste dedicado (`test_getslformat_body_reads_r1_not_r0`) fixa essa descoberta como asserção, não só
como comentário: chama o call site real duas vezes com o mesmo `r1` e `r0` diferentes e confirma que o
resultado não muda.

## 3. Call sites reais, confirmados por bytes — e uma reconciliação de ferramenta

Varredura palavra-a-palavra de todo `.text` (decodificando `imm24` de toda instrução `B`/`BL`
manualmente — evita o problema de desalinhamento ARM/Thumb que uma desmontagem linear única teria ao
cruzar regiões Thumb, já descrito em T07) encontra exatamente **3** instruções `bl 0xbbc18` reais:
`0xbbf04`, `0xbc6f4`, `0xbc828`. Desmontagem da janela de 16 bytes antes de cada uma confirma o mesmo
padrão nas três: `mov r0,<algo>` / `mov r1,<contador>` / `bl 0xbbc18` / `cmn r0,#1` (checando
`r0==-1` logo depois) — consistente com "fmtCode==-1 é inválido".

`mcp__rea__xrefs` (Ghidra) foi consultado em paralelo e reportou só `0xbbbc8` como referência a
`0xbbc18`. Desmontagem direta desse endereço mostra `mov r1,#0xac00` / `add r1,r1,#0x44` (resultado
`0xac44`) — **sem relação com `0xbbc18`**, um falso positivo do xref do Ghidra (provavelmente uma
heurística de constante), não um 4º call site real. Os 3 call sites usados aqui vêm só da varredura de
bytes + desmontagem manual confirmada; não foi tomada a palavra de uma ferramenta só.

## 4. Mecanismo de splicing

`docs/re-tools/test_t33_getslformat_splice_poc.py` executa, via Unicorn, a instrução `bl` real de
`0xbbf04` (não a função chamadora inteira, desconhecida — ver PRD/Spec pro porquê):

1. **Baseline:** `.so` real sem alteração, `PC=0xbbf04`, `r1=`valor de teste. A `bl` real executa;
   `LR` (que a própria instrução `bl` sobrescreve com o endereço de retorno real) é forçado de volta
   pra uma sentinela imediatamente depois, pra não continuar pra dentro da função chamadora real
   (desconhecida, fora do escopo mapeado). Resultado: `r0` final bate exatamente com a semântica já
   documentada (`0` pra `r1∈{1,2}`, `-1` caso contrário) pros 5 valores testados (`-1,0,1,2,3`).
2. **Splice:** os 4 bytes em `0xbbf04` são sobrescritos (checando que o novo alcance de 24 bits é
   válido, não calculado às cegas) pra um `bl` apontando pra `0x650000`, onde fica um prólogo de 1
   instrução (`mov r0,r1` — ponte de convenção, já que o corpo compilado em C usa `r0` por padrão) +
   os bytes reais de `native/splice/t33_getslformat_replacement.c`, **cross-compilado pra ARM de
   verdade** com o NDK 26.1.10909125 (mesmo clang usado por T32), não testado via host/ctypes como as
   ~30 fatias de P2. `r0` final bate exatamente com o baseline pros mesmos 5 valores.
3. **Fault injection:** `native/splice/t33_getslformat_replacement_faulty.c` (única mudança: aceita
   `channelCount==3` como válido) é compilado e colado no mesmo scratch. O resultado splicado
   **diverge exatamente no valor injetado** (`r1=3` dá `r0==0`, errado, em vez de `-1`) e continua
   correto nos outros 4 valores — prova de que o splice está genuinamente ativo, não um no-op por
   erro de cálculo do offset do `bl` (que faria o resultado "divergir" de forma incontrolável em todo
   lugar, não só no valor deliberadamente quebrado).

**Compilação verificada sem relocations em `.text`** (`compile_arm_function` rejeita explicitamente
qualquer `.o` com `.rel.text` ou mais de 1 símbolo de função — checagem de sanidade, não suposição).

5 testes, todos passando, **0,587 s** (depois de uma correção de performance/colisão de memória — ver
seção 5). Suíte completa de `docs/re-tools` não reexecutada nesta tarefa (impraticável de uma vez, ver
`CLAUDE.md`); nenhum arquivo existente da suíte foi alterado.

## 5. Reflexão registrada (tentativa 1 de até 3, protocolo do `AGENTS.md`)

```text
Alvo: run_call_site() em test_t33_getslformat_splice_poc.py
Tentativa: 1/3
Evidência: UcError UC_ERR_MAP em uc.mem_map(STACK=0x700000, ...) nos 16 casos;
           execução completa levou 2250,5 s antes de falhar.
Hipótese da falha: mapear TODAS as seções ALLOC do .so (~4,46 MB) faz a imagem real
  se estender até perto de 0x700000/0x650000 (os endereços de scratch/pilha escolhidos),
  causando mapeamento duplicado da mesma página -- e mapear página a página o binário
  inteiro é, por si só, muito caro.
Mudança proposta: mapear só a janela de 1 página (0xbb000-0xbbfff) que contém tanto o
  call site quanto GetSLFormat, em vez do .so inteiro.
Validação seguinte: reexecutar a suíte; esperar segundos, não minutos, e todos os testes OK.
Status: confirmado (reexecução: 0,587 s, 5/5 OK).
```

Não foram necessárias uma 2ª ou 3ª tentativa.

## 6. O que isso prova e o que não prova

**Prova:** é possível, dentro do `.so` original mapeado em memória, reescrever os 4 bytes de uma
instrução `bl` real (confirmada por byte scan + desmontagem, não inventada) pra redirecionar a
execução pra código compilado a partir de fonte via NDK — com resultado idêntico ao original pro
domínio testado e uma divergência detectável e isolada quando o código novo tem um bug deliberado.

**NÃO prova:**
- Que isso funciona dentro do APK/dispositivo real — só testado sob Unicorn, como toda fatia de P2.
- Que esse mecanismo escala pra funções com chamadas externas, vtables, estado compartilhado ou
  múltiplos call sites simultâneos — `GetSLFormat` foi escolhida justamente por não ter nada disso.
- Que o patch persiste nos outros 2 call sites (`0xbc6f4`, `0xbc828`) — só um foi usado, de propósito
  (menor mudança testável).
- Nenhuma integração com o shim de T32, com `scripts/build.sh`/`apktool` ou com o APK — o `.so` em
  disco não foi alterado, só uma cópia dos bytes em memória de teste.

## 7. Pendências que bloqueiam `done` de T33 completo

- Escolher e migrar a primeira fatia jogável real (T33 pede "boot/título" como ordem inicial) usando
  este mecanismo pra uma função com efeitos reais, não só aritmética pura.
- Resolver o caso de função com chamadas externas (como terminar a chamada sem sair do escopo
  controlado quando o corpo splicado também precisa chamar de volta pro `.so` original).
- Decidir e implementar como esse patch de bytes se conecta ao shim de T32 (hoje são dois mecanismos
  separados e não integrados) e ao pipeline real de build/empacotamento do APK.
- Aplicar o mesmo patch nos outros 2 call sites conhecidos de `GetSLFormat`, se a função for de fato
  adotada como a primeira "migrada" de verdade (não feito aqui, fora de escopo desta fatia).
