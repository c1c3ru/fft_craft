# CI #468 — Preflight de fila vazia para `re-batches`

Issue: #468 · Workflow: `.github/workflows/re-batches.yml` · Implementação: `docs/re-tools/queue_preflight.py` · Testes: `docs/re-tools/test_queue_preflight.py`

## 1. Problema

`re-batches.yml` roda seis vezes por dia (`schedule`) e instala dependências pesadas e executa a suíte completa antes de saber se existe trabalho. Quando (e somente quando) não houver trabalho comprovado, essas execuções são desperdício de tempo de fila. **A cadência do cron não é reduzida** e a decisão nunca pode depender só do status das tarefas do roadmap.

## 2. Decisão (arquitetura)

Um job barato, `preflight`, só com biblioteca padrão Python, roda antes de `analyze-and-merge`. Ele decide `skip=true` **apenas** se todas as condições abaixo valerem; qualquer dúvida resulta em `skip=false` (**fail open**).

| # | Condição para pular | Evidência exigida |
|---|---|---|
| C1 | Evento é `schedule` | `github.event_name`. `workflow_dispatch` e `push` **nunca** pulam |
| C2 | Medição recalculada da fila é zero em 4 filas | ver §3, recomputada a cada execução a partir dos arquivos |
| C3 | Existe comprovante `QUEUE_EMPTY_PROOF.json` válido | schema, contagens zero e vínculos (§4) |
| C4 | Todos os vínculos do comprovante batem com o estado atual | hashes do ELF, inventário, fila de revisão, certificados, regras estruturais e ferramentas |

O comprovante sozinho **não** decide (C2 é independente). A medição sozinha **não** decide (C3/C4 exigem prova produzida por uma execução completa anterior).

## 3. Filas medidas (mesmos critérios das etapas reais)

| Fila | Definição | Etapa que a consome |
|---|---|---|
| `new_functions` | Linha do inventário com status fora de `CONFIRMED` e sem checkpoint **atual** (mesmo `binary_sha256`, `size`, `pipeline_version==2`, status ≠ `error`); JSON ilegível conta como pendente | `parallel_loop.py` (Analyze next bounded batch) |
| `stale_review_v3` | Checkpoint `needs_review` atual cujo `structural_version`/`structural_fingerprint` difere das regras vigentes | `parallel_loop.py --upgrade-v3` |
| `evidence_pending` | Linha de `REVIEW_QUEUE.csv` sem `semantic-evidence/<addr>.md` contendo o SHA do ELF e `Evidence schema: vN` vigente | `semantic_evidence.py` |
| `semantic_open` | Endereços do inventário cujo certificado semântico não é `certified` (via `semantic_coverage.ledger`) | `semantic_work_queue.py` / `semantic_pilot.py` |

Se qualquer medição lançar exceção (arquivo ausente, certificado obsoleto, CSV inválido, ELF ilegível), o resultado é **executar**.

## 4. Comprovante `QUEUE_EMPTY_PROOF.json`

```json
{
  "schema": 1,
  "kind": "re_batches_queue_empty",
  "bindings": {
    "elf_sha256": "...", "inventory_sha256": "...", "review_queue_sha256": "...",
    "certificates_sha256": "...", "rules_version": 3, "rules_fingerprint": "...",
    "evidence_version": 2, "tools_sha256": "..."
  },
  "counts": {"new_functions": 0, "stale_review_v3": 0, "evidence_pending": 0, "semantic_open": 0}
}
```

- Só é emitido por `queue_preflight.py emit-proof`, ao final de um lote completo, **se e somente se** a medição pós-lote for zero em todas as filas. Caso contrário nenhum arquivo é escrito.
- `rules_fingerprint` replica `structural_v3.fingerprint()`, **inclusive o truncamento em 20 caracteres hex** que os checkpoints gravam em `structural_fingerprint`. Um teste garante a equivalência quando `capstone` está disponível e outro garante o comprimento mesmo sem ele.
- `tools_sha256` cobre os `re-tools/*.py` que não são testes, mais `requirements-arm-re.txt`. Qualquer mudança nas ferramentas invalida o comprovante.
- Não há timestamp, para o arquivo ser determinístico e não gerar diff espúrio.

## 5. Contrato do workflow

- Novo job `preflight` (`contents: read`, sem `pip`). Saídas: `skip`.
- `analyze-and-merge` ganha `needs: preflight` e `if: ${{ !cancelled() && needs.preflight.outputs.skip != 'true' }}`, para executar se o preflight falhar (fail open).
- O passo de decisão tem `continue-on-error: true` e o script **nunca** sai com código ≠ 0 em `decide`.
- Nenhuma etapa do lote é removida, pulada ou afrouxada. Só se acrescenta o passo `emit-proof` antes de "Create checkpoint PR", para o comprovante ser versionado com os resultados.
- Evidência de cada decisão: resumo do job (`GITHUB_STEP_SUMMARY`) e artefato `queue-preflight` (JSON com evento, contagens, razões, `skip`). A contagem de execuções puladas justificadas é obtida contando artefatos/execuções com `skip=true`; **não** há contador versionado, pois isso exigiria commit em execução que deve ser no-op.

## 6. Critérios de aceite e testes

| ID | Critério | Teste |
|---|---|---|
| A1 | Fila vazia + comprovante válido + `schedule` → pular | `test_empty_queue_with_valid_proof_skips_on_schedule` |
| A2 | Fila parcial (cada uma das 4 filas isolada) → executar | `test_each_partial_queue_runs` |
| A3 | Checkpoint obsoleto (regras mudaram, review v3) → executar | `test_stale_checkpoint_after_rules_change_runs` |
| A4 | ELF alterado → executar | `test_changed_elf_runs` |
| A5 | Manifesto/comprovante inválido ou ausente → executar | `test_invalid_or_missing_proof_runs` |
| A6 | `workflow_dispatch` e `push` nunca pulam | `test_manual_and_push_events_never_skip` |
| A7 | Comprovante válido não basta se a medição acusar fila | `test_proof_alone_never_decides` |
| A8 | Erro interno → executar, sem sair com erro | `test_internal_error_fails_open` |
| A9 | `emit-proof` recusa emitir com fila não vazia e emite com fila vazia | `test_emit_proof_*` |
| A10 | Fingerprint idêntico a `structural_v3.fingerprint()` | `test_fingerprint_matches_structural_v3` (skip sem capstone) e `test_fingerprint_is_20_hex_chars_like_stored_checkpoints` |
| A11 | Workflow mantém `workflow_dispatch`, cron e todas as etapas originais | `test_workflow_*` |

## 7. Validação executada (local, com saída observada)

| Verificação | Resultado |
|---|---|
| `test_queue_preflight` com Python da biblioteca padrão (sem capstone) | 30 testes, OK, 1 ignorado (A10, exige capstone) |
| `test_queue_preflight` com `capstone` instalado | 30 testes, OK, 0 ignorados |
| Suíte completa `unittest discover` em `docs/re-tools` | 773 testes (inclui os 30 novos), OK, 8 ignorados, exit 0; executada duas vezes, a segunda ao final com o código definitivo |
| Mutação: 8 defeitos injetados no preflight (pular em evento manual, ignorar filas, ignorar vínculos, aceitar comprovante ausente, transformar erro em skip, emitir comprovante com fila aberta, ignorar checkpoint `error`, hashear testes) | 8/8 detectados; versão restaurada volta a passar |
| `queue_preflight.py decide --event schedule` no repositório real | `SKIP=false`; `new_functions=0`, `stale_review_v3=0`, `evidence_pending=0`, `semantic_open=6026`, `proof_missing`; 0,14 s |
| `queue_preflight.py emit-proof` no repositório real | `PROOF_EMITTED=false`, nenhum arquivo criado |
| YAML do workflow | carrega; jobs `preflight` e `analyze-and-merge`; gatilhos `push`, `workflow_dispatch`, `schedule` |

## 8. Reflexão (AGENTS.md)

```text
Alvo: #468 / rules_fingerprint
Tentativa: 2/3
Evidência: test_fingerprint_matches_structural_v3 (com capstone) -> 64 hex != 20 hex
Hipótese da falha: structural_v3.fingerprint() trunca em [:20]; a primeira versão não truncava
Mudança: truncar em 20 caracteres, igual à origem
Validação: teste A10 passa com capstone; stale_review_v3 real passou de 17 para 0
Status: confirmado
```

Consequência confirmada: sem o truncamento **todo** checkpoint de revisão pareceria obsoleto, e uma medição minha intermediária reportou 17 obsoletos que eram um artefato desse erro. O valor real é 0.

## 9. Limites explícitos (não provado por esta mudança)

- Os testes usam **fixtures sintéticas** para exercitar a lógica de decisão; elas validam o harness, não o ELF real.
- Com o estado atual do repositório o preflight **deve** decidir executar (há checkpoints v3 obsoletos e milhares de endereços sem certificado). Esta mudança não reduz nenhuma execução hoje; ela só passa a poder fazê-lo quando a fila for comprovadamente vazia.
- A emissão do comprovante em CI só será exercitada ponta a ponta quando a fila esvaziar de verdade.
- Não foi executado um lote completo no GitHub Actions a partir desta branch até a abertura do PR; o CI do PR é a evidência dessa parte.
