# B01 / #489 — Classificação das 2.126 fontes A32 (código × dado)

Issue: #489 · Ferramenta: `docs/re-tools/b01_source_classification.py` · Testes: `docs/re-tools/test_b01_source_classification.py` · Artefato: `docs/re-results/B01_SOURCE_CLASSIFICATION.json`

ELF fixado: `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`.

## 1. Ponto de partida (já entregue, não duplicado)

`b01_source_section_partition` (#491) retém as **2.126 referências A32** (962 sem função proprietária no inventário e 1.164 com dono sem prova v3). Todas caem em `.text`, mas a seção **não** separa código de dado: toda fonte é "executável" por flag. Esta mudança acrescenta evidência de **fluxo**.

## 2. Evidência usada (estática; sem executar o ELF)

Descida recursiva de arestas diretas A32 a partir de **todas as entradas declaradas de endereço par** (6.321; as 8 entradas Thumb não são modeladas), restrita a `.text`:

| Aresta | Tratamento |
|---|---|
| sequência, `B` condicional (não tomado), `B` imediato (tomado) | seguidas |
| `BL` imediato | alvo seguido; a continuação após o `BL` é uma **suposição de retorno** |
| `BL`/`BLX` condicional não tomado | continuação seguida como caminho real |
| `BLX` | alvo Thumb não seguido; continuação só sob suposição |
| `BX`, `POP/LDM {…,pc}`, `LDR/MOV/ADD pc` incondicionais | encerram o caminho (destino não resolvido) |

Duas descidas independentes: **estrita** (sem a suposição de retorno após chamada) e **com suposição de retorno**; a estrita é subconjunto da outra. Só entram no mapa de literais cargas de palavra `ldr rX, [pc, #n]` sem registrador de índice nem atualização do registrador base. O deslocamento imediato zero é válido.

### Revisão das sete cargas indexadas

A classificação anterior usava apenas o deslocamento imediato informado pelo
Capstone. Em `ldr r3, [pc, r3]` esse campo vale zero, mas o endereço de leitura
inclui R3. Ignorar o índice fez o analisador marcar o BL situado oito bytes
após a carga como uma palavra literal. A correção reduziu de 21.668 para
18.808 o número de endereços distintos no mapa de literais. As duas descidas
continuam alcançando os mesmos 107.453 e 472.925 endereços, respectivamente.

O teste `test_indexed_loads_read_got_instead_of_branch_words` começa na carga
original que define o índice, acompanha as leituras no Unicorn e para logo
após a carga indexada. Os endereços abaixo estão em hexadecimal. A tabela
global de endereços (`.got`) usa os bytes do arquivo, sem aplicar relocações.
O teste verifica o endereço lido e não usa o conteúdo do slot como ponteiro.

| Início | LDR indexado | Índice | Slot lido | BL antes em conflito | Caminho no CFG |
|---|---|---|---|---|---|
| 002b36dc | 002b36e4 | R3 | 00346944 | 002b36ec | direto |
| 002b36f0 | 002b36fc | R3 | 00346948 | 002b3704 | supõe retorno |
| 002b7960 | 002b7968 | R2 | 003468c4 | 002b7970 | supõe retorno |
| 002c5340 | 002c5348 | R3 | 00346944 | 002c5350 | direto |
| 002c5380 | 002c5388 | R3 | 00346948 | 002c5390 | direto |
| 002c5434 | 002c543c | R3 | 00346944 | 002c5444 | direto |
| 002c5448 | 002c5454 | R3 | 00346948 | 002c545c | supõe retorno |

Nenhum BL foi executado nesse ensaio. Das 2.126 linhas, apenas essas sete
mudaram de classe. Os 413 casos sem caminho continuam em revisão.

### Ensaio complementar das 34 fontes com proprietário fora do CFG direto

Entre as 413 fontes sem caminho direto, 379 estão em lacunas do inventário
e 34 pertencem a quatro funções. Para estas últimas,
`test_b01_guarded_sources.py` verifica a sequência A32
`CMP Rn, #limite`, `ADDLS PC, PC, Rn, LSL #2` e o desvio da tabela.
Para índice sem sinal até o limite, o slot é o endereço do ADDLS mais
8 + 4 × índice. Acima do limite, o desvio padrão fica em ADDLS + 4.

| Proprietário | ADDLS | Índice | Limite inclusivo | Fontes BL | Hipótese no CFG |
|---|---|---|---:|---:|---|
| 00087700 | 00087af4 | R3 | 7 | 8 | retorno assumido |
| 000bddd8 | 000bde0c | R1 | 5 | 9 | retorno assumido |
| 0024265c | 00242690 | R3 | 4 | 2 | sem retorno assumido |
| 0028c32c | 0028c3c0 | R0 | 5 | 15 | retorno assumido |

O Unicorn executa os 25 índices válidos e dois casos fora da faixa por
tabela (limite + 1 e 0xffffffff). Em ensaios separados, executa cada um dos
34 BL isoladamente e confere destino e LR sem entrar no callee. A análise
recursiva, limitada ao intervalo do proprietário, verifica o percurso da
entrada até a guarda e, separadamente, de cada slot até as fontes.

O JSON mantém as 34 linhas em `unreached_unresolved` na classificação de
arestas diretas. A escolha de um índice no ensaio não prova que o programa
produza esse valor nem que todas as condições do caminho sejam compatíveis.
Nenhum chamador ganhou comprovação de execução no Android.

## 3. Classes (primeira regra que casar)

| Classe | Condição | `needs_review` |
|---|---|---|
| `conflict_code_reach_and_literal_load` | alcançada como código **e** lida como literal | sim |
| `code_reached_direct_cfg` | alcançada na descida estrita | não |
| `code_reached_assuming_call_return` | alcançada só com a suposição de retorno | sim |
| `literal_pool_word` | lida como literal por código alcançado e não alcançada como código | não |
| `unreached_unresolved` | nenhuma das anteriores (dado, código morto ou alcançado só por arestas indiretas/Thumb) | sim |

"Alcançada" é **estrutural, não alcançabilidade em execução**: arestas indiretas, Thumb e retornos reais seguem sem prova. Nenhuma fonte vira "chamada comprovada" e nenhum certificado semântico é emitido.

## 4. Linha da tabela

**Posse só pelo inventário.** `owners`/`inventory_partition` (`inventory_gap` = nenhum intervalo declarado contém a fonte; `inventory_owned` = ao menos um) são calculados dos intervalos do CSV, **não** dos checkpoints v3 de `re-results/`. Esses checkpoints são reescritos a cada lote automático (`re-batches`, a cada 4 horas) e fariam o artefato versionado ficar obsoleto sem que nada estivesse errado. Um teste garante que a ferramenta não lê `docs/re-results` e outro cruza o resultado com a partição da ferramenta anterior (#491): mesmo conjunto de fontes e mesma divisão 962 × 1.164.


`source_addr, target, opcode_hex, mnemonic, owner (mais interno), owners, inventory_partition (`inventory_gap`/`inventory_owned`), classification, proof_type, unknown_edge, witness_entry, witness_pred, literal_load_site, original_elf_sha256, needs_review, runtime_proven=false`. O `opcode_hex` é conferido contra os bytes do ELF na geração.

## 5. Validador (`validate_classification`)

Falha se: SHA do ELF/inventário errado; total de linhas diferente de 2.126 sem `count_revision` justificada; duplicata de `source_addr`; fonte faltando ou extra em relação às candidatas recomputadas; classe desconhecida; campos obrigatórios ausentes; `proof_type`, testemunho ou `needs_review` incoerentes com a classe; qualquer `runtime_proven`/certificado/`B01_done`; contagens ou tabela cruzada inconsistentes.

## 6. Critérios de aceite e testes

| ID | Critério | Teste |
|---|---|---|
| A1 | Descida: arestas, estrita × suposição, literais, Thumb ignorado, limites de `.text` | `DescentSyntheticTests` (A32 sintético: lógica, não o ELF) |
| A2 | Regras de classificação e precedência | `ClassifyRulesTests` |
| A3 | ELF real com 2.126 linhas, 104 diretas, 1.609 sob retorno assumido, 413 sem caminho e zero conflitos. Sete leituras indexadas conferidas no Unicorn | `RealElfTests` |
| A4 | Artefato versionado igual ao regenerado; independente dos checkpoints mutáveis | `test_committed_artifact_matches_regeneration`, `test_report_does_not_depend_on_the_mutable_checkpoints` |
| A5 | Validador aceita o real e rejeita as mutações | `ValidatorNegativeTests` |

## 7. Fora do escopo (backlog)

- Estender os [dez prefixos já comparados com C11](../re-results/B01_SOURCE_PROVENANCE_DIFF.md) além das duas instruções admitidas.
- Arestas indiretas, Thumb→A32, tabelas de salto e retornos via pilha reais; chamadores comprovados por execução (#464).
- O cruzamento da #478 já integra o painel. **B01 continua `in_progress`** até comprovar os vínculos de execução e recursos.

## 8. Donos EHABI das 379 fontes em lacunas do inventário

Ferramenta: `docs/re-tools/b01_gap_exidx_owners.py` · Testes: `docs/re-tools/test_b01_gap_exidx_owners.py` · Artefato: `docs/re-results/B01_GAP_EXIDX_OWNERS.json`

As 379 fontes `unreached_unresolved` da partição `inventory_gap` não têm intervalo no CSV. A ferramenta procura dono em `.ARM.exidx`. Cada entrada abre um intervalo que vai até o próximo início **distinto**; 411 inícios aparecem duas vezes, com uma linha `EXIDX_CANTUNWIND` extra, e prevalece a linha com unwind. Um intervalo só é aceito como dono se não for CANTUNWIND, começar em endereço par de `.text` com `PUSH {..., lr}` e não se sobrepuser a nenhum intervalo do inventário.

| Resultado | Fontes |
|---|---|
| alcançada por arestas diretas a partir de um dono exidx | 2 |
| alcançada supondo retorno de chamadas | 376 |
| região CANTUNWIND de libgcc (`0x2ca6d4..0x2cb9dc`), sem dono | 1 (`0x2ca89c`) |

Todas as fontes caem em 17 intervalos. Os 16 aceitos ficam fora do inventário: `0x88d70`, `0x890ec`, `0x8e634` e 13 intervalos contíguos entre `0x2a3d74` e `0x2ab1f4`. Os três primeiros têm o endereço tomado por `R_ARM_RELATIVE` numa tabela de ponteiros em `.data.rel.ro.local`.

O `ld` funde entradas exidx consecutivas com unwind idêntico, então um intervalo pode conter mais de uma função. Dois inícios ocultos foram achados como `PUSH {r4-fp, lr}` logo após literais, em faixas que nenhum desvio direto alcança. O primeiro é `0x8eb34`, dentro de `0x8e634` e apontado por `R_ARM_RELATIVE` em `0x34318c`. O segundo é `0x2a8718`, dentro de `0x2a7b68` e sem ponteiro relativo. Sem eles, 55 fontes continuavam sem caminho.

Limites: dono EHABI não é símbolo nem prova de chamador. Os 13 intervalos `0x2a…` não têm ponteiro relativo conhecido, e seus chamadores seguem desconhecidos. Thumb, arestas indiretas e retornos reais continuam fora do modelo. O inventário não foi alterado, `runtime_proven` permanece falso e nenhum certificado foi emitido.
