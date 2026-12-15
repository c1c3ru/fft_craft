# FFT Craft — status geral

> Painel gerado automaticamente com dados do ELF, inventário e checkpoints. **Cobertura estrutural não demonstra equivalência semântica.**

**ELF SHA-256:** `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`

## Visão geral

| Indicador | Resultado | Origem / interpretação |
|---|---:|---|
| Funções no inventário | 6,455 | Inventário ARM |
| Checkpoints JSON válidos para este ELF | 3,002 | Status acompanhados |
| Aprovados estruturalmente | 2,986 | Aprovação automática de estrutura, não de comportamento |
| Precisam de revisão | 16 | Status `needs_review` |
| Aprovação estrutural entre checkpoints | **99.5%** | 2,986/3,002, **não** percentual de engenharia reversa completa |
| Checkpoints pendentes de criação | 0 | Não incluem funções cobertas apenas pelo histórico CSV |
| Metas de núcleo em revisão | 11 | De 2,345 checkpoints do núcleo |
| v3: checkpoints / aprovados / revisão | 1,261 / 1,245 / 16 | Subconjunto já analisado pelas regras v3 |
| Equivalência semântica integral registrada | **303** | Certificados revisáveis vinculados ao ELF; microexecuções não são certificados |

O histórico CSV contém **5,952** registros de análise anterior, que podem se sobrepor aos checkpoints. **Não somamos esses conjuntos para criar um percentual global fictício.**

## Fluxo de reconstrução funcional

A prioridade é reconstruir comportamento verificável (estrutura, semântica, C/C++, diferencial), não aumentar certificados.
[Etapas, gates e prioridades](../RECONSTRUCTION_WORKFLOW.md)

## Plano de conclusão da engenharia reversa do app

[Plano e critérios de aceite](../RE_COMPLETION_PLAN.md) · [Fila e evidências versionadas](RE_COMPLETION_TRACKER.json)

**Escopo:** engenharia reversa funcional, C/C++, JNI/Smali, APK/OBB e execução em Android suportado.

**Atividades:** 17 totais; **2 concluídas com evidência**; **3 em andamento**; **0 prontas para iniciar**; **0 bloqueadas**. Dependências pendentes não contam como prontas.

| Etapa | Gate de saída | Concluídas / total |
|---|---|---:|
| F0 — Linha de base e escopo | Inventario e artefatos de referencia versionados, areas descobertas/dados separadas, riscos/alcancabilidade documentados | 0/1 |
| F1 — Contratos de instrucao e CFG | 21 alvos ARM restantes classificados e testados quando seguros; CFG e pendencias estruturais auditados | 2/4 |
| F2 — Reconstrucao semantica de subsistemas | Fluxos nativos relevantes com contratos completos, memoria/calls/branch e traces com limites | 0/4 |
| F3 — Reimplementacao funcional independente | Modulos compilaveis com diferencial original x C/C++ sem divergencias do gate | 0/2 |
| F4 — Integracao APK/Android/OBB | ABI e JNI integrados, APK assinado reproduzivel, instalacao/carregamento em dispositivos suportados | 0/2 |
| F5 — Validacao funcional e regressao | Matriz real Android/OBB com zero divergencias criticas e evidencias de teste | 0/2 |
| F6 — Aceite final e documentacao | Todos fluxos do escopo com disposition validada e nenhuma lacuna funcional relevante | 0/2 |

### Próximas atividades executáveis

- **A03 (P1, em andamento)** — Issue #701 bloqueada por B01 (#489, ainda em andamento); fila needs_review ja classificada ponto a ponto, nada pendente sem causa comprovada. **Aceite:** CFG de blocos com evidencias por endereco, dados inline separados, destinos de salto justificados; fila revisada.
- **A04 (P1, em andamento)** — A04 in_progress: 7/7 destinos têm execução delimitada — dispatcher 0x000b6c58 (512) + getter 0x000b8a18 (32) = 544 casos (run canônica #40750531709, PR #407) e os 5 destinos restantes fechados como unidade até a fronteira, 224 casos (PR #683, workflow PR #690, run #43 verde, A04_UNIT_UNMODELED_TARGETS=0). Autoloop 0x002a1268 classificado (A04.4): B para si mesmo confirmado (TransRotPers, 4 bytes), reachability UNRESOLVED (parcial) — chamador interno TransRotPers3 referencia 3x e ambos os símbolos são GLOBAL exportados, mas nenhum chamador em runtime foi demonstrado; terminação não alegada. 48 BL A32 para 0xb6620 classificados por proveniência de R1 (35 file-io, 11 other, 2 shader; 18 ABI / 21 SP / 7 slot / 2 condicional) e seguem 48/48 unresolved quanto a NUL/limite ≤259 bytes (0/48 com prova, A04.5). Prefixo de 0x002b04f0 (CAPP_INFO::GetRootPath, +0x98) sem máximo demonstrável: Init (372 B) e helper Android_GetSystemPath (296 B) não têm checagem de comprimento entre GetStringUTFChars e strcpy; segundo produtor AppEngine_Bootup sobrescreve +0x98 via seletor 3 (GetExt1OBBPath, string arbitrária, sem gate); segundo callsite dependente do prefixo demonstrado, 0x0027b408 (B ≤ 245), ao lado de 0x0020ca48 (B ≤ 242, testemunho parcial de NUL condicionado ao prefixo); NULL de GetStringUTFChars chega a strcpy sem checagem (único gap de NULL no helper); semântica de 0x718cc desconhecida (decide 0x0027ff14 / 0x00280394). B ≤ 242 segue pré-condição específica da cadeia StorageUtil → JNI → R1 neste jogo, nunca propriedade global do Android; só amostras (APK isolado API 29: getFilesDir 61 bytes, getExternalFilesDir 81 bytes, run #40923703664; matriz 23/29/35 mergeada, PR #462). Contrato + validador de traces mergeados (PRs #471/#473), mas zero traces observacionais do jogo original existem (A04.6, grep exaustivo em 4.274 JSONs); coleta inviável nesta VM e em CI, condicionalmente viável no emulador de Cícero (imagem ARM nativa + jogo original v2.2.0 + OBB + Frida só-leitura); pacote de coleta preparado e leitura (a) de original_strcpy_executed confirmada em 2026-12-13; Passo 0 pendente. Próximos gates: tentativa de trace no emulador dele, ou decisão explícita AC14(d) de fechar a #464 sem ele; #441 fechada por Cícero em 2026-12-13T14:28:03Z (48/48 callsites seguem unresolved quanto a NUL/limite; confirmar se o fechamento foi intencional); decisão schema v2 para o seletor 3. Fronteiras ainda monitoradas pelos gates A04: ELF original 0x000ab674 (fechado como unidade, callee 0x000b6620 não executado), 0x000b45d0 (callee de 0x000b461c, executado só como folha dentro da unidade D4, não como unidade própria), 0x000b461c (fechado como unidade), 0x000b6620 (strcpy, nunca executada com entrada artificial), 0x002b1bb0 (fechado como unidade; fallthrough 0x002b1bb8 classificado), 0x002a1268 (autoloop classificado, reachability parcial). Não marcar done nem incrementar certificados sem prova; 303 certificados intactos, 0 novos. **Aceite:** CFG e contratos por destino com testes diferenciais completos até próximas fronteiras; fluxo do autoloop classificado com evidência de reachability ou lacuna explícita.
- **B01 (P1, em andamento)** — B01 — 15 pares classificados (#478), 2.126 fontes triadas (#489) e sete contratos com decisão unresolved (#494). Confirmar chamadores e layouts, resolver arestas indiretas e vincular as 23 entradas de arquivo do OBB local ao leitor ELF/Smali (#482). **Aceite:** Relatorio de inventario com total unico, cobertura de bytes e origem de cada entrada, sem dupla contagem.

### Próximas dependências não liberadas

- **C01**: aguarda R01, R02.
- **C02**: aguarda R03, R04.
- **I01**: aguarda C01, C02.
- **Q01**: aguarda I02.
- **R01**: aguarda B01.
- **R02**: aguarda B01.
- **R03**: aguarda A03.
- **X01**: aguarda Q02.

**Regra por PR:** mudar estado, ação seguinte, dependências e evidências no JSON; atualizar o relatório técnico; regenerar este painel; exigir CI verde. Somente marcar done com provas e todas as dependências concluídas.
**Gate global:** nenhuma lacuna funcional relevante; fluxos originais comparados à reimplementação, APK/OBB instalado e matriz de testes Android aprovada. Microexecuções e certificados de BX LR não satisfazem esse gate.

## Evidência e testes semânticos

16/16 relatórios estáticos de evidências. **Relatórios não são equivalência semântica certificada.**

Os relatórios abaixo apresentam **efeitos locais testados sob estados sintéticos** e seus limites. Testes passando não significam que a função inteira foi reconstruída:

B01 [#478](B01_OVERLAP_DISPOSITION.json) — 6329 entradas únicas, 15 pares classificados em 21 entradas. A união dos intervalos sobrepostos soma 1748 bytes declarados. Dos 16 endereços na [fila A03](REVIEW_QUEUE.csv), 5 coincidem com essas entradas. A classificação estática não comprova execução nem equivalência.

- [B01: duas chamadas BL originais executadas em Unicorn até retorno BX LR e comparadas ao C++ sob memória sintética; callers completos não certificados](B01_BOUNDED_CALLER_EXECUTION.md)
- [CI auditado: falhas históricas de fixture e Unicorn separadas do HEAD verde; cancelar apenas runs obsoletos de PR](CI_RELIABILITY_2026-10-28.md)
- [Som: slot global do ELF em 0x34615c, relocação e 512 leituras ARM com memória sintética](SEMANTIC_SOUND_GLOBAL_SLOT.md)
- [Corpo comum 0x2b2b7c: cinco instruções ARM e 128 testes diferenciais C com pilha e literal originais](SEMANTIC_SOUND_COMMON_PROLOGUE.md)
- [Corpo comum 0x2b2b7c: desmontagem original A32 e execução limitada antes de efeitos não modelados](SEMANTIC_SOUND_COMMON_BODY_2B2B7C.md)
- [sound_request: reconstrução parcial C do prefixo A32 e 128 comparações ARM/C](SEMANTIC_SOUND_FUNCTIONAL_RECONSTRUCTION.md)
- [SysSE_PlayDef 0x2b2cf8: auditoria estática A32 de 128 bytes; nenhuma instrução executada](SEMANTIC_SOUND_PLAYDEF_ENTRY.md)
- [sound_request: 384 microexecucoes em tres entradas ARM ate destinos de funcao nao executados](SEMANTIC_SOUND_THREE_ENTRY_EXEC.md)
- [A04: 2 BL, 672 bytes auditados e 32 testes do prólogo até antes do callee (run #40757008125); callees não executados](SEMANTIC_A04_BL_BOUNDARIES.md)
- [A04: 128 testes de retorno condicional BXNE em ELF, com zero fallthrough desconhecido executado (run #40753982995)](SEMANTIC_A04_CONDITIONAL.md)
- [A04: dois veneers ARM via GOT/PC com 64 microexecuções e zero alvos indiretos executados (run #40751407523)](SEMANTIC_A04_VENEERS.md)
- [A04: dispatcher e getter originais microexecutados em 544 cenários, com memória controlada (run #40750531709)](SEMANTIC_A04_DISPATCHER.md)
- [A04: sete destinos ARM auditados estaticamente em 672 bytes do ELF original (run #40748750630); 5 destinos fechados como unidade até a fronteira, 224 casos (PRs #683/#690), e dispatcher/getter com 544 cenários (run #40750531709); zero destinos sem execução contratada](SEMANTIC_A04_DESTINATIONS.md)
- [A02 validada no ELF: 11 entradas, 352 microexecuções ARM e 0 destinos externos executados (run #40735782606); A04 investiga sete destinos](SEMANTIC_A02_BRANCHES.md)
- [A01 concluída: 10 rotinas STRB/LDRB/LDR no ELF real, 320 testes diferenciais (run #40730706242); A02 concluída (11 entradas, 352 testes, run #40735782606)](SEMANTIC_A01_MEMORY.md)
- [Issue #388: 34 endereços catalogados; 13 STR/BX LR e 416 testes Unicorn aprovados; 21 restantes com contrato limitado executado (A01: 10 rotinas, 320 testes, run #40730706242; A02: 11 entradas, 352 testes, run #40735782606); 0 certificados novos; 7 destinos externos seguem para A04](SEMANTIC_REMAINING_34.md)
- [Loop ELF 250: 216 candidatos A32, 6.912 microexecuções e 14 checkpoints (run #40713115396); sem novos certificados](SEMANTIC_LOOP_250_FULL.md)
- [Loop semântico A32: 24 funções-folha e 768 microexecuções do ELF (run #40710246666), zero novos certificados](SEMANTIC_LOOP_250.md)
- [Correção de 25 manifestos/250 tarefas e conflito do PR automatizado #362; sem novos certificados](SEMANTIC_PIPELINE_RECOVERY.md)
- [sound_request: destino 0x271314 e tres entradas ARM auditados no ELF original; execucao ainda pendente](SEMANTIC_SOUND_DESTINATION_271314.md)
- [sound_request: dois desvios ARM microexecutados ate destino ainda desconhecido](SEMANTIC_SOUND_TWO_HOP_EXEC.md)
- [Lotes semânticos de 100/200 funções com revisão independente](SEMANTIC_BATCH_SCALING.md)
- [Primeiro lote de cinco contratos BX LR preparados para revisão humana](SEMANTIC_BXLR_REVIEW_BATCH.md)
- [Política de certificação: contrato integral, ELF, revisão independente e CI](SEMANTIC_CERTIFICATION_POLICY.md)
- [Primeiros contratos locais BX LR com retornos ARM/Thumb verificados](SEMANTIC_BXLR_CONTRACT_PILOT.md)
- [Índice do acervo semântico acumulado e vinculado ao mesmo ELF](SEMANTIC_HISTORY_INDEX.md)
- [Candidatas ARM de retorno simples microexecutadas para contratos revisáveis](SEMANTIC_LEAF_BXLR.md)
- [Destinos ARM seguintes de houkoku_okng auditados sem executar ramos desconhecidos](SEMANTIC_HOUKOKU_NEXT_BOUNDARIES.md)
- [Três destinos de SysSE_Play e argumentos pós-GetScale verificados por máquina](SEMANTIC_POST_GETTER_PATHS.md)
- [GetParam/GetScale ARM: 96 microexecuções individuais e via BL original](SEMANTIC_GETPARAM_GETSCALE_MICROEXEC.md)
- [Instruções e destinos de chamada GetParam/GetScale auditados](SEMANTIC_GETPARAM_GETSCALE_AUDIT.md)
- [Próximas leituras globais de som e ícones verificadas até as primeiras chamadas BL](SEMANTIC_NEXT_POINTER_MICROEXEC.md)
- [Inventário dos opcodes ARM reais nos limites de som e ícones](SEMANTIC_NEXT_BOUNDARIES.md)
- [Som até 0x2b2b7c e prólogo de iOS_SetIconPosition até 0x2b8928](SEMANTIC_SOUND_ICON_MICROEXEC.md)
- [Três callees ARM e duas continuações controladas do chamador](SEMANTIC_THREE_CALLEES_EXECUTION.md)
- [BL/BX LR de V2Icon e seleção de três caminhos](SEMANTIC_V2ICON_CALL_FLOW.md)
- [Retorno ARM real e alterações de memória antes da primeira chamada](SEMANTIC_RETURN_CALL_BOUNDARY.md)

## Cobertura semântica e execução paralela

Os números certificados representam **registros formais válidos para este ELF**, não aprovação estrutural. Evidências parciais não certificam equivalência.

Evidências geradas e verificadas nesta execução do pipeline.

| Indicador | Resultado |
|---|---:|
| Entradas do inventário | 6,455 |
| Endereços únicos | 6,329 |
| Certificados semânticos registrados | 303 |
| Cobertura semântica por endereço | 4.79% |
| Cobertura semântica por bytes únicos | 0.07% |
| Registros parciais no ledger | 0 |
| Endereços com evidência parcial no lote de referência | 11 |
| Documentos semânticos históricos do mesmo ELF | 27 |
| Documentos históricos com testes declarados | 13 |
| Candidatas BX LR verificadas, pendentes de revisão | 303 |
| Contratos BX LR preparados para revisão humana (não certificados) | 0 |
| Contratos locais BX LR com retorno ARM/Thumb verificado (revisão pendente) | 303 |
| Execuções ARM/Thumb adicionais dos contratos locais | 9,696 |
| Relatórios estáticos deste lote | 5 |
| Relatórios Unicorn deste lote | 309 |
| Microexecuções Unicorn verificadas neste lote (sem duplicar suítes) | 1,380 |
| Endereços distribuídos aos workers neste lote | 5 |
| Endereços aguardando certificação | 6,026 |

### Próximos contratos ainda não certificados (maiores primeiro)

| Endereço | Função | Bytes | Estado |
|---|---|---:|---|
| `00207e10` | battle() | 17156 | unknown |
| `0011173c` | Wmesputmain() | 16312 | unknown |
| `002c141c` | Main_FrameRender() | 16164 | unknown |
| `0017c27c` | BattleUnitList(unsigned char*, unsigned long*) | 15920 | unknown |
| `000e88c4` | mesputmain() | 15744 | unknown |
| `0016a6a4` | ASHURA_addPrim(MATRIX*) | 15412 | unknown |
| `001aeda0` | ItemMenu() | 13764 | unknown |
| `002bbb74` | Main_FrameMove() | 13272 | unknown |
| `0018aeec` | eItemMenu() | 12580 | unknown |
| `000c5148` | op_attackteam() | 12272 | unknown |
| `00184670` | CardAccess(int) | 11004 | unknown |
| `001506ec` | requireprinf() | 10976 | unknown |
| `00225ac8` | CreateObjectWithTable(short, int, int, _Object*) | 10724 | unknown |
| `0016fc90` | BattleCardAccess(int) | 10448 | unknown |
| `00128ed4` | disp_personalwindow() | 8756 | unknown |

O restante da fila permanece nos manifestos e no `SEMANTIC_COVERAGE.md`. Observações Unicorn limitadas e verificações estáticas não alteram automaticamente certificados.


## Próximas prioridades

### Lacunas semânticas conhecidas

- `0x34615c`: Investigar a inicialização/relocação em tempo de execução do slot de som; o ELF estático não prova seu valor em memória do processo.

Estas prioridades são **curadas no gerador**; quando um limite for resolvido, a descrição deve ser atualizada no mesmo PR de análise.

### Revisão estrutural — fila atual do núcleo

| Endereço | Função | Cobertura | Motivo |
|---|---|---:|---|
| `002c9b11` | __gxx_personality_v0 | 90.21% | coverage_below_95 |
| `0027fe84` | Savedata_Load(unsigned char*, int*) | 94.79% | coverage_below_95 |
| `002b3464` | Boot_Init() | 92.0% | coverage_below_95 |
| `002cb0c0` | __gedf2 | 92.11% | coverage_below_95 |
| `002cb4ac` | __aeabi_ul2f | 82.86% | coverage_below_95 |
| `002cabdc` | __aeabi_ul2d | 75.86% | coverage_below_95 |

## Pull requests recentes

- [PR #760 — RE/#720: chamadores g2d.dat observados (APK diagnóstico, emulador traduzido) e limites exato/insuficiente](https://github.com/c1c3ru/fft_craft/pull/760)
- [PR #759 — RE/#720: capacidade por família de destino de g2d.dat (host/estático; execução pendente)](https://github.com/c1c3ru/fft_craft/pull/759)
- [PR #757 — R01/#702: runtime no AVD do slot 0x34615c (BL 0x2bf008 pendente)](https://github.com/c1c3ru/fft_craft/pull/757)
- [PR #756 — docs(re): ambiente de emulador fft30 e limites (#738 #743 #702)](https://github.com/c1c3ru/fft_craft/pull/756)
- [PR #755 — docs(re): reprodução em emulador de #738/#743 (parcial)](https://github.com/c1c3ru/fft_craft/pull/755)

## Atualização automática e fontes

O workflow `re-batches.yml` regenera este arquivo **depois** de calcular progresso, revisar checkpoints v3 e executar os testes semânticos; publica os resultados no PR automático de checkpoints apenas se o CI passar.
O workflow `re-pipeline.yml` testa a geração em PRs sem publicar as alterações.
- [PROGRESS.md](PROGRESS.md) — dados estruturais do inventário.
- [STRUCTURAL_V3_REPORT.md](STRUCTURAL_V3_REPORT.md) — migração v3.
- [SEMANTIC_EVIDENCE_INDEX.md](SEMANTIC_EVIDENCE_INDEX.md) — evidência estática das pendências.
- [REVIEW_TRIAGE.md](REVIEW_TRIAGE.md) — critérios de priorização.
- [GitHub Actions](https://github.com/c1c3ru/fft_craft/actions) — execução e eventuais falhas de CI.

**Limitação:** o painel não é um contador de reconstrução semântica completa. Uma certificação desse tipo exigiria contratos e testes integrais por função; os registros parciais não constituem tais certificações.


### Produtividade real por lote
[Histórico de novos certificados e dependências](SEMANTIC_VELOCITY.md). Este indicador não certifica contratos e não equivale ao percentual funcional do aplicativo.