# B01 / #494 — Retornos via pilha e fronteiras externas dos 9 grupos

Issue: #494 · Ferramentas: `docs/re-tools/b01_stack_discipline.py`, `docs/re-tools/b01_boundary_contracts.py` · Testes: `test_b01_stack_discipline.py`, `test_b01_boundary_contracts.py` · Artefato: `docs/re-results/B01_BOUNDARY_CONTRACTS.json`

ELF fixado: `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`.

## 1. Ponto de partida (não duplicado)

`b01_recursive_group_paths` registrou **38 fronteiras** nos 9 grupos/21 entradas: 28 `POP {…,PC}` (14 instruções únicas), 6 desvios diretos para fora do grupo e 4 chamadas externas (5 arestas únicas). `b01_pop_pc_differential` provou a microssemântica do `POP` em estados controlados e `b01_prologue_external_audit` listou candidatos `PUSH`/`POP` e destinos. Faltava **provar por caminho** que cada retorno devolve o LR original e **classificar** as fronteiras (itens 4 e 5 da issue).

## 2. Análise de disciplina de pilha (`b01_stack_discipline`)

Para uma entrada declarada, segue todas as arestas diretas até o ponto fixo, rastreando de forma simbólica: o deslocamento de `sp`, o conteúdo de cada slot da pilha (`r4_0` = "r4 como na entrada") e quais registradores ainda têm o valor de entrada.

Em cada retorno (`pop {…,pc}`, `ldm sp!,{…,pc}`, `bx lr`, `mov pc, lr`) exige, ao mesmo tempo:

1. o slot do PC (ou `lr`) contém o **LR original** (`lr_0`);
2. `sp` voltou ao valor de entrada;
3. r4–r11 voltaram ao valor de entrada.

Junção de caminhos: registradores inalterados = interseção; slots divergentes são descartados; `sp` diferente é **conflito real** (`unresolved`). Os retornos só são julgados com o estado convergido.

**Suposições declaradas** (`assumptions` no JSON): chamadas a alvos não declarados preservam `sp`, r4–r11 e a pilha; escritas por outros ponteiros não aliasam a pilha; arestas indiretas e Thumb não são seguidas. Operação de pilha não modelada (escrita arbitrária em `sp`, acesso por registrador de índice, operação condicional de pilha) torna o caminho `unresolved`, nunca assumido.

## 3. Fronteiras externas (`b01_boundary_contracts`)

| Classe | Condição |
|---|---|
| `call_to_declared_entry_stack_contract_proven` | `BL` para uma entrada declarada de um grupo analisado, cujos retornos próprios estão **todos provados** e que não faz chamadas: **descarrega** a suposição de que o callee preserva `sp` e r4–r11 |
| `branch_into_group_body_shared_epilogue_proven` | `B` para dentro de outro grupo; para cada entrada de origem, os retornos alcançados no grupo de destino estão provados (epílogo compartilhado) |
| `unresolved` | qualquer outro caso, com o motivo |

Nenhuma classe afirma efeitos de dados do callee, alcançabilidade em execução ou equivalência semântica.

## 4. Resultado no ELF original

- **80 retornos provados de 80, 0 não resolvidos, 0 conflitos de junção** nas 21 entradas: 28 `pop {…,pc}` (14 sítios únicos) e 52 `bx lr` (21 sítios únicos). As contagens coincidem com as do histórico (#478/#489/#494).
- **5 fronteiras únicas / 10 ocorrências**, todas provadas: 3 desvios entre grupos e 2 chamadas.

| Aresta | Tipo | Classe | Evidência |
|---|---|---|---|
| `002cac18 → 002ca990` e `002cac4c → 002ca990` | `B` para o corpo de outro grupo (`…cab50`) | `branch_into_group_body_shared_epilogue_proven` | o quadro na origem (`sp=-12`; slots `r4_0, r5_0, lr_0`) é **idêntico** ao que o prólogo do grupo de destino constrói; 6 retornos no destino provados, partindo de `002cabdc` e de `002cabf0` |
| `002cb4a8 → 002cb4ec` | `B` para o corpo de outro grupo (`…cb538`) | idem | quadro vazio, `sp=0`; 2 retornos provados partindo de `002cb484` e de `002cb48c` |
| `002cb178 → 002cb0d0` e `002cb8b8 → 002cb840` | `BL` para entrada declarada | `call_to_declared_entry_stack_contract_proven` | callee sem chamadas; 3 e 2 retornos provados |

## 5. Validação independente (o modelo estático não é o único juiz)

O modelo estático é cruzado por **execução dos bytes originais no Unicorn**, que não compartilha código com a análise:

- as 21 entradas, 40 execuções cada, com argumentos aleatórios e valores especiais, LR sentinela e canários em r4–r11: **840 de 840** retornam ao LR com `sp` e r4–r11 intactos;
- para cada uma das **10 ocorrências de fronteira**, só as execuções que **de fato atravessaram a aresta** são conferidas, e o teste exige que cada ocorrência seja atravessada ao menos uma vez (sem validação vazia).

Também há testes sintéticos em que a análise **tem** de reprovar: LR sobrescrito por chamada, `sp` desbalanceado, slot errado, registrador salvo não restaurado, registrador alterado antes do `push`, junção com `sp` diferente.

## 6. Critérios de aceite e testes

| ID | Critério | Teste |
|---|---|---|
| A1 | Lógica da análise, incluindo os casos que devem ser recusados | `test_b01_stack_discipline.SyntheticTests` (A32 sintético: lógica, não o ELF) |
| A2 | 80 retornos provados e contagens do histórico; só as arestas conhecidas saem do grupo | `test_b01_stack_discipline.RealElfTests` |
| A3 | Concordância com a emulação dos bytes originais | `test_static_proof_agrees_with_execution_in_unicorn` |
| A4 | Tabela fixada das 5 fronteiras; instruções relidas do ELF; quadro igual ao do grupo de destino | `test_b01_boundary_contracts.RealElfTests` |
| A5 | Cada ocorrência de fronteira confere com a emulação | `test_every_boundary_occurrence_agrees_with_emulation_of_the_original_bytes` |
| A6 | Artefato versionado igual ao regenerado | `test_committed_artifact_matches_regeneration` |
| A7 | Validador rejeita mutações | `ValidatorNegativeTests` |
| A8 | Regras de classificação | `ClassifyBoundarySyntheticTests` |

## 7. Fora do escopo (backlog)

- **Efeitos de dados** dos callees (valores de retorno, memória, flags) e contratos de entrada/saída dos 7 métodos de 12 bytes: continuam sem prova (itens 1–3 da issue).
- Caminhos com chamadas a alvos não declarados (a suposição de preservação continua assumida nesses casos), arestas indiretas, Thumb e alcançabilidade em execução (#464).
- Integração ao inventário único B01 e ao relatório central; **B01 continua `in_progress`**, sem certificado semântico novo.
