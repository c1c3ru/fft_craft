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

Duas descidas independentes: **estrita** (sem a suposição de retorno após chamada) e **com suposição de retorno**; a estrita é subconjunto da outra. Em cada uma registram-se as palavras lidas por `ldr rX, [pc, #n]` (palavras literais = **dado**).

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
| A3 | ELF real: 2.126 linhas, contagens por classe fixadas e conferidas por um protótipo independente (100 / 1.606 / 7 / 0 / 413); opcodes relidos do ELF; conflitos verificados como `ldr [pc,#n]` reais | `RealElfTests` |
| A4 | Artefato versionado igual ao regenerado; independente dos checkpoints mutáveis | `test_committed_artifact_matches_regeneration`, `test_report_does_not_depend_on_the_mutable_checkpoints` |
| A5 | Validador aceita o real e rejeita as mutações | `ValidatorNegativeTests` |

## 7. Fora do escopo (backlog)

- Passo 3 da issue: prefixos ALU, contratos de memória, reimplementação C/C++ e diferencial original × C/C++ com canários (exige Unicorn + C; é trabalho próprio).
- Arestas indiretas, Thumb→A32, tabelas de salto e retornos via pilha reais; chamadores comprovados por execução (#464).
- Integração ao inventário único B01 (#478) e ao relatório central; **B01 continua `in_progress`**.
