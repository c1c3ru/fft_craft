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

### Tabelas de salto ARM: arestas indiretas limitadas agora resolvidas

`b01_source_classification.descend` reconhece o idioma A32 `CMP Rn, #limite`
(incondicional) seguido imediatamente de `ADD<cc> PC, PC, Rn, LSL #2`
(condicional): os `limite + 1` slots em `ADD + 8 .. ADD + 8 + 4×limite` são
um despacho de `switch` finito e comprovadamente limitado pela comparação
anterior, não um salto indireto arbitrário. Cada slot é decodificado e
seguido como qualquer outra aresta direta já reconhecida — nenhuma regra de
classificação nova foi criada; os alvos entram no mesmo grafo que `B`/`BL`.

A varredura do ELF original encontrou **259 sítios** desse idioma em todo o
`.text` (não só os 4 inicialmente investigados pela issue). O efeito em
cascata — código antes isolado atrás de um `switch` agora alcançável —
reclassificou **380** das 413 fontes antes `unreached_unresolved`: as
**34** originalmente investigadas (quatro funções do inventário, tabela
abaixo) e mais **346** do grupo `inventory_gap`, sem dono declarado.
`unreached_unresolved` cai de 413 para **33** (todas em `inventory_gap`;
`inventory_owned` chega a zero). `code_reached_direct_cfg` sobe de 104 para
106 e `code_reached_assuming_call_return` de 1.609 para 1.987.

`test_b01_guarded_sources.py` mantém a evidência independente (bytes reais
do ELF e microexecução Unicorn) para as quatro tabelas originalmente
investigadas, agora confirmando que produção classifica os 34 BL como
`code_reached_direct_cfg`/`code_reached_assuming_call_return`, não mais
`unreached_unresolved`:

| Proprietário | ADDLS | Índice | Limite inclusivo | Fontes BL | Classe resultante |
|---|---|---|---:|---:|---|
| 00087700 | 00087af4 | R3 | 7 | 8 | retorno assumido |
| 000bddd8 | 000bde0c | R1 | 5 | 9 | retorno assumido |
| 0024265c | 00242690 | R3 | 4 | 2 | direta (sem suposição) |
| 0028c32c | 0028c3c0 | R0 | 5 | 15 | retorno assumido |

O Unicorn executa os 25 índices válidos e dois casos fora da faixa por
tabela (limite + 1 e 0xffffffff) para as quatro tabelas acima, e cada um dos
34 BL isoladamente, conferindo destino e LR sem entrar no callee.
`descend()` chamado só a partir da entrada declarada da função (sem semear
manualmente nenhum slot) já alcança todas as 34 fontes — é o comportamento
de produção, não uma simulação à parte.

Esta é evidência **estrutural**: o guard comprova o limite da tabela, não
que o programa de fato produza cada índice em execução real, nem que as
condições de caminho sejam satisfeitas. Nenhum chamador ganhou comprovação
de execução no Android; `indirect_edges_resolved` continua `false` no JSON
(saltos/chamadas indiretas por registrador fora deste idioma limitado — ex.
`BLX Rn` genérico, interabalho Thumb — seguem sem modelo). O novo campo
`assumptions.bounded_branch_tables_modeled` documenta exatamente o que esta
mudança cobre.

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
| A3 | ELF real com 2.126 linhas, 106 diretas, 1.987 sob retorno assumido, 33 sem caminho e zero conflitos. Sete leituras indexadas e 259 tabelas de salto conferidas no Unicorn | `RealElfTests`, `GuardedSourceTests` (`test_b01_guarded_sources.py`) |
| A4 | Artefato versionado igual ao regenerado; independente dos checkpoints mutáveis | `test_committed_artifact_matches_regeneration`, `test_report_does_not_depend_on_the_mutable_checkpoints` |
| A5 | Validador aceita o real e rejeita as mutações | `ValidatorNegativeTests` |

## 7. Fora do escopo (backlog)

- Estender os [dez prefixos já comparados com C11](../re-results/B01_SOURCE_PROVENANCE_DIFF.md) além das duas instruções admitidas.
- Arestas indiretas em geral (Thumb→A32, `BLX Rn` sem o guard CMP+tabela) e retornos via pilha reais; chamadores comprovados por execução (#464). Tabelas de salto limitadas por `CMP`+`ADD<cc> PC,PC,Rn,LSL#2` **já são resolvidas** (ver seção 2).
- Resolver estaticamente chamada indireta via tabela de ponteiros de função (seção 9) e interabalho Thumb→A32 em geral — ambas já identificadas como causa dos 33 `unreached_unresolved` restantes, nenhuma resolvida nesta rodada.
- O cruzamento da #478 já integra o painel. **B01 continua `in_progress`** até comprovar os vínculos de execução e recursos.

## 9. Triagem dos 33 `unreached_unresolved` restantes

Todos em `inventory_gap` (sem dono no inventário). Nenhum é dado nem código morto por acidente — os três casos têm causa estrutural identificada e comprovada por evidência do ELF, não suposição:

**32 das 33** ficam em três intervalos EHABI externos ao inventário, todos
despachados pela MESMA tabela densa de ponteiros de função em
`.data.rel.ro.local` — não três tabelas separadas, e não as duas que a
triagem original considerava (que agrupava os dois primeiros intervalos
EHABI no mesmo bloco; a fronteira de unwind e os ponteiros relativos
permitem separá-los):

| Início EHABI | Fontes residuais | Slot `R_ARM_RELATIVE` (da tabela de 18 slots) |
|---|---:|---|
| `00088d70` | 4 | `0034315c` (slot 4/18) |
| `000890ec` | 8 | `00343160` (slot 5/18) |
| `0008e634` | 20 | `00343190` (slot 17/18, último) |

**Correção de extensão da tabela (issue #731):** a extensão descrita
anteriormente ("vizinhos ... 0x2f1938") foi obtida por pura adjacência de
slots `R_ARM_RELATIVE`, sem checar a classe do valor — exatamente a
armadilha de proximidade/coincidência que a própria issue #731 avisa.
`docs/re-tools/b01_vtable_group_731.py` (testes:
`test_b01_vtable_group_731.py`; artefato: `B01_VTABLE_GROUP_731.json`)
reconstrói a extensão exigindo que cada slot vizinho tenha valor dentro de
`.text` (`0x71c50`–`0x2ce23c`); o run adjacente que continuava até
`0x2f1938` tem valores em `.rodata`/`.ARM.exidx` (fora de `.text`), logo
não é a mesma tabela. A tabela real tem **18 slots**, `0x34314c`–`0x343190`,
contendo os três slots acima mais os 15 outros apontamentos do mesmo bloco.

Os ponteiros corroboram que esses endereços são referenciados por dados.
Isso não prova um chamador nem resolve o despacho por registrador. A
camada EHABI semeia esses inícios para analisar o fluxo interno;
`B01_SOURCE_CLASSIFICATION.json` ainda mantém as fontes como não alcançadas
pelas entradas do inventário.

**Evidência adicional de referência real (não coincidência):** três slots
`R_ARM_RELATIVE` fora da tabela, em `.data.rel.ro` (seção global, não
`.local`), apontam para dentro dela ou para o slot de 4 bytes imediatamente
anterior (plausível campo `offset-to-top` de cabeçalho Itanium, que vale
`0` em `0x343148`): `0x344920 → 0x343180`, `0x344930 → 0x343148`,
`0x344934 → 0x343164`.

**O que a #731 não prova, e por que não é um gap da ferramenta:** uma
varredura de TODO o `.text` (não só código alcançado) por `ldr rX, [pc,
#n]` cujo literal valha o endereço da tabela ou de qualquer um dos três
slots referenciadores acima encontrou **zero** ocorrências. Isso é
esperado, não uma lacuna: uma chamada virtual C++ genuína lê o ponteiro de
vtable da própria instância do objeto em tempo de execução (`ldr
r,[this]`), nunca de um literal de `.text` — só o carregador, via estas
relocações `R_ARM_RELATIVE`, fixa esse ponteiro. Resolver isso de forma
genérica exigiria análise de pontos-para (points-to) interprocedural
completa ou evidência de runtime, não mais varredura estática de `.text`.

**Correção de identidade da tabela (#731, segunda rodada):** a tabela de
18 slots não é uma vtable C++ não identificada — `.dynsym` tem símbolos
`STT_OBJECT` exportados que a cobrem byte a byte: `floor0_exportbundle`
(28 B, `0x343148`), `floor1_exportbundle` (28 B, `0x343164`) e
`mapping0_exportbundle` (20 B, `0x343180`), os structs de despacho de
backend de `registry.c` do libvorbis real (este binário liga libvorbis
estaticamente para OGG; `CSOUND_LOADER_OGG` fica na mesma vizinhança de
`.dynsym`). As três relocações referenciadoras já documentadas acima
confirmam o encaixe exatamente: `0x344930`/`0x344934` são slots
adjacentes apontando para `floor0_exportbundle`/`floor1_exportbundle`
(o `_floor_P[2]` do libvorbis) e `0x344920` aponta para
`mapping0_exportbundle` (`_mapping_P[1]`); os três slots seguintes
(`0x344924/28/2c`) apontam para `residue0/1/2_exportbundle`
(`_residue_P[3]`, tabela irmã, fora do escopo desta tabela). A varredura
de `.text` foi reexecutada cobrindo também modo Thumb (não só ARM) e um
conjunto maior de valores vigiados (o deslocamento de vptr Itanium
`start+8`, e os próprios valores — não só os endereços — dos três slots
referenciadores): ainda **zero** ocorrências. A pergunta central da #731
não muda — continua sem prova de um site de chamada indireta em `.text`
— mas a tabela deixa de ser "não identificada": é o despacho de
backend floor/mapping do libvorbis, achado por nome via `.dynsym`, não
por suposição.

**1 dos 33** (`002ca89c`, um `B` incondicional) é a 2ª instrução da entrada de tamanho zero `__aeabi_drsub` (`0x2ca898`), logo após `__aeabi_idivmod` (`0x2ca878`–`0x2ca897`) terminar com `bx lr`; `__aeabi_drsub` calcula `b − a` negando o sinal de `r1` e caindo direto (fallthrough incondicional) em `__aeabi_dadd`/`0x2ca8a4`. Nenhum `BL`/`B` já alcançado em `.text` chama `0x2ca898`, então `0x2ca89c` fica sem dono por decorrência direta — a hipótese original era uma chamada `BL`/`BLX` feita a partir de código Thumb (interabalho), a outra categoria que `assumptions.thumb_edges_modeled=false` já declara não modelada.

A issue #730 testou essa hipótese com uma varredura completa (`docs/re-tools/b01_thumb_interworking_730.py`, artefato `docs/re-results/B01_THUMB_INTERWORKING_730.json`): o universo *declarado* de Thumb neste binário — todo símbolo `STT_FUNC` de endereço ímpar em `.dynsym` — são exatamente 9 funções (as mesmas 8 já contadas pelo inventário do projeto, mais o alias de tamanho zero `__cxa_end_cleanup`), todas suporte de runtime C++ (`operator new`/`delete`, `__gxx_personality_v0`, os `__cxa_*` de unwind), não lógica de jogo. Decodificando o intervalo de bytes declarado **inteiro** de cada uma (não só o que uma varredura por CFG alcança), os 52 `BL`/`BLX` encontrados não incluem nenhum alvo em `__aeabi_drsub`/`0x2ca89c`, `__subdf3`/`0x2ca8a0`, `__adddf3`/`0x2ca8a4`, `__muldf3`/`0x2cac50`, nem em nenhum outro ponto da região libgcc sem dono (`0x2ca79c`–`0x2cb9dc`) — todos os 52 alvos vão para código comum de runtime C++. A hipótese de interabalho Thumb fica **refutada para todo o universo Thumb declarado** deste binário; a explicação restante é código genuinamente morto nesta build (divisão reversa de ponto flutuante é um padrão raro de geração de código) ou uma rotina Thumb local sem símbolo em `.dynsym`, invisível a este escopo — a mesma classe epistêmica de antes, só que agora com a hipótese alternativa eliminada por evidência, não por suposição. `thumb_edges_modeled` permanece `false`; `0x2ca89c` continua `unreached_unresolved`, sem promoção.

Conclusão (histórico, ver atualização abaixo): os 33 restantes **não indicam um defeito no classificador** — são exatamente as duas classes de aresta que o `assumptions` do próprio relatório já declara como não modeladas (indireta por ponteiro de função e Thumb→A32). Resolvê-las é trabalho novo e maior (análise de ponteiros interprocedural e/ou varredura Thumb completa), não uma correção pontual. B01 permanece `in_progress` por este motivo, entre outros já listados nesta seção.

### 9.1 Reclassificação aplicada (#731, autorizada pelo dono do repositório, PR #815)

A prova da #731 (seção acima) foi independentemente revisada em
[B01.732](../re-results/B01_POINTER_TABLE_EDGES_731_REVIEW_732.md): a
suíte de 33 testes foi reexecutada do zero e os 10 valores centrais
(slots GOT, elementos dos arrays `_mapping_P`/`_floor_P`, endereços dos
três `exportbundle`) foram recomputados byte a byte diretamente dos
bytes do ELF, fora da ferramenta do #731, com resultado idêntico ao
relatório. Com a revisão concluída e a reclassificação explicitamente
autorizada, `b01_source_classification.py` ganhou a classe
`code_reached_indirect_dispatch_proven_731` (`needs_review=true`,
`witness_entry=None` — a prova não vem da descida deste script, por
isso não carrega testemunho de CFG), e um conjunto congelado com os 32
endereços da tabela da seção 9 (não lido de `docs/re-results` em tempo
de execução: o teste `test_report_does_not_depend_on_the_mutable_checkpoints`
exige que o gerador não dependa de nenhum checkpoint mutável). Resultado em
`B01_SOURCE_CLASSIFICATION.json`: `code_reached_direct_cfg` continua 106,
`code_reached_assuming_call_return` continua 1.987,
`code_reached_indirect_dispatch_proven_731` passa a 32 e
`unreached_unresolved` cai de 33 para **1** — só `002ca89c` (#730,
interabalho Thumb→A32 refutado para o universo declarado, mas sem
promoção: ver acima). Como consequência mecânica, os artefatos
dependentes também foram regenerados nesta mesma mudança:
`docs/re-tools/b01_pointer_table_edges_731.py` passou a reconhecer as
duas classes (`unreached_unresolved` e a nova) ao re-varrer os 32
endereços, para continuar idempotente mesmo após o próprio ledger já ter
absorvido seu resultado; e `docs/re-tools/b01_gap_exidx_owners.py`
(seção 8) agora cobre só a 1 fonte residual restante, já que as 32 que
antes analisava como "sem dono no inventário" passaram a ter prova de
alcance documentada alhures. Nenhum dos dois teve sua lógica de prova
alterada — só o conjunto de entrada, que encolheu porque uma dessas
provas foi absorvida pelo ledger central.

## 8. Donos EHABI das fontes residuais em lacunas do inventário

Ferramenta: `docs/re-tools/b01_gap_exidx_owners.py` · Testes: `docs/re-tools/test_b01_gap_exidx_owners.py` · Artefato: `docs/re-results/B01_GAP_EXIDX_OWNERS.json`.

O [snapshot anterior de 379 fontes](https://github.com/c1c3ru/fft_craft/blob/a96437a/FFT_Android_Mod/docs/re-results/B01_GAP_EXIDX_OWNERS.json)
registrava 2 fontes por caminho direto, 376 sob retorno assumido e 1 em
CANTUNWIND. As tabelas de salto limitadas do PR #713 reclassificaram 346
dessas fontes no relatório de origem, deixando 33. O inventário e o ELF
não mudaram nesta correção. O total da camada EHABI agora deriva da
classificação validada, mantendo a checagem dos hashes do inventário e
da classificação e a igualdade exata do conjunto de pares endereço/opcode.

| Resultado atual da camada EHABI | Fontes |
|---|---:|
| alcançada por arestas diretas a partir de um dono exidx | 2 |
| alcançada supondo retorno de chamadas | 30 |
| região CANTUNWIND de libgcc (`0x2ca6d4..0x2cb9dc`), sem dono | 1 (`0x2ca89c`) |

Cada entrada `.ARM.exidx` abre um intervalo até o próximo início
distinto. Nas duplicatas, o unwind válido prevalece sobre CANTUNWIND.
O intervalo só é aceito se começar em endereço par de `.text` com
`PUSH {..., lr}`, tiver unwind e não se sobrepuser ao inventário. O
resíduo atual visita quatro intervalos; três são aceitos (seção 9).
O início oculto `0x8eb34`, corroborado pelo slot `0x34318c`, continua
no relatório. O outro início oculto, `0x2a8718`, permanece documentado
no snapshot histórico, mas não no resíduo atual.

Reprodução a partir de `FFT_Android_Mod`:

```sh
python3 -m unittest discover -s docs/re-tools -p test_b01_gap_exidx_owners.py -v
python3 docs/re-tools/b01_gap_exidx_owners.py --output /tmp/b01-gap-exidx-owners.json
cmp /tmp/b01-gap-exidx-owners.json docs/re-results/B01_GAP_EXIDX_OWNERS.json
python3 docs/re-tools/b01_gap_exidx_owners.py --validate docs/re-results/B01_GAP_EXIDX_OWNERS.json
```

Dono EHABI não é símbolo nem prova de chamador. Thumb e arestas indiretas
genéricas continuam fora do modelo; `runtime_proven` segue falso e nenhum
certificado foi emitido.
