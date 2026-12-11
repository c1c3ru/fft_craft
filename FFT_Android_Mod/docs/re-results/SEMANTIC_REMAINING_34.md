# Issue #388 — próximos 34 endereços ARM, microexecução conservadora

## Origem

O [run #40713115396](https://github.com/c1c3ru/fft_craft/actions/runs/40713115396) auditou 250 tarefas do ELF original e executou 216 candidatos elegíveis em 6.912 cenários, sem falhas. Permanecem 34 funções não modeladas: 33 entradas de 8 bytes e uma de 4 bytes, das quais 15 tiveram candidatos estáticos de escrita. O hash original do ELF é `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`.

## Contrato do novo loop

O arquivo `docs/re-tools/semantic_remaining_34.py` calcula o complemento exato dos endereços registrados no checkpoint de 216 funções contra os 250 manifestos. Classifica e documenta **cada um dos 34 endereços**, incluindo bytes originais, instruções Capstone e motivo da exclusão.

O executor só aceita `STR` A32 incondicional, palavra de 32 bits, endereço pré-indexado com deslocamento positivo, sem writeback, bases e fontes R0–R3 e retorno `BX LR`. Para cada candidato reconhecido, executa **32 estados sintéticos** no Unicorn com limites de memória, sentinelas, rastreamento de escrita, preservação de registradores e CPSR, comparação a referência Python independente e parada antes do retorno externo.

O workflow `re-semantic-real-elf-250.yml` executa classificação, microexecução dos candidatos aprovados, checkpoints por até 8 funções, repetição integral e comparação byte a byte do checkpoint. O resultado completo será publicado no artefato `real-elf-250-static-audit`, nos arquivos `SEMANTIC_REMAINING_34.md` e `semantic-remaining-34-checkpoint.json`, se houver entradas executáveis.

## Estado

**Execução confirmada no ELF real:** o job [Real ELF semantic manifest audit](https://github.com/c1c3ru/fft_craft/actions/runs/40718099438) catalogou **34 entradas**, executou **13 rotinas STR/BX LR** com **416 cenários diferenciais**, em **2 rodadas**. Todas as verificações de escrita, retorno e registradores passaram, e o checkpoint foi reproduzido na segunda execução (`REMAINING_34_FAILED=0`, `REMAINING_34_NEW_CERTIFICATES=0`). Evidências brutas: artifact `real-elf-250-static-audit` ID `12829627339`.

**21 entradas ainda sem modelo de execução**, registradas por endereço e bytes no arquivo `SEMANTIC_REMAINING_34.md` do artefato: dois `STRB/BX LR` (0x000a9404, 0x000b1ad4); sete `LDR/BX LR` com deslocamento maior que o limite original (0x000ad8d0, 0x000ae088, 0x000af110, 0x000af118, 0x000b67b0, 0x000b682c, 0x000b6ac4); um `LDRB/BX LR` (0x000b1acc); nove sequências de operação seguida de salto (0x00072910, 0x00082404, 0x0008240c, 0x000a94bc, 0x000b4700, 0x000b6c68, 0x000b6cd0, 0x000b6ee0, 0x000b6ee8); um `LDR` seguido de salto externo (0x000b6f80); e um salto para o próprio endereço (0x002a1268). Não executar o salto infinito como função-folha.

A cobertura **local** do lote tornou-se 229/250 entradas com microexecuções (216 anteriores + 13 novas), sem novos certificados. Próximo loop: ampliar contratos byte (`STRB/LDRB`) e leitura controlada de deslocamentos maiores, depois tratar prefixos até **antes** dos destinos de salto, com modelos independentes.

Os certificados semânticos (303) não são alterados. Persistem limitações de estados sintéticos, aliasing real, efeitos externos e reconstrução de funções complexas.

## Catálogo dos 21 endereços restantes — fechamento L01 da issue #388`.

**O que a seção substitui ou acrescenta:**

- **Acrescenta** a seção da parte B, na íntegra. É conteúdo novo; nenhuma
  linha existente é apagada, reescrita ou reordenada.
- **Não apaga evidência existente.** Em particular, a frase da seção
  `## Estado` — "**21 entradas ainda sem modelo de execução**, registradas
  por endereço e bytes no arquivo `SEMANTIC_REMAINING_34.md` do artefato" —
  **é preservada como registro histórico** do estado no run #40718099438
  (13 STR executados, 21 restantes). Ela fica desatualizada em substância
  após A01/A02, e a seção nova a sucede: os 21 passam a ter catálogo
  byte a byte + execução limitada registrada. A correção dessa frase
  desatualizada no painel pertence ao `STATUS_GERAL.md` (frente 2 da
  L01.5; divergência 2 da L01.1 §5), não a uma edição destrutiva deste
  arquivo.
- **Não altera** `SEMANTIC_A01_MEMORY.md`, `SEMANTIC_A02_BRANCHES.md`,
  `SEMANTIC_LOOP_250_FULL.md`, checkpoints, `semantic-certificates.json`
  nem os 303 certificados existentes.

## B. Seção proposta (colar na íntegra, ao final do arquivo)

---

## Catálogo dos 21 endereços restantes — fechamento L01 da issue #388

> **Origem desta seção (L01.5).** Reconciliação L01.1 (21/21 com evidência
> A01/A02 nominal; 11/21 com verificação byte a byte) + catálogo de bytes
> L01.2 (Grupo M 10/10, lido do ELF versionado com SHA conferido).
> ELF de referência: SHA-256
> `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`
> (`FFT_Android_Mod/src/lib/armeabi/libgl2jni.so`, 4.463.112 bytes, main
> `273e148`). **0 certificados semânticos novos** nesta seção e em toda a
> L01 — correto por AC2/AC9 da spec L01-issue-388.

### B.1 Estado dos 21 (resumo)

| Grupo | Qtd. | Status | Evidência de execução limitada |
|---|---|---|---|
| M — memória byte/palavra com `BX LR` | 10 | `executado-limitado` (A01) | Run #40730706242, commit `a6a2670d`, PR #394, artifact `real-elf-250-static-audit` ID 12833619024 — 320 cenários (10 × 32: 8 seeds × 4 estados NZCV), `A01_FAILED=0`, `A01_NEW_CERTIFICATES=0`, checkpoint idêntico na reexecução |
| B — prefixos operação+salto e LDR+salto | 10 | `prefixo-apenas` (A02) | Run #40735782606, commit `bb5230f8`, PR #398 — 352 cenários (11 × 32, incluindo S1), `A02_BRANCH_TARGETS_EXECUTED=0`, `A02_FAILED=0`, `A02_NEW_CERTIFICATES=0`, checkpoint idêntico |
| S — auto-loop (1 passo) | 1 | `prefixo-apenas`, 1 passo (A02) | Mesmo run A02; somente uma instrução executada com limite no Unicorn — prova o salto local, **não** a terminação nem o comportamento completo |
| **Total** | **21** | **21/21 com contrato limitado ou bloqueio justificado** | **0 certificados novos** |

Linha de base (runs anteriores, sem alteração): lote 250, run #40713115396
(216 elegíveis, 6.912 cenários); 13 rotinas `STR/BX LR`, run #40718099438
(416 cenários diferenciais, 2 rodadas, `REMAINING_34_FAILED=0`,
`REMAINING_34_NEW_CERTIFICATES=0`, artifact ID 12829627339).
Correlação verificada (spec L01 §5.4): as 15 ocorrências candidatas de
escrita da issue correspondem aos 13 `STR/BX LR` + 2 `STRB` (M1, M2).
Nenhuma escrita adicional foi alegada.

### B.2 Grupo M — memória byte/palavra com `BX LR` (10 endereços, A01)

Fonte dos bytes: L01.2 — leitura do ELF versionado (SHA conferido antes do
uso), mapeamento vaddr → offset via `read_function` de
`semantic_evidence.py` (segmento `PT_LOAD` executável, `p_vaddr=0x0`, logo
vaddr == offset de arquivo), desmontagem Capstone A32 e validação pelo
`decode()` literal de `semantic_a01_memory_21.py` (contrato A01: AL,
imediato positivo pré-indexado, sem writeback, base R0, offset ≤ `0x600`):
10/10 aceitos (`CATALOG_OK=10/10`: 2× `strb_r1`, 1× `ldrb_r0`,
7× `ldr_large_r0`). Segunda palavra sempre `0xe12fff1e` (`BX LR`).
O relatório `SEMANTIC_A01_MEMORY.md` não continha nenhum dos 10 `raw_hex`
(nem sequer a string `raw_hex`) — esta tabela fecha essa lacuna.

| ID | Endereço | raw_hex (8 bytes) | Desmontagem Capstone A32 | Operação A01 | imm | Fonte |
|---|---|---|---|---|---|---|
| M1 | `0x000a9404` | `4010c0e51eff2fe1` | `strb r1, [r0, #0x40]`; `bx lr` | `strb_r1` | **64** (`0x40`) | L01.2 (ELF, SHA conferido) + A01 run #40730706242 / PR #394 |
| M2 | `0x000b1ad4` | `0410c0e51eff2fe1` | `strb r1, [r0, #4]`; `bx lr` | `strb_r1` | **4** (`0x04`) | L01.2 + A01 run #40730706242 / PR #394 |
| M3 | `0x000b1acc` | `0400d0e51eff2fe1` | `ldrb r0, [r0, #4]`; `bx lr` | `ldrb_r0` | **4** (`0x04`) | L01.2 + A01 run #40730706242 / PR #394; imediato `#4` já citado no relatório A01 |
| M4 | `0x000ad8d0` | `540090e51eff2fe1` | `ldr r0, [r0, #0x54]`; `bx lr` | `ldr_large_r0` | **84** (`0x54`) | L01.2 + A01 run #40730706242 / PR #394 |
| M5 | `0x000ae088` | `680090e51eff2fe1` | `ldr r0, [r0, #0x68]`; `bx lr` | `ldr_large_r0` | **104** (`0x68`) | L01.2 + A01 run #40730706242 / PR #394 |
| M6 | `0x000af110` | `840590e51eff2fe1` | `ldr r0, [r0, #0x584]`; `bx lr` | `ldr_large_r0` | **1412** (`0x584`) | L01.2 + A01 run #40730706242 / PR #394 |
| M7 | `0x000af118` | `880590e51eff2fe1` | `ldr r0, [r0, #0x588]`; `bx lr` | `ldr_large_r0` | **1416** (`0x588`) | L01.2 + A01 run #40730706242 / PR #394 |
| M8 | `0x000b67b0` | `080190e51eff2fe1` | `ldr r0, [r0, #0x108]`; `bx lr` | `ldr_large_r0` | **264** (`0x108`) | L01.2 + A01 run #40730706242 / PR #394 |
| M9 | `0x000b682c` | `040190e51eff2fe1` | `ldr r0, [r0, #0x104]`; `bx lr` | `ldr_large_r0` | **260** (`0x104`) | L01.2 + A01 run #40730706242 / PR #394 |
| M10 | `0x000b6ac4` | `280190e51eff2fe1` | `ldr r0, [r0, #0x128]`; `bx lr` | `ldr_large_r0` | **296** (`0x128`) | L01.2 + A01 run #40730706242 / PR #394 |

Nomes estruturais (JSONs per-address, sem alegação semântica): M2
`CEGL_PACKET::SetDefaultBlendMode(unsigned char)`, M3
`CEGL_PACKET::GetDefaultBlendMode()`, M5
`CEGL2_SPRITE::GetMultiTextureHandle()`; M1, M4, M6, M7, M8, M9, M10 sem
JSON per-address. Observação de consistência (não prova): M2 (`STRB`,
setter) e M3 (`LDRB`, getter) formam o par `Set/GetDefaultBlendMode` do
`CEGL_PACKET` no mesmo offset `#4`.

Por que estes 10 eram `unmodeled_not_executed` no `catalog()` do
remaining-34: o `decode_store()` de `semantic_remaining_34.py` só aceita
`STR` palavra (offset ≤ 256 e múltiplo de 4). STRB (bit 22 = 1), LDRB/LDR
(bit 20 = 1, load) e os LDR de offset > 256 (M6 1412, M7 1416, M8 264,
M9 260, M10 296) são rejeitados por esse decodificador estreito — não por
erro nos bytes.

### B.3 Grupo B — prefixos operação+salto e LDR+salto (10 endereços, A02)

Fonte dos bytes: tabela `EXPECTED` do analisador versionado
`FFT_Android_Mod/docs/re-tools/semantic_a02_branch_11.py` (L01.1 §2.2).
Critério A02: verificar o primeiro opcode e o salto direto, **sem executar
qualquer instrução do destino** (`A02_BRANCH_TARGETS_EXECUTED=0`).
Os imediatos `MOV R2,#0..3` de B6–B9 são atribuídos por endereço por essa
tabela (L01.1 §3d), resolvendo a pergunta aberta 2 da spec L01 §14:
`0x000b6c68` → `#0`, `0x000b6cd0` → `#1`, `0x000b6ee0` → `#2`,
`0x000b6ee8` → `#3`.

| ID | Endereço | raw_hex (8 bytes) | Primeiro efeito | Destino do salto (**não executado**) | Fonte |
|---|---|---|---|---|---|
| B1 | `0x00072910` | `0200a0e1a5fc08ea` | `MOV R0,R2` | `0x002b1bb0` | Tabela `EXPECTED` (`semantic_a02_branch_11.py`) + A02 run #40735782606 / PR #398 |
| B2 | `0x00082404` | `920100e036bcffea` | `MUL R0,R2,R1` | `0x000714e8` | Tabela `EXPECTED` + A02 run #40735782606 / PR #398 |
| B3 | `0x0008240c` | `0100a0e131bcffea` | `MOV R0,R1` | `0x000714dc` | Tabela `EXPECTED` + A02 run #40735782606 / PR #398 |
| B4 | `0x000a94bc` | `1c0080e26b0800ea` | `ADD R0,R0,#28` | `0x000ab674` | Tabela `EXPECTED` + A02 run #40735782606 / PR #398 |
| B5 | `0x000b4700` | `0010a0e3c4ffffea` | `MOV R1,#0` | `0x000b461c` | Tabela `EXPECTED` + A02 run #40735782606 / PR #398 |
| B6 | `0x000b6c68` | `0020a0e3f9ffffea` | `MOV R2,#0` | `0x000b6c58` (compartilhado) | Tabela `EXPECTED` + A02 run #40735782606 / PR #398 |
| B7 | `0x000b6cd0` | `0120a0e3dfffffea` | `MOV R2,#1` | `0x000b6c58` (compartilhado) | Tabela `EXPECTED` + A02 run #40735782606 / PR #398 |
| B8 | `0x000b6ee0` | `0220a0e35bffffea` | `MOV R2,#2` | `0x000b6c58` (compartilhado) | Tabela `EXPECTED` + A02 run #40735782606 / PR #398 |
| B9 | `0x000b6ee8` | `0320a0e359ffffea` | `MOV R2,#3` | `0x000b6c58` (compartilhado) | Tabela `EXPECTED` + A02 run #40735782606 / PR #398 |
| B10 | `0x000b6f80` | `000090e5a30600ea` | `LDR R0,[R0]` | `0x000b8a18` | Tabela `EXPECTED` + A02 run #40735782606 / PR #398 |

A prova do primeiro salto **não cobre o dispatcher** `0x000b6c58`, que
recebe o estado de quatro entradas com valores diferentes de R2 (B6–B9).
B10: endereço mapeado e valores sintéticos controlados; **não assumir
ponteiro real do jogo**.

### B.4 Grupo S — auto-loop (1 endereço, A02)

| ID | Endereço | raw_hex (4 bytes) | Padrão | Fonte |
|---|---|---|---|---|
| S1 | `0x002a1268` | `feffffea` | `B` para si mesmo, 1 passo apenas | Tabela `EXPECTED` (`semantic_a02_branch_11.py`) + A02 run #40735782606 / PR #398 |

S1 é a única entrada de 4 bytes entre os 34 (as outras 33 têm 8 bytes):
a tabela `EXPECTED` lista `0x002a1268` com raw `feffffea` (4 bytes)
enquanto as outras 10 entradas A02 têm 8 bytes, e o `decode()` do
analisador exige `len(raw)==4` para o `self_branch` (L01.1 §3c — hipótese
da spec L01 §5.3 confirmada por evidência de bytes). Reachability,
função e contexto do loop **desconhecidos**; nunca executar de forma
ilimitada nem como função-folha (restrição R2 da spec L01).

### B.5 Handoff A04 — herança dos 21 (não parte da L01)

7 destinos externos únicos, **não executados** pela L01/A02:

| Destino | Origem (prefixo) | Status |
|---|---|---|
| `0x002b1bb0` | B1 | Sem execução contratada |
| `0x000714e8` | B2 | Sem execução contratada |
| `0x000714dc` | B3 | Sem execução contratada |
| `0x000ab674` | B4 | Sem execução contratada; fronteira monitorada pelo gate A04 |
| `0x000b461c` | B5 | Sem execução contratada; fronteira monitorada pelo gate A04 |
| `0x000b6c58` | B6–B9 (dispatcher compartilhado) | **Prioritário** — parcialmente executado na A04 (ver abaixo) |
| `0x000b8a18` | B10 (getter) | Parcialmente executado na A04 (ver abaixo) |

Progresso parcial da A04 (`in_progress`, comentário 4 da #388): run
#40749838024, **544 execuções diferenciais aprovadas** — 512 caminhos
integrados 4 callers→dispatcher→`BX LR` com indexação `R2+4*R1` + 32
leituras do getter; PC/registradores/memória/NZCV validados com oráculo
independente, 0 divergências, checkpoint idêntico, 0 certificados.
PR #407 em draft até novo CI.

**5 destinos ainda sem execução contratada:** `0x000714dc`, `0x000714e8`,
`0x000ab674`, `0x000b461c`, `0x002b1bb0`.

**Autoloop `0x002a1268`: reachability desconhecida** — exige validação de
CFG e execução segura antes de encerrar a A04 (também registrado no
`next_action` da A04 no tracker).

### B.6 Fechamento L01 — o que foi e o que não foi executado

- **L01.1 Reconciliação — executada.** 21/21 reconciliados nominalmente
  com evidências A01/A02; verificação byte a byte 11/21 na L01.1,
  completada para 21/21 pela L01.2. Nenhum endereço voltou a `pendente`.
- **L01.2 Catálogo de bytes — executado.** Grupo M 10/10 com `raw_hex` +
  imediatos (seção B.2 acima); Grupo B/S 11/11 já verificados na L01.1
  via tabela `EXPECTED` (seções B.3–B.4).
- **L01.3 Grupo M (re-execução) — NÃO executada.** Nenhum endereço sem
  evidência de execução localizada; re-execução desnecessária por L01.1 §8.
- **L01.4 Grupo B+S (re-execução) — NÃO executada.** Mesmo motivo que L01.3.
- **Certificados novos criados: 0.** Os 303 certificados semânticos
  existentes não foram alterados (`semantic-certificates.json` intocado).
- **Checkpoints JSON consolidados (A01/A02/remaining-34):** continuam não
  versionados no repo — só existem como artefato CI
  (`real-elf-250-static-audit`, runs #40730706242 e #40735782606; caminho
  `/tmp/fft-real-250/` na run). Este catálogo é a evidência versionável
  equivalente; o checkpoint consolidado pode ser regenerado por
  `catalog()` + A01 a partir do mesmo SHA.
- **Fechar a #388 não fecha** B01, A04, T06/T12 nem nenhuma fase F0–F6
  (AC9 da spec L01). O fechamento da issue é decisão do Cícero.
