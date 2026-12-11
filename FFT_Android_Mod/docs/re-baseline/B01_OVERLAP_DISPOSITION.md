# B01 / #478 — Disposição das 15 sobreposições do inventário ARM

Issue: #478 · Ferramenta: `docs/re-tools/b01_overlap_disposition.py` · Testes: `docs/re-tools/test_b01_overlap_disposition.py` · Artefato: `docs/re-results/B01_OVERLAP_DISPOSITION.json`

ELF fixado: `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`.

## 1. O que já existia (não duplicado)

| Entrega anterior | O que prova | O que **não** prova |
|---|---|---|
| `b01_inventory_audit.py` (#477) | 15 pares sobrepostos, 9 grupos co-terminais, aritmética de intervalos declarados | decodificação, fluxo, uso |
| `b01_overlap_elf_evidence.py` (#481) | 21 intervalos A32 decodificam por inteiro; disposição **genérica** `co_terminal_candidate_requires_cfg_review` para todos os pares | a **relação** entre as duas entradas de cada par |
| `b01_recursive_group_paths.py` (#493) | recursão A32 por entrada, 38 fronteiras não resolvidas | classificação por par |

A #478 pede uma classificação real por par (entrada interna, alias, literal pool, tamanho incorreto), um arquivo `B01_OVERLAP_DISPOSITION.json` com validador e a separação entre união declarada e bytes decodificados. Isso é o que esta mudança acrescenta.

## 2. Método (a classificação nunca usa nomes de símbolo)

Para cada par `(first, second)` com `second.start` dentro de `first` e mesmo fim (`co-terminal`), decodifica-se, instrução a instrução em A32, o **prefixo** `[first.start, second.start)` seguindo o caminho a partir de `first.start`:

| Classe | Condição provada pelos bytes |
|---|---|
| `internal_entrypoint_fallthrough` | o prefixo é linha reta (sem transferência incondicional) e cai exatamente em `second.start` |
| `internal_entrypoint_branch_to_start` | o prefixo termina em `B` incondicional direto cujo destino é exatamente `second.start` |
| `internal_entrypoint_branch_into_body` | o prefixo termina em `B` incondicional direto cujo destino está **dentro** de `second`, depois de `second.start` (corpo compartilhado que pula o início da segunda entrada) |
| `unresolved` | qualquer outro caso: instrução não decodificável ou fora de segmento executável, retorno/`BX`/`POP {pc}`/`LDR pc`/`BL` incondicional no prefixo, desvio para trás ou para fora do corpo compartilhado, passo excedido, endereço não alinhado |

Desvios **condicionais** (por exemplo `bxeq lr`) no prefixo não encerram o caminho; ficam registrados em `side_exits`.

Tamanho incorreto no CSV e *literal pool* aparecem como `unresolved` com motivo explícito, nunca como função completa. Aliases de mesmo endereço (126 linhas repetidas) não geram sobreposição e são listados por entrada.

## 3. Contabilidade de bytes (nunca somar intervalos para alegar cobertura)

Por grupo e no total:

| Campo | Significado |
|---|---|
| `declared_sum_bytes` | soma ingênua dos tamanhos, **conta bytes sobrepostos várias vezes**; não é cobertura |
| `declared_union_bytes` | união de intervalos declarados |
| `double_counted_bytes` | `soma − união` |
| `static_decoded_from_entries_bytes` | bytes alcançados por recursão A32 de arestas diretas a partir das entradas declaradas (`b01_recursive_group_paths.walk`); inclui continuações de `BL` assumidas; **não é alcançabilidade em execução** |
| `unreached_declared_bytes` | `união − decodificados a partir das entradas`; pode ser dado, literal pool ou código atingido só por arestas não resolvidas |

## 4. Validador (`validate_disposition`)

Falha com `DispositionError` se: o esquema/estágio estiver errado; o SHA do ELF (global ou por par) divergir do fixado; faltar qualquer um dos 15 pares ou houver duplicata, ou o conjunto de pares divergir do recomputado do inventário; houver classe desconhecida; `unresolved` sem `needs_review`; qualquer par alegar `treated_as_complete_function`, equivalência semântica ou alcançabilidade provadas; as contagens, a contabilidade de bytes ou o hash do inventário forem inconsistentes.

## 5. Critérios de aceite e testes

| ID | Critério | Teste |
|---|---|---|
| A1 | 15/15 pares com disposição derivada do ELF real; tabela esperada por par fixada | `test_real_pairs_match_pinned_classification` |
| A2 | Evidência de bytes de testemunho para pares escolhidos | `test_real_witness_bytes` |
| A3 | Contabilidade de bytes coerente e independente do auditor de inventário | `test_real_byte_accounting` |
| A4 | Artefato versionado igual ao regenerado (determinismo e sincronia com o inventário) | `test_committed_artifact_matches_regeneration` |
| A5 | Validador aceita o real e rejeita: par faltando, duplicado, par extra, par inexistente, SHA global/por par errado, classe desconhecida, `unresolved` sem revisão, alegações proibidas, contagens e bytes inconsistentes | `ValidatorNegativeTests` |
| A6 | Classificador distingue todas as classes e todos os motivos de `unresolved` | `ClassifierSyntheticTests` (fixtures sintéticas: cobrem a lógica, não o ELF) |

## 6. Fora do escopo desta mudança (continua pendente)

- Alcançabilidade em execução, chamadores genuínos e equivalência semântica dos 21 entrypoints (#489, #494).
- Integração ao inventário único B01 e vínculo com A03 (50 checkpoints), mapeamento Smali/JNI e inventário de APK/OBB real: **B01 continua `in_progress`**.
- Nenhum certificado semântico é emitido; o relatório central (`STATUS_GERAL.md`) é regenerado pelo workflow, não por este PR.
