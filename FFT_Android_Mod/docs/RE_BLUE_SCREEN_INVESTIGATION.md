# Tela azul após New Game e na primeira batalha — investigação e pacote de teste LLDB

> **Documento consolidado — investigação + pacote de teste.** Parte A é o relatório de
> investigação de 2026-12-14 (revisão independente: APROVADO COM RESSALVAS, correções
> E1–E11 e R1–R6 aplicadas), com o adendo de 2026-12-18 (§13) sobre os sintomas novos
> em batalha. Parte B é o pacote de teste LLDB de 2026-12-15, com o adendo de batalha
> (§7). Nenhum conteúdo foi inventado além dessas duas fontes; nenhuma causa está
> confirmada — só runtime decide (§7 da Parte A; §3–§4 da Parte B).
>
> **Issue:** #725 — "[Android 13][P1] Validar New Game, abertura e entrada na primeira
> batalha no Xiaomi".
> **ELF analisado:** `FFT_Android_Mod/src/lib/armeabi/libgl2jni.so`, 4.463.112 bytes,
> SHA-256 `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`.
> **Aparelho das observações:** Xiaomi M2101K7BI, Android 13, 2400×1080.
>
> **Nota de atualidade (2026-12-18):** o relatório da Parte A foi escrito em 2026-12-14
> contra a main `061ed1a` (merge da PR #723); a análise continua válida para o ELF
> acima, cujo SHA-256 é o mesmo na main atual `322ad7db`. Depois do relatório, a PR
> #742 adicionou ao decoder o call site `CFILE_DAT::Decode` em `0x2af6c4` (índice 160)
> e o fluxo New Game → Cancel chegou à confirmação do nome Ramza sem tela azul
> (documentado na PR #740 e em `docs/re-baseline/NEW_GAME_BOOT_ANDROID13.md`); essa
> correção posterior **não foi reavaliada** neste documento. A #725 segue aberta até
> a validação da primeira batalha — e os sintomas novos de batalha (S1/S2, §13 da
> Parte A) são um segundo episódio, possivelmente com outra causa.
>
> **Limites:** só investigação — nenhuma mudança de código, nenhum dump, nenhum código
> descompilado além dos trechos curtos de desmontagem citados como evidência, nenhum
> recurso original do jogo. Nenhum OBB baixado; o ELF nunca foi executado.

---

# Parte A — Relatório de investigação


| Campo | Valor |
|---|---|
| Data | 2026-12-14 |
| Repo | `c1c3ru/fft_craft`, main HEAD `061ed1a595a59459ec118308b04da5be1bc8f5c2` (merge PR #723, verificado por `git ls-remote` e `git rev-parse HEAD` no clone raso; merge 2026-12-14T17:23:29Z). Nota de atualidade (revisão independente, 2026-12-14): o HEAD já avançou para `2ef13ee3` (PR #729), mas o ELF é **byte-idêntico** nesse HEAD (mesmo SHA-256) — a análise continua válida para o HEAD atual. |
| ELF | `FFT_Android_Mod/src/lib/armeabi/libgl2jni.so`, 4.463.112 bytes, SHA-256 `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc` (conferido por `sha256sum`; idêntico ao SHA de referência da A04.5) |
| Observação (Cícero, #725 comentário 7708752781, 2026-12-14 14:59:05 -03) | Xiaomi M2101K7BI, Android 13, 2400×1080, APK SHA-256 `c8861bd6b97566151b4bd8e4421e970b90751f699cf7815e6d6b5bec8ca47be7`, PID 365. Abertura → menu → New Game → pergunta do tutorial → Cancel → tela azul. 3 capturas (14:56:09, intermediária, 14:58:40) com cor única RGB (0, 0, 255) no recorte central 1800×960; duração ≥ 2m31s; mesmo processo e `GL2JNIActivity` em primeiro plano, sem exit. Últimos registros FFT_DAT no trecho disponível: 148 → 133 e 147 → 132, saída 4.194.348 bytes, capacidade 4.195.328. Nenhum anexo (sem screenshot/log colado). Rota com tutorial (aceitar) não testada. |
| Método | Somente leitura e desmontagem estática (Capstone ARM A32 + `readelf` + varredura de `bl`/`b` com `skipdata` + decodificação crua de `BL` + leitura de `dat_android.c`/`dat_loader.c` e dos docs do repo). Nenhuma escrita no GitHub, nenhum OBB baixado, ELF nunca executado, nenhum script do repo executado. |

## 0. Resultado em uma linha

**Nenhuma causa está provada. O que está provado é o que a tela azul NÃO é: não é o padrão do logo (`Sync==1 → -1 → exit(-1)`) — esse caminho mata o processo no frame seguinte, e o processo ficou vivo ≥ 2m31s; e não é uma falha do decoder DAT da PR #723 nos índices observados — os dois últimos `Decode` registrados (148 → 133 e 147 → 132) retornaram 4.194.348 bytes de sucesso, e uma falha de `Decode` no procedimento da thread do Main produziria `Sync==1 → exit(-1)`, não tela viva. A hipótese mais provável, com lastro estático, é a nova H-Error: o jogo entrou no modo Error (8) — `Error_FrameRender` (`0x2b36dc`) limpa a tela com azul puro RGB (0, 0, 255) em todo frame e `Error_FrameMove` (`0x2b36d4`) retorna 0 para sempre, exatamente o sintoma observado; a transição para o modo 8 existe dentro de `Main_FrameMove` (`0x2bd9b8`), guardada por `Error_GetErrorCode() != 0`, e `Error_SetError(1, msg)` é chamado quando `Decode == −1` nos carregadores do cluster `0x2afxxx–0x2b00xx`. H1 (thread do Main presa, `Sync()==2` para sempre) e H2 (estado sem saída no ramo Cancel) continuam possíveis, mas H1 perde seu principal "a favor": o "backdrop azul" de `Main_FrameRender` nunca teve fonte identificada — o azul com fonte identificada é o do modo Error. Decidir entre H-Error, H1 e H2 exige dado de runtime (§7) — os breakpoints na transição para Error (`0x2bd98c`/`0x2bd9b8`) e em `Error_FrameRender` (`0x2b36dc`) são o primeiro teste, antes do breakpoint no `Sync` de `Main_FrameMove` (`0x2bbbf8`).**

## 1. Evidência das issues (lida diretamente, não herdada)

### 1.1 #725 — a falha observada (única com evidência de runtime)

- Título: `[Android 13][P1] Validar New Game, abertura e entrada na primeira batalha no Xiaomi`.
- Corpo: menu e tela principal de Options validados no Xiaomi M2101K7BI; próxima etapa, verificar o fluxo de partida nova com o APK ARM 1002 adaptado ao OBB 202000 (#719, #723). Aceite requer evidência de execução real.
- Comentário de teste (id 7708752781, 2026-12-14 14:59:05 -03): fluxo abertura → menu principal → New Game → pergunta do tutorial → Cancel → área do jogo azul; 3 capturas com cor única RGB (0, 0, 255); mesmo processo e `GL2JNIActivity` em primeiro plano; sem acesso à primeira batalha; últimos registros FFT_DAT 148 → 133 e 147 → 132, saída 4.194.348 bytes, capacidade 4.195.328 — "esses retornos não identificam a causa da tela azul"; nenhuma gravação manual de save. Próxima investigação pedida ao Dot: rastrear o ramo Cancel do tutorial depois de New Game até a primeira transição de modo; identificar as condições que deixam somente o fundo azul; propor pontos de observação que diferenciem carregamento pendente, erro de recurso e falha de renderização; comparar com a rota do tutorial antes de propor alteração de índices.
- Issues criadas 17:49Z, depois do merge da PR #723 (17:23:29Z).

### 1.2 #726, #727, #728 — tarefas de teste, sem falha observada, zero comentários

- #726 `[UI][P2] Validar SettingsWnd durante a partida e retornar ao jogo`: complementa #721 depois de #725; cita a auditoria da PR #723 (conferir 70–87/88–105 e 73–90/91–108 e diferenças nos retângulos antes de alterar a tradução; não aplicar deslocamento global). Bloqueada na prática pelo avanço em partida.
- #727 `[Android 13][P2] Conferir áudio, controles e animações na primeira batalha`: acompanha #725; vincula a #702, #703, #720.
- #728 `[Android 13][P3] Testar salvamento e recarga de uma partida em slot livre`: após #725, até o primeiro ponto em que o jogo permita salvar; depende do avanço em partida — bloqueada pela #725.

### 1.3 O que veio do levantamento paralelo (usado como fonte, verificado onde foi possível)

- Referências: NOTES §619 (linhas 23888–24629); `T14_BOOT_FRAMEMOVE_SLICE.md` (`Boot_FrameMove` `0x2b3590`, `onGotoNextMode(3)`=Logo, global `0x19db208`); NOTES §640 `onGotoNextMode` `0x2b20f4` (0=Boot, 1=Main, 2=Movie, 3=Logo, 4=Settings, 5=SettingsWnd, 6=Link, 7=no-op, 8=Error); `Main_FrameMove` `0x2bbb74` (13.272 B, `read_structural`, switch externo 9 casos + interno 43, sem mapeamento confirmado título/menu/batalha); `ctltuto_main` `0x26e428`; `wldfade_set`/`proc` `0x25df88`; `LOGO_BOOT_ANDROID13.md` — os registros 148 → 133 e 147 → 132 são as chamadas `0x2bc23c` e `0x2b6a24`, já documentadas no caminho do menu.
- Lacuna registrada pelo levantamento: nenhum doc sobre tela de título, pergunta do tutorial, ramo Cancel, transição New Game → primeira batalha, ou carregamento de batalha; nenhuma ocorrência de "New Game" fora de tradução.
- Verificação própria destas afirmações: o mapa de modos de `onGotoNextMode` foi confirmado por desmontagem integral (§3.1); `0x2bc23c` e `0x2b6a24` foram confirmados como `BL` reais para `CFILE_DAT::Decode` (`0xb6e70`) por decodificação crua do `imm24` (§3.5); a tabela de `LOGO_BOOT_ANDROID13.md` (linhas 10, 26–27) foi lida e é citada como fonte do mapeamento índice → registro (§3.4). O restante do levantamento (switch interno de 43 casos, `ctltuto_main`, `wldfade`) foi aceito como referência bibliográfica, não re-verificado instrução por instrução.

## 2. Símbolos localizados (`.dynsym`, seção `.text`, todos ARM — bit 0 do `st_value` = 0)

| Símbolo | Endereço | Tamanho | Fim |
|---|---|---|---|
| `CTHREAD::Sync()` — `_ZN7CTHREAD4SyncEv` | `0x000b9f44` | 56 B (`0x38`) | `0x000b9f7c` |
| `CTHREAD::Register(...)` — `_ZN7CTHREAD8RegisterEPFjPvES0_` | `0x000b9eb0` | 84 B (`0x54`) | `0x000b9f04` |
| `CFILE_DAT::Decode` — `_ZN9CFILE_DAT6DecodeEiPhi` | `0x000b6e70` | 112 B (`0x70`) | `0x000b6ee0` |
| `CFILE_DAT::Load` — `_ZN9CFILE_DAT4LoadEiii` | `0x000b6cd8` | 352 B (`0x160`) | `0x000b6e38` |
| `CEGL2_SPRITE::LoadBegin` — `_ZN12CEGL2_SPRITE9LoadBeginEPcPhjji` | `0x000ada14` | 264 B (`0x108`) | `0x000adb1c` |
| `CEGL2_SPRITE::LoadEnd` — `_ZN12CEGL2_SPRITE7LoadEndEii` | `0x000adcd4` | 576 B (`0x240`) | `0x000adf14` |
| `CEGL2_IF::ClearBackdrop` — `_ZN8CEGL2_IF13ClearBackdropEfff` | `0x000a7e7c` | 48 B (`0x30`) | `0x000a7eac` |
| `CWORK_MEM::Get()` — `_ZN9CWORK_MEM3GetEv` | `0x000b9dd4` | 8 B (`0x8`) | `0x000b9ddc` |
| `AppEngine_FrameStep()` — `_Z19AppEngine_FrameStepv` | `0x002b1790` | 604 B (`0x25c`) | `0x002b19ec` |
| `onGotoNextMode(int)` — `_Z14onGotoNextModei` | `0x002b20f4` | 324 B (`0x144`) | `0x002b2238` |
| `Boot_FrameMove()` — `_Z14Boot_FrameMovev` | `0x002b3590` | 128 B (`0x80`) | `0x002b3610` |
| `Logo_FrameMove()` — `_Z14Logo_FrameMovev` | `0x002b5988` | 612 B (`0x264`) | `0x002b5bec` |
| `Main_FrameMove()` — `_Z14Main_FrameMovev` | `0x002bbb74` | 13.272 B (`0x33d8`) | `0x002bef4c` |
| `Main_FrameRender()` — `_Z16Main_FrameRenderv` | `0x002c141c` | 16.164 B (`0x3f24`) | `0x002c5340` |
| `Main_Init()` — `_Z9Main_Initv` | `0x002bf3e8` | 5.832 B (`0x16c8`) | `0x002c0aB0` |
| `NowLoading_Init()` — `_Z15NowLoading_Initv` | `0x002b1e14` | 92 B (`0x5c`) | `0x002b1e70` |
| `NowLoading_FrameMove()` — `_Z20NowLoading_FrameMovev` | `0x002b1e70` | 200 B (`0xc8`) | `0x002b1f38` |
| `TutrialInit(int)` — `_Z11TutrialIniti` | `0x001b8e64` | 380 B (`0x17c`) | `0x001b8fe0` |
| `Tutrial()` — `_Z7Tutrialv` | `0x001b937c` | 2.568 B (`0xa08`) | `0x001b9d84` |
| `iOSTutoBtlSkipSet()` — `_Z17iOSTutoBtlSkipSetv` | `0x001b9258` | 220 B (`0xdc`) | `0x001b9334` |
| `iOSTutoBtlSkipClear()` — `_Z19iOSTutoBtlSkipClearv` | `0x001b9334` | 32 B (`0x20`) | `0x001b9354` |
| `ctltuto_main(CTLINFO*)` — `_Z12ctltuto_mainP7CTLINFO` | `0x0026e428` | 1.992 B (`0x7c8`) | `0x0026ebf0` |
| `Error_FrameMove()` — modo 8 (endereço da tabela de despacho, §3.2) | `0x002b36d4` | 8 B | `0x002b36dc` |
| `Error_FrameRender()` — modo 8 (endereço da tabela de despacho, §3.2) | `0x002b36dc` | 124 B (`0x7c`, vão `0x2b36dc–0x2b3758`) | `0x002b3758` |
| `Error_GetErrorCode()` — `_Z18Error_GetErrorCodev` | `0x002b375c` | 16 B (`0x10`) | `0x002b376c` |
| `Error_SetError(int, char*)` — `_Z14Error_SetErroriPc` | `0x002b376c` | 24 B (`0x18`) | `0x002b3784` |
| `CFFT_STATE::GetParam(int)` — `_ZN10CFFT_STATE8GetParamEi` | `0x0028c320` | (símbolo confirmado; tamanho não anotado) | — |
| Procedimento da thread do Main (sem símbolo) | `0x002b5eb4` | 328 B por `.ARM.exidx` (`0x2b5eb4–0x2b5ffc`, incluindo o pool `0x2b5fe8–0x2b5ffc`) | `0x002b5ffc` |
| Bloco carregador inline em `Main_FrameMove` (sem símbolo) | `0x002bc1d8` | (bloco interno; `Decode` em `0x2bc23c`, portão em `0x2bc240–0x2bc244`) | — |

Limites por `.dynsym` (`st_size`); a confirmação independente por `.ARM.exidx` foi feita pela revisão independente (2026-12-14): todos os tamanhos batem com o vão até o próximo início, incluindo `Main_FrameMove` (13.272 B, próximo início `0x2bef4c`) e `Main_FrameRender` (16.164 B, próximo início `0x2c5340`). A tabela original sugeria, erradamente, que `Main_Init` (`0x2bf3e8`) seguia imediatamente `Main_FrameMove` — há 12 funções entre `0x2bef4c` e `0x2bf3e8` (inícios exidx `0x2bef4c`, `0x2bef64`, `0x2bef74`, `0x2befa0`, `0x2bf008`, `0x2bf020`, `0x2bf084`, `0x2bf0a8`, `0x2bf13c`, `0x2bf1fc`, `0x2bf32c`, `0x2bf364`).

## 3. O fluxo New Game → Cancel → azul: o que está verificado

### 3.1 O mapa de modos (`onGotoNextMode`, desmontagem integral, 324 B)

Confirmado por desmontagem própria: dois jump tables. O primeiro despacha sobre o modo atual e chama o `Uninit` do modo que se deixa (0=Boot→`0x2b36b8`, 1=Main→`0x2b6b38`, 2=Movie→`Movie_Uninit`, 3=Logo→`0x2b5e58`, 4=Settings→`Settings_Uninit`, 5=SettingsWnd→`0x2c8a88`, 6=Link→`Link_Uninit`, 7=nenhum, 8=Error→`0x2b3758`). O segundo despacha sobre o modo novo e chama o `Init` correspondente (0=`Boot_Init`, 1=`Main_Init`, 2=`Movie_Init`, 3=`Logo_Init`, 4=`Settings_Init`, 5=`SettingsWnd_Init`, 6=`Link_Init`, 7=nenhum — só retorna, 8=`0x2b36bc` Error_Init). Modo 7 não tem `Init`, nem `Uninit`, nem `FrameMove` — ver §3.2.

### 3.2 `AppEngine_FrameStep`: o despacho por modo e o que o modo 7 faz

Desmontagem integral (`0x2b1790`, 604 B). O `switch` de estágio (`cmp r3,#8; addls pc,pc,r3,lsl #2` em `0x2b1828`) despacha:

| Modo | FrameMove | FrameRender |
|---|---|---|
| 0 Boot | `0x2b3590` | `0x2b3610` |
| 1 Main | `0x2bbb74` | `0x2c141c` |
| 2 Movie | `0x2c5400` | `0x2c5434` |
| 3 Logo | `0x2b5988` | `0x2b5bec` |
| 4 Settings | `0x2c5ddc` | `0x2c6550` |
| 5 SettingsWnd | `0x2c78d4` | `0x2c8194` |
| 6 Link | `0x2b4200` | `0x2b4680` |
| 7 | **nenhum — cai em `0x2b199c`: `mvn r0,#0; bl exit` (PLT `0x71644`)** | — |
| 8 Error | `0x2b36d4` (8 B) | `0x2b36dc` |
| > 8 | `exit(-1)` | — |

A convenção de erro é a mesma do logo: qualquer `FrameMove` que retorne −1 vai para `0x2b1860` → `cmn r0,#1; beq 0x2b199c` → `exit(-1)`; retorno 1 vai para limpeza e retorno 0. **Consequência direta: o modo 7 é um modo de saída — entrar nele mata o processo no frame seguinte.** Como o processo ficou vivo ≥ 2m31s, o fluxo após o Cancel NÃO chegou a executar `onGotoNextMode(7)` (o call site existe em `Main_FrameMove+0x794`, `0x2bc308`, mas o ramo que o alcança não foi percorrido — ou o Cancel não passa por ele).

Transições `onGotoNextMode` encontradas dentro de `Main_FrameMove` (argumento `r0` lido no `mov` imediatamente anterior ao `bl`, verificado por leitura crua):

| Call site | `r0` | Destino |
|---|---|---|
| `0x2bc110` | 2 | Movie |
| `0x2bc1a8` | 4 | Settings |
| `0x2bc308` | 7 | modo de saída (mata o processo no próximo step) |
| `0x2bc3bc` | 6 | Link |
| `0x2bd9b8` | 8 | Error |
| (Boot `0x2b35f8`) | 3 | Logo |
| (Movie `0x2c5424`) | 0 | Boot |

Os dois primeiros são precedidos de `ClearBackdrop(0,0,0)` (`0x2bc108`, `0x2bc1a0`: `r1=r2=r3=0`) — preto, não azul. **Nos caminhos do modo Main examinados, nenhum `ClearBackdrop` com azul (0,0,1) foi encontrado — mas a origem do RGB (0,0,255) foi identificada estaticamente no modo Error: `Error_FrameRender` termina todo frame em `ClearBackdrop(0, 0, 255.0f)` (§3.8). A afirmação original deste relatório ("a origem do azul não foi identificada") está corrigida.**

Além dos 5 call sites de `Main_FrameMove` + Boot + Movie listados acima, há mais 3 call sites de `onGotoNextMode` (revisão independente): Link `0x2b431c → 1` (Main), Logo `0x2b5bbc → 1` (Main, após `CSTEP_BATCH::FrameMove == 1` com sub-estado `[r6+0x40]==2`) e Settings `0x2c5ec0 → 1` (Main). Todos levam ao modo Main; nenhuma conclusão muda.

### 3.3 O portão `Sync` em `Main_FrameMove` — idêntico ao do logo, com consequência oposta

Prólogo de `Main_FrameMove` (`0x2bbb74`, desmontado `0x2bbb74–0x2bbd00`):

```text
0x002bbbd8: ldr sl, [r4, r3]        ; sl = global m_iStage (0x19db208, slot GOT 0x347cb4 — §8.4)
0x002bbbdc: ldr r3, [sl]
0x002bbbe0: cmp r3, #0
0x002bbbe4: bne #0x2bbc68            ; m_iStage != 0 -> pula o bloco Sync
0x002bbbe8: ldr r3, [pc, #0xe58]
0x002bbbec: ldr r3, [r4, r3]        ; slot GOT 0x347c7c -> 0x19da3cc (m_pThread)
0x002bbbf0: ldr r0, [r3]            ; r0 = *m_pThread
0x002bbbf4: bl #0xb9f44              ; CTHREAD::Sync() — confirmado por decodificação crua do BL
0x002bbbf8: subs r5, r0, #0
0x002bbbfc: beq #0x2bbc28            ; Sync==0 -> continua (LoadEnd, etc.)
0x002bbc00: cmp r5, #1
0x002bbc04: movne r0, #0            ; Sync!=0 e !=1 (na prática 2) -> retorna 0
0x002bbc08: mvneq r0, #0            ; Sync==1 -> retorna -1  <<< MESMO PADRÃO DO LOGO
0x002bbc0c: ... epílogo; retorna
```

`Sync()` tem 6 chamadores no `.text` (varredura de `bl`): `Boot_FrameMove` `0x2b35bc`, `Link_FrameMove` `0x2b42dc` e `0x2b443c`, `Logo_FrameMove` `0x2b59cc`, `Main_Suspend` `0x2bb56c`, `Main_FrameMove` `0x2bbbf4` — os mesmos 6 do relatório do logo. Semântica provada no relatório do logo e reutilizada aqui: `2` = thread ainda rodando; `0` = terminou com sucesso; `1` = terminou com falha.

**Exclusão central:** se `Sync()` retornasse 1 em qualquer frame após o Cancel, `Main_FrameMove` retornaria −1 e `AppEngine_FrameStep` chamaria `exit(-1)` no mesmo frame. O processo ficou vivo ≥ 2m31s (≥ 150 s de frames). Portanto, durante toda a tela azul, **ou `Sync()` retornou 2 em todos os frames (thread nunca terminou), ou já havia retornado 0 antes do Cancel e o fluxo passou do portão**. Não há terceira opção dentro deste portão. (Resolução do flag `[sl]` — revisão independente, R1: `[sl]` é o global **`0x19db208`** — o mesmo que o relatório do logo chama de `m_iStage` — via slot GOT `0x347cb4`, carregado por `ldr r3,[pc,#0xe68]` em `0x2bbbd4` com literal `−0xa4`. O portão é, portanto, "estágio == 0", igual ao do logo. E `Main_Init` escreve **0** nesse global: o valor de `r4` no bloco do `Register` é 0 — último `mov r4,#0` em `0x2c04e0`, nenhuma escrita em `r4` entre `0x2c04e0` e `0x2c0a00`, nenhuma entrada por desvio externo nesse intervalo, e o bloco `0x2c0a00` é alcançado por fall-through de `0x2c09fc`. Logo o portão `Sync` **passa** na entrada do modo Main — a exclusão central sai reforçada, não enfraquecida.)

### 3.4 A thread do Main: registrada por `Main_Init`, procedimento `0x2b5eb4`

Em `Main_Init` (`0x2bf3e8`), bloco `0x2c0a00–0x2c0a2c` (desmontado):

```text
0x002c0a00: bl #0x2b1e14            ; NowLoading_Init()
0x002c0a04: ldr r3, [pc, #0x88]     ; offset do slot GOT do global CTHREAD*
0x002c0a08: ldr r1, [pc, #0x88]     ; offset do procedimento
0x002c0a0c: mov r2, r4              ; arg
0x002c0a10: ldr r3, [sb, r3]        ; slot GOT 0x347c7c -> 0x19da3cc (m_pThread — o mesmo global que o Sync do logo lê)
0x002c0a14: add r1, pc, r1          ; r1 = 0x2c0a1c + (-0xab68) = 0x2b5eb4 (procedimento)
0x002c0a18: ldr r0, [r3]            ; r0 = *global (CTHREAD*)
0x002c0a1c: bl #0xb9eb0             ; CTHREAD::Register(proc=0x2b5eb4, arg=r4)
0x002c0a20: ldr r3, [pc, #0x74]
0x002c0a24: ldr r3, [sb, r3]        ; slot GOT 0x347cb4 -> 0x19db208 (m_iStage)
0x002c0a28: str r4, [r3]            ; grava r4 (= 0, ver §3.3) no m_iStage
```

`CTHREAD::Register` tem 7 chamadores: `0xb9f34` (dentro de `CreateAndRegister`), `0x2b351c` (`Boot_Init`), `0x2b41bc`/`0x2b4360`/`0x2b4608` (Link), `0x2b5920` (`Logo_Init`), `0x2c0a1c` (`Main_Init`). Correção ao relatório do logo: `Main_Init` também manipula o global da thread — o objeto não é exclusivo do logo.

Procedimento `0x2b5eb4` (sem símbolo; push em `0x2b5eb4`, retornos em `0x2b5fa0`/`0x2b5fb4`, pool em `0x2b5fe8`):

```text
0x002b5eb4: push {...}
  r4 = [slot GOT]; r3 = [slot GOT 0x347c50 -> 0x19db1c4, m_pFileDAT]; r8 = [r3,#4]   ; r8 = DAT (m_pFileDAT[1] = g2d.dat)
  bl GetDeviceScale (0x2b044c); cmp 2.0f (0x2cb904)
  se < 2.0:  sb=r4=0x8e (142), r2=0x8f (143)
  senão:     bl IsDeviceiPhoneRetina4inch (0x2b043c)
             == 0: sb=r4=0x91 (145), r2=0x92 (146)
             != 0: sb=0x92 (146), r4=0x91 (145), r2=0x93 (147)
  bl CFILE_DAT::Load(r8, r4, r2)                    ; Load(142,143) | Load(145,146) | Load(145,147)
  r6 = 0 (índice corrente); r5 = [slot GOT] (work mem)
  loop:
    r0 = r5; bl CWORK_MEM::Get()                    ; buffer
    r1 = r4; r2 = buffer; r0 = r8; bl Decode        ; 0x2b5f7c — site spliced pela PR #723
    cmn r0, #1; bne 0x2b5f1c                         ; Decode == -1 -> erro
    ... LoadBegin(sprite, NULL, buffer, 0, 0, 0)    ; 0x2b5f4c — site spliced (sprite log)
    cmp r0, #0; bne 0x2b5f90                         ; LoadBegin != 0 -> erro
    r4++; cmp sb, r4; blt 0x2b5fa4                   ; fim do intervalo -> sucesso
  erro (0x2b5f90):  bl CFILE_DAT::Unload(r8); mov r0, #1; return 1
  ok   (0x2b5fa4):  bl CFILE_DAT::Unload(r8); mov r0, sl; return sl (= 0 no sucesso)
```

É o **mesmo desenho** do procedimento do logo (`0x2b5598`), com outros índices: o Main carrega **um ou dois sprites do `g2d.dat` — índice 142 (SD), 145 (HD não-retina4) ou 145–146 (HD retina4)**. No aparelho (2400×1080, escala ≥ 2.0 — verificado o teste `GetDeviceScale() >= 2.0` no código; o valor exato da escala no aparelho não foi medido) o caminho é HD; `IsDeviceiPhoneRetina4inch` no Android é, por nome, um teste de plataforma iOS — inferência não verificada: o mais provável é o ramo 145 único, mas isso é **inferência, não fato medido** (§8.4).

Portões do procedimento (os únicos que produzem retorno 1 → `Sync()==1` → `exit(-1)`): G1 `Decode == -1` (`0x2b5f80`), G2 `LoadBegin != 0` (`0x2b5f54`). **Como o processo sobreviveu, nenhum dos dois portões disparou — ou o procedimento ainda não terminou.**

### 3.5 O bloco carregador inline em `Main_FrameMove` (`0x2bc1d8`) e os últimos logs FFT_DAT

Bloco interno de `Main_FrameMove`, alcançado pelo ramo do `GetParam(0x0f)` em `0x2bbc68–0x2bbc80` (`CFFT_STATE::GetParam`, `0x28c320`):

```text
0x002bc1d8: ... GetDeviceScale; cmp 2.0f
  se < 2.0:  r8=0x90 (144), r2=0x91 (145)
  senão:     r8=0x94 (148), r2=0x95 (149)
  bl CFILE_DAT::Load(r6, r8, r2)                    ; 0x2bc218 — Load(144,145) | Load(148,149)
  loop:
    r0 = r7; bl CWORK_MEM::Get()
    r1 = r8; r2 = buffer; r3 = 0; r0 = r6; bl Decode ; 0x2bc23c — site spliced pela PR #723
    cmn r0, #1; beq #0x2bd0e8                        ; Decode == -1 -> erro
    ... LoadBegin(...)                               ; 0x2bc274 em diante
```

Os dois últimos registros FFT_DAT da #725 casam exatamente com este bloco e com o bloco irmão em `0x2b6a24` (função sem símbolo que começa em `0x2b698c`, 308 B por `.ARM.exidx`, `Decode` em `0x2b6a24`, guardada por `GetParam(0x11)` em `0x2b69ac`), conforme a tabela de `LOGO_BOOT_ANDROID13.md` (linhas 26–27), lida neste trabalho:

| Call site | Chamada 202000 (doc) | Slot GOT do DAT | Índices → registros (menu_record) | No aparelho |
|---|---|---|---|---|
| `0x2bc23c` | `0x33e234` | `0x347c50` → `0x19db1c4` (`m_pFileDAT[1]`) | 144, 148 → 129, 133 | **148 → 133** |
| `0x2b6a24` | `0x347cbc` | `0x347c50` → `0x19db1c4` (`m_pFileDAT[1]`) | 143, 147 → 128, 132 | **147 → 132** |

(Correção E3: a coluna "Slot GOT" da versão anterior continha os endereços da coluna "Chamada 202000" de `LOGO_BOOT_ANDROID13.md`, não slots GOT — `0x33e234` está em `.rodata` (palavra `0xffffffff`) e `0x347cbc`, embora seja um slot GOT, contém `0x28b6f4`, um endereço `.text`, não um ponteiro DAT. O slot GOT real do ponteiro DAT nos três loaders — procedimento do Main, bloco inline e função `0x2b698c` — é o mesmo: `0x347c50` → `0x19db1c4`, e o DAT usado é `[r3,#4]` = `m_pFileDAT[1]` (`g2d.dat`). Isso também resolve o "m_pFileDAT[?]" do §3.4: é **[1]**.)

A mesma doc (linha 10) registra, numa build intermediária `4dc28cc`, que 145 → 130 e 148 → 133 produziram 4.194.348 bytes cada e `LoadBegin` devolveu 0 para 130 — ou seja, o índice 145 (o sprite do procedimento do Main, §3.4) já decodificou com sucesso por esse caminho antes, com o mesmo tamanho de saída. Contexto (revisão, R6): a mesma doc (linha 8, build anterior, PID 5524) registra que a entrada 145 descomprimiu 131.072 bytes, mas `LoadBegin` devolveu −1 — o sprite 145 do procedimento do Main já falhou em `LoadBegin` (G2) numa build anterior. Pano de fundo para H1/H2, sem mudar as exclusões (na build atual, 145 → 130 produziu 4.194.348 bytes com `LoadBegin` 0). **Os registros 148 → 133 e 147 → 132 são decodificações do caminho do menu/título, bem-sucedidas (resultado 4.194.348 > 0, capacidade 4.195.328), não da batalha.** O comentário da #725 diz o mesmo ("não identificam a causa") — e a análise estática concorda: um `Decode` com resultado positivo não é falha; e uma falha nesses sites, no procedimento da thread, mataria o processo (§3.3).

Ressalva de ordem temporal: o comentário diz que esses são os últimos registros "no trecho disponível" — o trecho pode estar truncado; não se afirma que nenhum `Decode` ocorreu depois deles, nem que eles ocorreram depois do Cancel. O que se afirma: **nenhum `Decode` com falha (`-1`) chegou ao procedimento da thread do Main, porque isso teria encerrado o processo.**

### 3.6 O subsistema de tutorial — símbolos confirmados, ramo Cancel não mapeado

- `TutrialInit(int)` `0x1b8e64` (380 B): escreve um flag byte, chama `ScriptRead` (`0x1a6530`) e configura estado via `iOS_setV2Icon` (`0x2b9cac`). Chamadores por `bl` direto: `0x1c0c18` e `0x1c1e30` (funções que os contêm não identificadas por nome — §8.4).
- `Tutrial()` `0x1b937c` (2.568 B): controlador da task do overlay; 1 chamador por `bl` direto: `0x1c0e44`.
- `ctltuto_main(CTLINFO*)` `0x26e428` (1.992 B) + `wld_tutomenu_reset` `0x26d7ec`, `iOSTutoCheck` `0x26d798`, `iOSTutoFlagCheck` `0x26d7a8`, `iOSTutoTaskCheck` `0x1b9070`, `tutorialstatusget` `0x155cec`, `iOSTutoBtlSkipSet` `0x1b9258` (zero chamadores por `bl` direto — chamado por ponteiro ou de fora do `.text` varrido; não resolvido), `iOSTutoBtlSkipClear` `0x1b9334` (1 chamador: `0x2081bc`), `iOS_getTutorialbreak`/`iOS_setTutorialbreak` `0x1b9354`/`0x1b9368`.
- O despacho de `Main_FrameMove` usa `CFFT_STATE::GetParam` (`0x28c320`) com parâmetros (imediatos de `r1`) `0x0f`, `0x10`, `0x12`, `1`, `2`, `0x100`, e `iOS_getV2Icon`/`iOS_setV2Icon` (`0x2b7ccc`/`0x2b9cac`) com parâmetros (imediatos de `r0`) `0x23`, `0x2e`, `0x0b`, `0x22`, `0xc8`, `0xc9`, `0xdf`, `0xe0` — a versão anterior misturava as duas listas, atribuindo os parâmetros do V2Icon ao `GetParam`. A máquina de estados de ícones/botões (V2) pela qual o diálogo Yes/No do tutorial quase certamente passa — **mas nenhum caso do switch interno (9 externos + 43 internos, NOTES §35, `read_structural`) foi mapeado para "pergunta do tutorial", "Cancel" ou "New Game"**. A lacuna do levantamento permanece: não há, no repo, o mapeamento título → menu → New Game → pergunta → Cancel → transição. O ramo Cancel é, estaticamente, um buraco.

### 3.7 `NowLoading` — onde entra e o que faz

- `NowLoading_Init` (`0x2b1e14`, 92 B): zera estado, chama `CSTEP::Init` (`0xbdbf4`) com `r1=0xff` e `r3=0x3c` (60), grava `timeGetTime()` (`0xb9fe0`) no global de tempo. Chamadores (6): `0x2b3500` (`Boot_Init`), `0x2b41a0`/`0x2b4344`/`0x2b45f4` (Link), `0x2b5904` (`Logo_Init`), `0x2c0a00` (`Main_Init` — imediatamente antes do `Register` da thread, §3.4).
- `NowLoading_FrameMove` (`0x2b1e70`, 200 B): espera 500 ms (`cmp #0x1f4`) desde o tempo gravado; depois alterna um flag e chama `CSTEP::FrameMove` (`0xbdc6c`, em `0x2b1ed0`) e `CSTEP::Init` com `0xff`/`0`. (Correção E6: a versão anterior dizia `CSTEP_BATCH::FrameMove` (`0xbe2b4`) — esse é chamado em outros pontos, p. ex. `0x2b5b38` no logo.) É um spinner/passo de "Now Loading", não uma tela de carregamento com barra. Chamadores (3): `0x2b3698`, `0x2b5e20` (dentro de `Logo_FrameRender`), `0x2c43c8` (dentro de `Main_FrameRender`).
- `NowLoading_FrameRender` (`0x2b1f38`) tem 4 B — quase certamente um retorno imediato (nada desenhado por ela mesma; o desenho é feito pelo chamador).

### 3.8 O modo Error (8) — a tela azul (omissão corrigida pela revisão independente)

O relatório original nunca disassemblou `Error_FrameRender` e nunca mencionou `Error_GetErrorCode`/`Error_SetError`. A desmontagem da revisão mostra que **o modo Error é, estaticamente, a tela azul observada**:

- **`Error_FrameRender` (`0x2b36dc–0x2b3758`) limpa a tela de azul puro, sempre.** Código em linha reta, sem nenhum desvio condicional (após `SetScreenSize`, `Setup2D`, `InitRenderState2D`):

```text
0x002b3730: mov r1, #0
0x002b3734: mov r3, #0x43000000     ; 128.0f
0x002b3738: ldr r0, [r4]
0x002b373c: add r3, r3, #0x7f0000   ; r3 = 0x437f0000 = 255.0f
0x002b3740: mov r2, r1              ; r2 = 0
0x002b3744: pop {r4, r5, r6, lr}
0x002b3748: b #0xa7e7c              ; tail-call ClearBackdrop(0, 0, 255.0f)
```

Todo frame do modo Error termina em `ClearBackdrop(0, 0, 255.0)` — RGB (0, 0, 255) exato, seja na escala 0–255, seja por clamp do GL para 1.0. É a única cor azul constante encontrada em todo o binário (varredura dos 18 call sites de `ClearBackdrop`: todos os demais passam (0,0,0) ou cores variáveis; nenhum outro passa azul). A afirmação original de §8.3 ("a origem do RGB (0,0,255) não foi identificada estaticamente") está **refutada**.

- **`Error_FrameMove` (`0x2b36d4`) retorna 0 para sempre:**

```text
0x002b36d4: mov r0, #0
0x002b36d8: bx lr
```

Processo vivo indefinidamente, sem `exit`, sem troca de modo — exatamente o observado (≥ 2m31s, mesmo processo, `GL2JNIActivity` em primeiro plano).

- **Há uma transição para o modo Error dentro de `Main_FrameMove`:**

```text
0x002bd98c: bl #0x2b375c            ; Error_GetErrorCode() -> [0x19db828]
0x002bd990: cmp r0, #0
0x002bd994: beq #0x2bc330           ; 0 -> despacho normal (GetParam(2))
0x002bd998: ... ClearBackdrop(0,0,0) em 0x2bd9b0 ...
0x002bd9b4: mov r0, #8
0x002bd9b8: bl #0x2b20f4            ; onGotoNextMode(8) -> Error
0x002bd9bc: mov r0, #1
```

`0x2b375c` é `_Z18Error_GetErrorCodev` (16 B): retorna o valor do global `.bss` **`0x19db828`** (código de erro). `0x2b376c` é `_Z14Error_SetErroriPc` (24 B): grava o código em `[0x19db828]` e faz `strcpy` da mensagem para o buffer em `0x19db82c` (PLT `0x714a0` = `strcpy`, resolvido via `.rel.plt`).

- **Quem grava o código de erro: `Error_SetError(1, msg)` em falhas de `Decode`.** Varredura de `bl`: `Error_SetError` tem 3 chamadores — `0x2afa8c`, `0x2aff90`, `0x2b00e0` — todos no cluster de carregadores `0x2afxxx–0x2b00xx`, no caminho de `Decode == −1`:

```text
0x002afa70: bl #0xb6e70            ; Decode
0x002afa74: cmn r0, #1
0x002afa7c: bne #0x2af4fc           ; != -1 -> continua
0x002afa80: ldr r1, [pc, #-0x150]   ; mensagem de erro
0x002afa84: mov r0, #1
0x002afa8c: bl #0x2b376c            ; Error_SetError(1, msg)
0x002afa90: mov r0, r5
0x002afa94: bl #0xb6a28            ; Unload
```

Ou seja: uma falha de `Decode` nesses carregadores **não** mata o processo — ela **arma o código de erro**, e o próximo frame que passa pelo caso de `0x2bd98c` em `Main_FrameMove` desvia o jogo para o modo Error (tela azul permanente). `Error_GetErrorCode` tem só 2 chamadores: `0x2bd98c` (a transição) e `0x2b6b88` (em `Main_Uninit`).

**Não está provado** que o Cancel tomou o ramo de `0x2bd98c` (qual caso do switch interno o alcança continua sem mapeamento, como o relatório já admite para o ramo Cancel), nem o que armou o código de erro. H-Error é, como H1/H2, uma hipótese a confirmar em runtime — mas é a que o §7 deve testar primeiro (ver §6, H-Error).

Ressalva (revisão, R5): `ClearBackdrop` em `Main_FrameRender` (`0x2c164c`) tem argumentos vindos do stack (`[sp,#0x7c/0x80/0x84]`, ou 0) — cor dependente de estado, não resolvida. É uma segunda fonte possível (não provada) de azul no modo Main. Não invalida o modo Error: o azul do modo Error é constante e incondicional.

## 4. A PR #723 (decoder DAT no Android) no caminho — o que é fato e o que é especulação

Fonte: `FFT_Android_Mod/native/jni/dat_android.c` + `dat_loader.c`, lidos integralmente; o diff da PR em si não foi relido commit a commit (o HEAD do clone é o merge da PR; os arquivos no HEAD são o estado pós-merge).

### 4.1 O que o decoder faz (fato, lido no código)

- `JNI_OnLoad` faz splice (patch de `BL`) em **10 call sites de `Decode`**: `0x2af4ec, 0x2afa70, 0x2b3e28, 0x2b5654, 0x2b5f7c, 0x2b6a24, 0x2bc23c, 0x2c5958, 0x2c5a38, 0x2c75c0` — incluindo os três relevantes aqui: `0x2b5654` (procedimento do logo), `0x2b5f7c` (procedimento do Main, §3.4) e `0x2bc23c` (bloco inline do menu, §3.5) — e em 1 site de `LoadBegin` (`0x2b5f4c`, o do procedimento do Main). O splice só é aplicado se `(uintptr_t)original_decode == base+0xb6e70` e `&m_WorkMem == base+0x19db1d0` (checagem de identidade do ELF); senão, `JNI_ERR`.
- O `decode()` substituto só assume o caminho quando: `mode <= 9`, `dst == work.aligned`, `dat` aponta para um caminho terminado em `/base/g2d.dat`, e as checagens de sanidade do `work_memory` passam. **Correção E9:** só estes casos delegam ao `original_decode`: `mode > 9`, `dst != work.aligned` e sufixo de caminho diferente de `/base/g2d.dat`. Falhas nas checagens de sanidade (`!dat`, `!dst`, `index < 0`, `!allocation`, desalinhamento, `!kib`, `kib` grande) **retornam −1 diretamente**, sem delegar; falha do `open` também retorna −1 com `LOG`, sem delegar.
- No caminho assumido, ele abre o arquivo por conta própria, lê o registro via `read_record` (com checagens rígidas: `size == 22024016`, `count == 1269`, tabela dentro do arquivo, `index < count`, `offset`/`n` dentro do arquivo) e decodifica com `fft_decode_record`, registrando `LOG("caller=%x index=%d record=%d capacity=%u result=%d")` — **é daqui que vêm as linhas 148 → 133 e 147 → 132 da #725** (o `record` é `menu_record(caller, index)`, um remapeamento índice → registro documentado em `dat_menu.h`/na tabela de `LOGO_BOOT_ANDROID13.md`).
- Capacidade registrada: `work.kib*1024` = 4.195.328 ⇒ `kib = 4097`. Resultado 4.194.348 < capacidade — sem estouro.

### 4.2 O que o decoder NÃO pode ter causado (fato, por exclusão lógica)

1. **Falha de decodificação nos índices observados:** `read_record` retorna −1 em qualquer checagem (tamanho do arquivo, contagem, índice, offset) ou se `fft_decode_record` falhar; `decode()` retornaria −1; no procedimento da thread isso é G1 → retorno 1 → `Sync()==1` → `Main_FrameMove` −1 → `exit(-1)`. Os índices observados retornaram **+4.194.348**, e o processo está vivo. Logo, o decoder **não falhou nesses dois índices**.
2. **Falha silenciosa de outro índice do procedimento do Main (142/145/146):** o mesmo argumento vale — qualquer −1 no procedimento mata o processo. Se o procedimento já terminou, terminou com sucesso (`Sync()==0`); se não terminou, não foi por um −1.
3. **O decoder não está no caminho da batalha por estes sites:** os 10 sites spliced são todos de carregamento de sprites de telas (logo, Main, menu, Settings — `0x2c5958`/`0x2c5a38` em Settings, `0x2c75c0` em SettingsWnd); nenhum site de carregamento de batalha/mapa está na lista. Além dos 10 spliced, há **4 call sites de `Decode` que rodam o `original_decode` sem log FFT_DAT**: `0x2af6c4`, `0x2afee8`, `0x2aff78`, `0x2b00c0` (todos no cluster `0x2afxxx–0x2b00xx`, o mesmo que chama `Error_SetError` — revisão, R4). Se a primeira batalha carrega por um desses sites, ele é invisível nos logs da #725 — e uma falha ali **arma o código de erro** (`Error_SetError`, §3.8) em vez de matar o processo. Nos carregadores síncronos fora do cluster, um `Decode == −1` também não mata o processo: o bloco inline vai para `0x2bd0e8` (`Unload` + continua em `0x2bc298`) e a função `0x2b698c` vai para `0x2b6a9c` (`Unload` + retorno).

### 4.3 O que permanece possível envolvendo o decoder (especulação marcada como tal)

- **[ESPECULAÇÃO]** Bloqueio *dentro* do `decode()` substituto: `open`/`pread` no arquivo do OBB ou `fft_decode_record` travado fariam a thread do Main nunca retornar — `Sync()==2` para sempre — sem nenhum log (o `LOG` só acontece após o retorno de `read_record`). Isso é **indistinguível estaticamente** de um bloqueio no `original_decode` ou no `Load`; só um backtrace da thread separa. Não há evidência a favor além de "o código de I/O está no caminho"; não há evidência contra.
- **[ESPECULAÇÃO]** O remapeamento `menu_record(caller, index)`: se ele mapeasse um índice para um registro errado, o resultado seria bytes decodificados de outra imagem — `LoadBegin` ainda retornaria 0 (bytes válidos de outro formato) e o sintoma seria imagem errada, não tela azul parada. Não explica o travamento.

**Veredito sobre a PR #723: o decoder novo está no caminho do menu e do procedimento do Main, mas a evidência disponível o exclui como causa direta da tela azul; ele permanece apenas como um dos lugares onde um bloqueio (não uma falha) poderia estar escondido, sem evidência própria.**

## 5. Por que difere do logo (tabela de contraste)

| Aspecto | Logo (relatório anterior) | Tela azul pós-New Game |
|---|---|---|
| Processo | morto por `exit(-1)` | vivo ≥ 2m31s, `GL2JNIActivity` em primeiro plano |
| Cor da tela | preto (fundo limpo a 0,0,0; logo nunca desenhado) | azul puro RGB (0,0,255) |
| Origem do azul | — | `Error_FrameRender` (`0x2b36dc`): `ClearBackdrop(0, 0, 255.0f)` em todo frame (§3.8) — única cor azul constante do binário |
| Estágio | modo Boot→Logo, `Logo_FrameMove` stage 0 | modo Main (menu funcionou; abertura exibiu imagem e texto) — **ou modo Error (8), se H-Error se confirmar** |
| Portão | `Sync()==1` provado pelo −1 observado | `Sync()==1` **excluído** pelo processo vivo |
| Arquivo | `g2d.dat`, entradas 0–2/3–5 do logo | `g2d.dat`, entradas 142–149 do menu/Main (últimas decodificações com sucesso) |
| Hipóteses H1–H6 do logo | G1/G2 no procedimento do logo | **não se transferem** — só o método (portão Sync, procedimento de thread, pontos LLDB) se transfere |

## 6. Hipóteses ordenadas por evidência

Nenhuma está confirmada. A ordem reflete o quanto cada uma é exigida ou permitida pelo código desmontado e pela evidência da #725.

### H-Error — O jogo entrou no modo Error (8) — **mais provável (hipótese líder)**

- **A favor:** é a **única** hipótese que explica a cor exata com lastro estático: `Error_FrameRender` (`0x2b36dc`) termina todo frame em `ClearBackdrop(0, 0, 255.0f)` — RGB (0,0,255) exato, sem nenhum desvio condicional — e `Error_FrameMove` (`0x2b36d4`) retorna 0 para sempre, sem `exit` e sem troca de modo, exatamente o sintoma observado (processo vivo ≥ 2m31s, mesmo processo, `GL2JNIActivity` em primeiro plano). A transição existe dentro de `Main_FrameMove` (`0x2bd9b8`, guardada por `Error_GetErrorCode() != 0`, global `[0x19db828]`), e o mecanismo que arma o código de erro existe: `Error_SetError(1, msg)` é chamado em `0x2afa8c`/`0x2aff90`/`0x2b00e0` quando `Decode == −1` nos carregadores do cluster `0x2afxxx–0x2b00xx` (§3.8). Uma falha de `Decode` nesses carregadores — invisível nos logs FFT_DAT, pois os 4 sites `0x2af6c4`/`0x2afee8`/`0x2aff78`/`0x2b00c0` não são spliced — armaria o erro em vez de matar o processo, e o próximo frame que passasse por `0x2bd98c` desviaria o jogo para a tela azul permanente.
- **Contra:** não está provado que o Cancel tomou o ramo de `0x2bd98c` (qual caso do switch interno o alcança continua sem mapeamento), nem o que armou o código de erro `[0x19db828]` — pode ter sido uma falha de `Decode` anterior ao Cancel, num carregador sem log. Sem dado de runtime, H-Error é uma hipótese como as demais — mas é a única com a cor explicada.
- **Como distinguir:** §7.11–7.13 (breakpoints na transição `0x2bd98c`/`0x2bd9b8`, em `Error_FrameRender`/`Error_FrameMove` e em `Error_SetError`; leitura de `[0x19db828]` e da mensagem em `0x19db82c`). Se `Error_FrameRender` executar durante a tela azul, H-Error está confirmada e H1/H2 ficam refutadas como descrição do estado atual.

### H1 — A thread de carregamento do Main nunca termina (`Sync()==2` para sempre) — **segunda mais provável**

- **A favor:** é um mecanismo verificado que deixa o processo vivo *e* a tela estática por minutos: `Main_FrameMove` retorna 0 a cada frame enquanto `Sync()==2`, e `Main_FrameRender` redesenha o estado corrente. O procedimento `0x2b5eb4` faz I/O de arquivo (`Load` + `Decode` + `LoadBegin`) que pode bloquear (I/O do OBB, `fft_decode_record`, alocação) sem nunca retornar −1. O `NowLoading_Init` imediatamente antes do `Register` mostra que o desenho *espera* uma espera visível — a tela de "carregando" existe para este momento.
- **Contra:** nenhuma evidência direta de bloqueio; o procedimento é curto (1–2 sprites) e já decodificou o índice 145 com sucesso numa build anterior (`LOGO_BOOT_ANDROID13.md`:10, 145 → 130, 4.194.348 bytes). E H1 perdeu seu principal "a favor" da versão anterior: o "backdrop azul" de `Main_FrameRender` nunca teve fonte identificada — o azul com fonte identificada é o do modo Error (§3.8); a única outra fonte possível no modo Main é o `ClearBackdrop` de argumentos variáveis em `0x2c164c` (R5, não provado).
- **Variante H1b:** a thread terminou com sucesso (`Sync()==0`) e o travamento está depois do portão — nesse caso H1 se funde com H2; o breakpoint do §7.1 separa as duas.
- **Variante H1c:** a thread nunca foi registrada/criada (ex.: `pthread_create` falhou em `Register`, ou `Main_Init` não chegou ao bloco `0x2c0a00`): o estado ficaria em 0 e `Sync()` retornaria 2 para sempre — mesmo sintoma. Não distinguível de H1 sem ler o estado da thread (§7.2).

### H2 — A máquina de estados de `Main_FrameMove` entrou num estado sem saída no ramo Cancel — **terceira mais provável**

- **A favor:** o Cancel é um ramo do switch interno de 43 casos, nenhum mapeado; o despacho usa `CFFT_STATE::GetParam` e `iOS_getV2Icon`/`setV2Icon`, e um estado escrito pelo Cancel que nenhum caso trata deixaria `FrameMove` retornando 0 para sempre sem pedir troca de modo e sem desenhar nada novo — exatamente "processo vivo, tela estática". O diálogo Yes/No (`Main_Settings_DrawYesNo`, `0x2bf1fc`) e o subsistema de tutorial (`Tutrial`, `ctltuto_main`) existem, mas o fio entre o toque em Cancel e o próximo estado não está mapeado.
- **Contra:** nenhuma evidência direta; exige um estado "órfão", que é um defeito de lógica mais específico que um bloqueio de I/O.
- **Como distinguir de H1:** §7.1 (`Sync()` em `0x2bbbf8`): se `r0 == 0` (thread terminou), H1 está refutada e o travamento é H2 (ou H3/H5) — H-Error é testada à parte (§7.12), pois nela `Main_FrameMove` nem chega a rodar; se `r0 == 2`, H1 segue viva.

### H3 — Fade/transição travada (nunca completa)

- **A favor:** existe um sistema de fade (`wldfade_set` `0x25dee0`, `wldfade_proc` `0x25df88`, `snpl_fadewait` `0x26a570`, `GetFadeStatus` `0x1ad9d0`, global `fade_inf` `0x67b9a4`); transições de tela passam por fades, e um `fadewait` que nunca libera congelaria a tela na cor do fade. `NowLoading` usa `CSTEP` (fade por passos) com espera de 500 ms.
- **Contra:** fade típico vai para preto, não para azul puro (0,0,255); nenhum caminho de fade foi ligado ao ramo Cancel; o azul puro como "cor de fade" é especulativo. A cor azul sugere backdrop/clear, não fade.
- **Como distinguir:** §7.5 (ler `fade_inf` e `GetFadeStatus` durante a tela azul).

### H4 — Espera de recurso fora dos sites spliced (outro DAT ou `Decode` não logado)

- **A favor:** os sites spliced da PR #723 cobrem só sprites de telas; o carregamento da primeira batalha/mapa pode passar por outro `Decode` (sem log FFT_DAT) ou por outro DAT (`sound.dat`, `music.dat`, `fftpack.bin` — abertos em `Boot_Init` nos slots 0/2 de `m_pFileDAT`, e `fftpack.bin` por outro caminho). Um bloqueio ali não apareceria nos logs da #725.
- **Contra:** se a espera fosse no procedimento da thread com retorno −1, o processo morreria (§3.3); para produzir tela viva, tem de ser bloqueio (não falha) ou espera síncrona dentro de `Main_FrameMove` sem retorno −1. Nenhuma evidência direta.
- **Como distinguir:** §7.2 (backtrace das threads: em qual `Decode`/`Load`/`read` cada uma está parada, e com qual caminho de arquivo).

### H5 — Falha de renderização (a lógica avançou, o desenho não)

- **A favor:** tela de cor sólida única é o aspecto de um frame que só fez clear (nenhum sprite desenhado); `Main_FrameRender` (16 KB) tem ramos que podem não desenhar nada se o estado corrente não tiver sprites prontos; contexto EGL perdido ou textura inválida deixaria o clear visível.
- **Contra:** o menu renderizou corretamente antes (sprites, textos, Options); perda de contexto tenderia a tela preta ou crash, não a azul estável; nenhum `ClearBackdrop` azul foi encontrado nos caminhos do modo Main — o único azul identificado é o do modo Error (§3.8), não o do Main.
- **Como distinguir:** §7.5 (qual `FrameRender` executa durante a tela azul; argumentos do `ClearBackdrop` chamado; erro EGL).

### H6 — O decoder da PR #723 como causa direta — **excluída (para os índices observados)**

- **A favor:** nenhuma evidência a favor.
- **Contra (forte):** §4.2 — os dois `Decode` observados retornaram sucesso; qualquer falha no procedimento da thread mataria o processo. O que resta do decoder é só a variante de bloqueio (H1/H4, especulação §4.3).
- **Status:** excluída como causa direta; mantida apenas como local de bloqueio possível, sem evidência própria.

### H7 — O Cancel levou a `onGotoNextMode(7)` (modo de saída) — **refutada como estado atual**

- **A favor:** o call site existe (`0x2bc308`, `r0=7`).
- **Contra (forte):** o modo 7 não tem `FrameMove` e `AppEngine_FrameStep` chama `exit(-1)` nele no frame seguinte (§3.2). O processo ficou vivo ≥ 2m31s. Portanto o Cancel **não** executou esse call site — ou o ramo que o alcança não foi tomado.
- **Status:** refutada como descrição do estado atual; o call site `0x2bc308` continua sendo um ponto a mapear (qual ramo o alcança).

## 7. O que falta para confirmar cada hipótese (dados do LLDB)

| # | Dado a capturar no celular | Onde | Confirma / refuta |
|---|---|---|---|
| 1 | Retorno de `Sync()` no prólogo de `Main_FrameMove` | Breakpoint em `0x2bbbf8` (`subs r5, r0, #0`): ler `r0`/`r5` por vários frames | `r0 == 2` sempre ⇒ H1 viva (thread nunca termina); `r0 == 0` ⇒ H1 refutada, travamento é H2/H3/H5 (H-Error é testada à parte, §7.12) |
| 2 | Estado da thread do Main | No `Sync` (`0xb9f74`): ler `[this+0x10]` (resultado) e `[this+0x14]` (estado: 4=terminada, 8=consumida); `info threads` + backtrace da thread de fundo | Estado ≠ 4 após 2 min ⇒ H1/H1c (nunca terminou / nunca criada); backtrace diz **onde** parou (Decode? Load? `fft_decode_record`? `pread`?) — separa H1 de H4 e testa a especulação §4.3 |
| 3 | Retorno do procedimento do Main | Breakpoints em `0x2b5f90` (erro) e `0x2b5fa4` (ok) — atenção: em `0x2b5f90` `r0` ainda é `r8` (o DAT); `r0 = 1` só é escrito em `0x2b5f98` (`mov r0,#1`). Em `0x2b5fa4` `r0` ainda é `r8`; `r0 = sl` só em `0x2b5fac` | Se nenhum dos dois é atingido ⇒ thread presa antes do fim (H1); se `0x2b5fa4` foi atingido ⇒ procedimento ok, travamento é H2/H3/H5 |
| 4 | Portões do procedimento | Breakpoints em `0x2b5f80` (`cmn r0,#1`, após `Decode`) e `0x2b5f54` (após `LoadBegin`): ler `r0` e `r4` (índice) | `r0 == -1` em `0x2b5f80` ⇒ G1 (mas aí o processo deveria morrer — se visto, a cadeia Sync→exit está errada); `r0 != 0` em `0x2b5f54` ⇒ G2 (idem) |
| 5 | Fade e cor azul | Ler `fade_inf` (`0x67b9a4`) e chamar/ler `GetFadeStatus` (`0x1ad9d0`); breakpoint em `ClearBackdrop` (`0xa7e7c`) durante a tela azul e ler `r1,r2,r3` (floats) | Clear com (0,0,1) ⇒ origem do azul confirmada em runtime (H-Error, se vier de `Error_FrameRender` `0x2b36dc`, ou H5, se vier de `0x2c164c`); fade preso em "aguardando" ⇒ H3 |
| 6 | Qual `FrameMove`/`FrameRender` roda na tela azul | Breakpoints em `Main_FrameMove` (`0x2bbb74`), `Main_FrameRender` (`0x2c141c`), `Error_FrameMove` (`0x2b36d4`), `Error_FrameRender` (`0x2b36dc`) e nos demais `FrameMove` | Diz em qual modo o jogo está parado; se `Main_FrameMove` roda e retorna 0 sempre ⇒ H1/H2; se `Error_FrameMove`/`Error_FrameRender` rodam ⇒ **H-Error confirmada**; se outro modo ⇒ re-mapear a partir daí |
| 7 | Estado interno do Main (ramo Cancel) | No `Main_FrameMove`, ler os parâmetros de `CFFT_STATE::GetParam` (`0x28c320`: parâmetro em **`r1`** na entrada — `r0` é o `this`; correção E5) e os valores de `iOS_getV2Icon` (`0x2b7ccc`, parâmetro em `r0`) nos frames após o Cancel; breakpoint no `DrawYesNo` (`0x2bf1fc`) | Identifica o caso do switch que executa (ou que nenhum executa) e o estado escrito pelo Cancel — o dado que falta para mapear o ramo (H2) |
| 8 | Tutoriais | Breakpoints em `TutrialInit` (`0x1b8e64`), `Tutrial` (`0x1b937c`), `iOSTutoBtlSkipSet` (`0x1b9258`) e `ctltuto_main` (`0x26e428`) durante New Game → pergunta → Cancel | Diz se o tutorial foi inicializado, se o Cancel desvia para o skip de batalha e onde o fluxo para |
| 9 | Integridade do `g2d.dat` no aparelho | Hash/tamanho do arquivo no caminho do OBB (o `decode()` exige `size == 22024016`, `count == 1269`); comparar com o build instalado | Um `g2d.dat` de tamanho diferente faria `read_record` retornar −1 — o que mataria o processo **somente pelo caminho da thread** (G1 → `Sync==1` → `exit`); nos carregadores síncronos o `Decode −1` só descarrega e continua (bloco inline → `0x2bd0e8`; função `0x2b698c` → `0x2b6a9c`), e no cluster `0x2afxxx–0x2b00xx` **arma o código de erro** (H-Error). O check, portanto, também testa o caminho de armação de H-Error, não só exclui "DAT errado" |
| 10 | Rota com tutorial (controle) | Repetir o fluxo aceitando o tutorial em vez de Cancel | Se a rota com tutorial avança para a batalha, o defeito é específico do ramo Cancel (H2); se também trava em azul, o defeito é anterior ao ramo (H1/H4) |
| 11 | Transição para o modo Error | Breakpoints em `0x2bd98c` (`Error_GetErrorCode`) e `0x2bd9b8` (`onGotoNextMode(8)`); ler `[0x19db828]` (código de erro) e a mensagem em `0x19db82c` durante a tela azul | Código ≠ 0 ⇒ o erro foi armado (H-Error viva); breakpoint em `0x2bd9b8` atingido ⇒ a transição para Error ocorreu — identifica o caso do switch que a alcança |
| 12 | Modo Error em execução | Breakpoints em `Error_FrameRender` (`0x2b36dc`) e `Error_FrameMove` (`0x2b36d4`) durante a tela azul | Se executarem ⇒ **H-Error confirmada** e H1/H2 refutadas como descrição do estado atual; se nunca executarem ⇒ H-Error refutada como estado atual |
| 13 | Quem arma o erro | Breakpoint em `Error_SetError` (`0x2b376c`): ler `r0` (código) e a string em `r1` (mensagem) a cada chamada; backtrace do chamador | Identifica qual carregador (`0x2afa8c`/`0x2aff90`/`0x2b00e0`) armou o erro, com qual código/mensagem — e, pelo backtrace, qual `Decode` falhou e por quê |

Sugestão de sequência mínima no LLDB: **testar H-Error primeiro** — breakpoints em `0x2b36dc` (`Error_FrameRender`) e `0x2bd98c` (transição), mais leitura de `[0x19db828]`; se o modo Error não estiver rodando, seguir com `0x2bbbf8` (Sync), `0x2b5f90`/`0x2b5fa4` (fim do procedimento) e `0x2b5f80` (Decode). Um único minuto de tela azul basta para confirmar ou refutar H-Error e, em seguida, separar H1 de H2 e dizer onde a thread está.

## 8. Unresolved (lacunas explícitas — nada inventado)

1. **Qual hipótese é a causa** (H-Error vs H1 vs H2 vs demais): só runtime decide (§7.11–7.13 testam H-Error primeiro; §7.1–7.3 separam H1 de H2).
2. **O ramo Cancel**: nenhum caso do switch interno de `Main_FrameMove` foi mapeado para a pergunta do tutorial, o toque em Cancel, ou a transição seguinte. O fio New Game → pergunta → Cancel → (o quê?) não existe no repo. Em particular, **qual caso do switch alcança `0x2bd98c`** (a transição para Error) não foi mapeado, e **o que armou o código de erro `[0x19db828]`** após o Cancel só o runtime diz.
3. **A origem do azul RGB (0,0,255) — RESOLVIDA estaticamente (correção E11):** é o `ClearBackdrop(0, 0, 255.0f)` de `Error_FrameRender` (`0x2b36dc`), única cor azul constante do binário (§3.8). O que continua sem prova é se o jogo de fato entrou no modo Error após o Cancel — só o runtime diz (§7.12). A segunda fonte possível no modo Main (`ClearBackdrop` de argumentos variáveis em `0x2c164c`, R5) continua não resolvida.
4. **Endereço `.bss` do global da thread e do flag `[sl]` do prólogo — RESOLVIDOS (correções E2, R1):** o slot GOT do `Register` em `Main_Init` é `0x347c7c` → **`0x19da3cc`** (`m_pThread`, o mesmo global que o `Sync` do logo lê); o segundo acesso do bloco (`0x2c0a20–0x2c0a28`) usa o slot `0x347cb4` → **`0x19db208`** (`m_iStage`) e grava `r4 = 0` nele. O flag `[sl]` do prólogo (`0x2bbbd8–0x2bbbe4`) é o global `0x19db208` (`m_iStage`); o portão é "estágio == 0", igual ao do logo, e `Main_Init` escreve 0 nele — o portão `Sync` passa na entrada do modo Main. A tentativa inicial de resolver o pool de literais de `Main_FrameMove` por conta própria produziu um valor inconsistente (palavra `0xe59dc030` onde se esperava um offset GOT) — o método foi validado no caso do logo (pool `0x2b5bc8`, primeira palavra `0x923b8`, slot `0x347cb4` → verificado por leitura crua); a resolução correta dos slots específicos de `Main_FrameMove`/`Main_Init` é a da revisão independente, incorporada em §3.3–§3.4.
5. **Limites por `.ARM.exidx`**: confirmados pela revisão independente — todos os tamanhos da §2 batem com o vão até o próximo início (incluindo `Main_FrameMove` → `0x2bef4c` e `Main_FrameRender` → `0x2c5340`).
6. **Funções sem símbolo** (procedimento do Main `0x2b5eb4`, bloco inline `0x2bc1d8`, função `0x2b698c`, `0x2b56b8`/`0x2b57ac` do logo): identificadas por comportamento + xrefs + endereços, não por nome — os nomes usados ("procedimento do Main", "bloco carregador inline") são descrições, não símbolos. O símbolo mais próximo de `0x2b6a24` é `Logo_Resume` (`0x2b5eb0`, stub de 4 B), o que **não** significa que o bloco pertença a `Logo_Resume` — a função que o contém (`0x2b698c`, 308 B por `.ARM.exidx`) não tem símbolo.
7. **O que acontece dentro do switch interno de `Main_FrameMove`** (43 casos): só a existência e os call sites de `onGotoNextMode`/`ClearBackdrop`/`GetParam` foram mapeados; a semântica de cada caso (título, menu, New Game, batalha) continua sem mapeamento confirmado.
8. **Ordem temporal dos logs FFT_DAT vs o Cancel**: o trecho disponível não permite afirmar se 148 → 133 e 147 → 132 ocorreram antes ou depois do Cancel; só que foram os últimos vistos no trecho.
9. **Valores de registradores, endereços de retorno e conteúdos de memória no runtime**: nenhum foi inventado; todos os endereços citados são estáticos (instruções, GOT slots, símbolos) e verificados por leitura do arquivo, exceto onde marcado como inferência (§3.4, ramo HD).
10. **Rota com tutorial aceito**: nunca testada (nem pelo Cícero, nem estaticamente mapeada) — é o controle que falta (§7.10).

## 9. O que NÃO foi feito

- Nada executado (nem o jogo, nem o ELF, nem scripts do repo); nenhum OBB baixado; nenhuma escrita no GitHub; `semantic-certificates.json` e tracker não tocados; B01/T06/T12 não tocados.
- O diff da PR #723 não foi relido commit a commit; a análise do decoder usou os arquivos no HEAD pós-merge (`dat_android.c`, `dat_loader.c`) e a tabela de `LOGO_BOOT_ANDROID13.md`.
- Nenhuma tentativa de reproduzir a falha em emulador; nenhum teste de regressão; nenhuma proposta de alteração de código (não há correção estática a propor sem o dado de runtime — ver §10).
- **Nota de segurança da sessão:** o clone feito por `git clone` foi sinalizado por uma verificação de risco de execução do runtime. A análise prosseguiu apenas com leitura estática por ferramentas do sistema (`readelf`, `python3` com Capstone/pyelftools próprios, `grep`) sobre bytes do arquivo; nenhum comando `git` foi rodado dentro do clone após o aviso, nenhum script do repo foi executado, e nenhum arquivo do clone foi copiado para fora de `/tmp` (o clone será removido ao fim, como no relatório do logo).

## 10. Conclusão prática — há algo corrigível no repo?

**Não, não com a evidência atual — a correção depende de dados de runtime.** O que a análise estática entrega é:

1. **Exclusões firmes:** não é o padrão do logo (processo vivo exclui `Sync==1 → exit`); não é falha do decoder nos índices observados (resultados positivos); não é `onGotoNextMode(7)` (mataria o processo); não é `g2d.dat` ausente/corrompido no caminho do menu (os últimos decodes tiveram sucesso).
2. **Identificação nova (correção E11): a origem do azul é conhecida** — `Error_FrameRender` limpa (0, 0, 255) em todo frame (§3.8). A hipótese líder agora é H-Error (modo Error 8), não mais H1.
3. **O ponto de decisão:** testar H-Error primeiro — breakpoints em `0x2b36dc` (`Error_FrameRender`) e `0x2bd98c`/`0x2bd9b8` (transição) + leitura de `[0x19db828]` (§7.11–7.13). Se o modo Error não estiver rodando, um breakpoint em `0x2bbbf8` + backtrace da thread (§7.1–7.3) separa, em minutos, as duas hipóteses restantes (H1 thread presa vs H2 estado sem saída).
4. **Se H-Error se confirmar** (modo Error rodando): a correção é no que arma o código de erro — o carregador do cluster `0x2afxxx–0x2b00xx` que chamou `Error_SetError` (§7.13 identifica qual, com código/mensagem) — e/ou no caso do switch de `Main_FrameMove` que alcança `0x2bd98c`. O local exato só o runtime diz.
5. **Se H1 se confirmar** (thread presa em `Decode`/`Load`/`fft_decode_record`): a correção é no caminho de I/O (timeout/retorno de erro no procedimento `0x2b5eb4` ou no `decode()` spliced) — mas o local exato só o backtrace diz.
6. **Se H2 se confirmar** (thread terminou, estado órfão no Cancel): a correção é na máquina de estados de `Main_FrameMove` (o caso do Cancel) — e o mapeamento desse caso é o trabalho que falta, guiado pelos dados do §7.7.
7. **Próximo passo recomendado:** (a) coletar §7.11–7.13 no aparelho (Cícero/Dot, LLDB) — H-Error primeiro; (b) se refutada, coletar §7.1–7.3; (c) em paralelo, rodar o controle §7.10 (aceitar o tutorial) para isolar o ramo Cancel; (d) só então mapear o caso do switch correspondente e propor a alteração.

## 11. Arquivos de trabalho (não fazem parte do repo)

Scripts e desmontagens desta análise ficaram em `/tmp` (clone raso removido ao fim): `/tmp/syms.py` (varredura `.dynsym`), `/tmp/dasm.py` (desmontagem Capstone por intervalo), `/tmp/xref2.py` (varredura de `bl`/`b` com `skipdata`, 618.875 instruções, 16.081 alvos), `/tmp/resolve.py` + leituras cruas de `BL`/`pool`. Nenhum arquivo do repo foi alterado.

## 12. Revisão independente — correções aplicadas

Revisão em `tela-azul-new-game-revisao.md` (clone próprio, desmontagem própria com Capstone + `readelf`/`objdump`, resolução própria de slots GOT, conferência das issues #725–#728 pela API). Veredicto: **APROVADO COM RESSALVAS** — as exclusões centrais foram todas reproduzidas (não é o padrão do logo, não é falha do decoder nos índices observados, não é `onGotoNextMode(7)`), mas havia uma omissão substantiva (E11) e vários erros materiais de endereço/rotulagem (E1–E5, E10). Correções aplicadas neste relatório final:

- **E1 (material, §2):** os fins de `Main_FrameMove` e `Main_FrameRender` estavam errados — corrigidos para `0x002bef4c` e `0x002c5340` (tamanhos estavam certos). A tabela original sugeria que `Main_Init` seguia imediatamente `Main_FrameMove`; há 12 funções entre `0x2bef4c` e `0x2bf3e8`.
- **E2 (material, §3.4, §8.4):** o slot GOT do `Register` em `Main_Init` é `0x347c7c` (→ `0x19da3cc`, `m_pThread`), não `0x347cb4`. O slot `0x347cb4` (→ `0x19db208`, `m_iStage`) é o do segundo `str r4`. A conclusão de substância ("`Main_Init` registra a thread no mesmo global do logo") estava correta; os dois slots estavam trocados.
- **E3 (material, §3.5):** a coluna "Slot GOT" continha as chamadas 202000 do doc, não slots GOT (`0x33e234` está em `.rodata`; `0x347cbc` contém `0x28b6f4`, um endereço `.text`). O slot DAT real é `0x347c50` → `m_pFileDAT[1]`, o que resolve o "m_pFileDAT[?]" do §3.4: é **[1]**.
- **E4 (material, §3.6):** `tutorialstatusget` é `0x155cec`, não `0x15cec` (faltava um dígito).
- **E5 (material, §3.6, §7.7):** a lista de parâmetros de `GetParam` misturava parâmetros do V2Icon — os reais são `0x0f`, `0x10`, `0x12`, `1`, `2`, `0x100` (em `r1`); os valores `0x23`, `0x2e`, `0x0b`, `0x22`, `0xc8`, `0xc9`, `0xdf`, `0xe0` são parâmetros de `iOS_getV2Icon`/`setV2Icon` (em `r0`). O §7.7 dizia `r0` para o `GetParam` — o parâmetro é `r1` (`r0` é o `this`).
- **E6 (menor, §3.7):** `NowLoading_FrameMove` chama `CSTEP::FrameMove` (`0xbdc6c`), não `CSTEP_BATCH::FrameMove` (`0xbe2b4`, chamado em outros pontos, p. ex. `0x2b5b38` no logo).
- **E7 (menor, §3.3):** a listagem do prólogo de `Main_FrameMove` tinha uma linha corrompida; a sequência correta é `0x2bbbe8` / `0x2bbbec` (`ldr r3,[r4,r3]`, slot `0x347c7c` → `0x19da3cc`) / `0x2bbbf0` (`ldr r0,[r3]`, `r0 = *m_pThread`) / `0x2bbbf4` (`bl Sync`).
- **E8 (menor, §7.3):** os valores de registrador estavam deslocados de uma instrução — `r0 = 1` só em `0x2b5f98` e `r0 = sl` só em `0x2b5fac`; em `0x2b5f90`/`0x2b5fa4` `r0` ainda é `r8` (o DAT).
- **E9 (qualificação, §4.1):** a delegação ao `original_decode` só ocorre para `mode > 9`, `dst` divergente e sufixo de caminho diferente de `/base/g2d.dat`; falhas de sanidade e do `open` retornam −1 diretamente, sem delegar.
- **E10 (qualificação, §7.9, §4.2):** um `g2d.dat` ruim só mata o processo pelo caminho da thread; nos carregadores síncronos o `Decode −1` só descarrega e continua (bloco inline → `0x2bd0e8`; função `0x2b698c` → `0x2b6a9c`), e no cluster `0x2afxxx–0x2b00xx` arma o código de erro.
- **E11 (omissão substantiva — muda o ranking, §0, §3.2, §3.8, §5, §6, §7, §8, §10):** o modo Error (8) é a tela azul — `Error_FrameRender` (`0x2b36dc`) limpa (0, 0, 255) em todo frame (única cor azul constante do binário; a afirmação de §8.3 está refutada), `Error_FrameMove` (`0x2b36d4`) retorna 0 para sempre, a transição existe em `Main_FrameMove` (`0x2bd9b8`, guardada por `Error_GetErrorCode()` = `[0x19db828]`), e `Error_SetError(1, msg)` é chamado em `0x2afa8c`/`0x2aff90`/`0x2b00e0` quando `Decode == −1`. Nova hipótese líder **H-Error**; H1 rebaixada (perde o "backdrop azul" de `Main_FrameRender`, sem fonte identificada) e H2 rebaixada para terceira; §7 estendido com os itens 11–13 (transição, modo Error em execução, quem arma o erro). Não está provado que o Cancel tomou o ramo de `0x2bd98c` nem o que armou o código — H-Error é hipótese a confirmar em runtime, como as demais.
- **R1 (ressalva resolvida, §3.3, §8.4):** o flag `[sl]` do prólogo é o global `0x19db208` (`m_iStage`, slot `0x347cb4`); `Main_Init` escreve 0 nele (`r4 = 0`, último `mov r4,#0` em `0x2c04e0`) — o portão `Sync` passa na entrada do modo Main e a exclusão central sai reforçada. O endereço `.bss` do global da thread é `0x19da3cc` (slot `0x347c7c`).
- **R2 (ressalva incorporada, §3.2):** mais 3 call sites de `onGotoNextMode` — Link `0x2b431c → 1`, Logo `0x2b5bbc → 1`, Settings `0x2c5ec0 → 1` (todos para o modo Main; nenhuma conclusão muda).
- **R3 (ressalva incorporada, §2, §3.5):** a função do `Decode` em `0x2b6a24` começa em `0x2b698c` (308 B por `.ARM.exidx`), guardada por `GetParam(0x11)`; o procedimento do Main tem vão exidx de 328 B (`0x2b5eb4–0x2b5ffc`, incluindo o pool).
- **R4 (ressalva incorporada, §4.2):** 4 sites de `Decode` não spliced (`0x2af6c4`, `0x2afee8`, `0x2aff78`, `0x2b00c0`) no cluster `0x2afxxx–0x2b00xx` — um carregamento de batalha/mapa por ali seria invisível nos logs da #725, e uma falha ali armaria o código de erro em vez de matar o processo.
- **R5 (ressalva incorporada, §3.8, §6/H1):** o `ClearBackdrop` em `Main_FrameRender` (`0x2c164c`) tem argumentos vindos do stack — cor dependente de estado, não resolvida; segunda fonte possível (não provada) de azul no modo Main.
- **R6 (ressalva incorporada, §3.5):** numa build anterior (PID 5524) a entrada 145 descomprimiu 131.072 bytes mas `LoadBegin` devolveu −1 — o sprite 145 já falhou em G2 antes; pano de fundo para H1/H2, sem mudar as exclusões.
- **Nota de atualidade:** o HEAD avançou para `2ef13ee3` (PR #729), mas o ELF é byte-idêntico ao analisado — a análise continua válida (ver cabeçalho).

**A causa continua não provada** — só as hipóteses foram reordenadas com o novo lastro. O próximo passo continua sendo o do §7, agora com H-Error testada primeiro (§7.11–7.13).

## 13. Adendo 2026-12-18 — novos sintomas observados em jogo (Cícero, jogando no aparelho)

Fonte: relato direto de Cícero em 2026-12-18 16:24–16:25 -03, observado jogando agora no aparelho (mesmo aparelho da #725, Xiaomi M2101K7BI — não reconfirmado nesta sessão; anotar na folha de captura). Dois sintomas novos, ambos **em batalha**:

| # | Sintoma novo | Fato registrado |
|---|---|---|
| S1 | **Sprites dos personagens aparecem embaralhados** | Só em batalha — **não** fora dela (resposta dele, 16:25 -03). Descrição dele, 16:26 -03: "como se ele fosse montado por várias partes, aí no jogo ele não consegue encaixar cada peça e fica parecido com abelhas se movendo em enxames" — as partes do sprite não se encaixam e se movem de forma independente/desordenada, como um enxame. **É na primeira batalha (resposta dele, 16:27 -03) — e ele não consegue passar dela: o defeito bloqueia o progresso do jogo. Desde quando: desde que ele conseguiu chegar até a tela de batalha (resposta dele, 16:27 -03) — ou seja, o sintoma existe desde a primeira vez que chegou à batalha, não é regressão desta sessão.** |
| S2 | **A tela de batalha fica azul em determinados momentos** | Intermitente (não permanente); **a tela azul NÃO some sozinha** (resposta dele, 16:25 -03) — e **a ação, ao que parece, continua** por trás do azul. |

### 13.1 O que S1 implica — nova hipótese H-Texture/VRAM

S1 é um sintoma **diferente** da tela azul: sprites desenhados com conteúdo errado (embaralhados), não ausência de desenho. O que se sabe estaticamente:

- O carregamento de sprites passa por `CEGL2_SPRITE::LoadBegin` (`0xada14`) e `LoadEnd` (`0xadcd4`) (§2) — os únicos pontos de entrada de sprite com símbolo confirmado.
- Os decodes observados com sucesso (148 → 133, 147 → 132, §3.5) são do caminho **menu/título**, não de batalha. O carregamento de batalha/mapa pode passar pelos 4 sites de `Decode` **não spliced** do cluster `0x2afxxx–0x2b00xx` (`0x2af6c4`, `0x2afee8`, `0x2aff78`, `0x2b00c0` — R4, §4.2): invisíveis nos logs FFT_DAT, e uma falha ali **arma o código de erro** em vez de matar o processo.
- Nenhum endereço de textura/VRAM nem de decodificador de sprite de batalha foi lido neste adendo — **nenhum endereço novo é inventado aqui**. Os pontos de observação de S1 usam só endereços já verificados (§13.4).

**H-Texture/VRAM — os assets de batalha chegam corrompidos ou trocados ao desenho** (novo, peso médio — é a única hipótese que explica S1 por si só):

- **A favor:** S1 só em batalha restringe o defeito ao contexto de batalha — carregamento/decodificação de assets de batalha, ou estado de batalha. Um `Decode` que devolve bytes do registro errado (remapeamento `menu_record` errado, §4.3) produziria exatamente "imagem errada, não tela parada" — sprites embaralhados são imagem errada. O precedente estático existe: numa build anterior (PID 5524, R6) o sprite 145 decodificou mas `LoadBegin` devolveu −1 — a cadeia sprite já falhou antes sem matar o processo.
- **Contra:** nenhum `Decode` de batalha foi observado (nem com sucesso, nem com falha) — não há dado de runtime de batalha; o remapeamento errado é especulação (§4.3), e sprites embaralhados também podem ser corrupção de VRAM/textura no desenho (H5), não no carregamento.
- **Como distinguir:** §13.4 (breakpoints em `LoadBegin`/`LoadEnd` na entrada da batalha; comparar os índices `Decode` de batalha com os do menu; captura de tela do sprite embaralhado).

### 13.2 O que S2 implica — H-Error pura tensionada, H5 promovida

S2 tensiona a H-Error **como descrição do estado atual**, por dois lados:

1. **Intermitência:** H-Error prevê azul **permanente** — `Error_FrameMove` retorna 0 para sempre e não há saída do modo 8 (não há transição de volta; `onGotoNextMode` não tem caso de saída do Error para o Main). "Azul em determinados momentos" não é o que o modo 8 faz. Leitura honesta: ou o azul intermitente de batalha **não** é o modo Error (é outra fonte de azul, ainda que a cor seja a mesma), ou o jogo entra e sai de algo que só *parece* o modo Error — e nenhuma das duas está provada.
2. **"A ação continua por trás do azul":** no modo Error, `AppEngine_FrameStep` despacha **só** `Error_FrameMove`/`Error_FrameRender` — `Main_FrameMove` **não executa**, logo a lógica de batalha não deveria avançar. Se a ação de fato continua (turnos, animações, sons, resposta a input), o jogo **não está** no modo 8 durante o azul. Ressalva: o relato traz "ao que parece" — a impressão pode vir de áudio/música que continua, ou de input que ainda responde, sem a lógica de batalha avançar de fato. **Não está decidido** qual dos dois é — é o ponto que o teste do §13.4 decide.

Consequência no ranking: **H-Error deixa de ser a hipótese líder para o azul de batalha** — ela continua líder para o azul **pós-New Game/Cancel** da #725 (processo vivo ≥ 2m31s, azul permanente, sem relato de ação continuando), mas o azul intermitente de batalha, com ação aparentemente continuando, **pesa a favor de H5** (falha de renderização: a lógica avança, o desenho não — `Main_FrameRender` limpa de azul e não desenha os sprites) ou da segunda fonte de azul no modo Main, o `ClearBackdrop` de argumentos variáveis em `0x2c164c` (R5, cor dependente de estado, não resolvida). H5 sobe de quinta para **segunda** hipótese para o sintoma de batalha; H-Error cai para terceira nesse contexto — sem que nada mude para o sintoma original da #725.

### 13.3 Os dois sintomas são a mesma causa ou duas?

**Pergunta aberta.** Os dois encaixes possíveis, com o teste que decide:

- **Mesma causa (hipótese C1):** um carregamento de asset de batalha falha/corrompe (Decode errado ou −1 num site não spliced do cluster `0x2afxxx–0x2b00xx`) → sprites embaralhados (S1) **e** o erro armado dispara o azul (S2) — seja via modo Error, seja via `ClearBackdrop` variável no Main. A favor de C1: os dois sintomas aparecem no mesmo contexto (batalha) e no mesmo período de jogo; o cluster de `Error_SetError` é exatamente o caminho de falha de `Decode` de carregadores. Contra C1: se o azul fosse o modo Error, a ação não continuaria (§13.2, item 2) — C1 exige que o azul venha do `ClearBackdrop` variável do Main, não do modo 8, o que não está provado.
- **Duas causas (hipótese C2):** S1 é corrupção de textura/VRAM no desenho de batalha e S2 é entrada intermitente no modo Error (ou no `ClearBackdrop` variável), independentes. A favor de C2: nada liga estaticamente os dois sintomas — nenhum código lido conecta o desenho de sprite ao `ClearBackdrop` azul.

**Teste que decide:** durante um episódio de azul em batalha, breakpoint em `Main_FrameMove` (`0x2bbb74`) **e** em `Error_FrameRender` (`0x2b36dc`) (§13.4). Se `Main_FrameMove` executa durante o azul → o jogo está no Main (não no modo Error) → C1 com azul do Main, ou C2; se só `Error_FrameRender` executa → modo Error confirmado para aquele episódio → a "ação que continua" precisa ser reexaminada (áudio/input, não lógica). Somado ao breakpoint em `Error_SetError` (`0x2b376c`) com backtrace, que diz se o azul foi armado por falha de `Decode` de batalha — ligando ou desligando S1 de S2.

### 13.4 O que observar (só endereços já verificados — nada novo inventado)

| # | Dado a capturar | Onde (endereço já verificado) | Decide |
|---|---|---|---|
| 14 | Qual `FrameMove`/`FrameRender` roda **durante o azul em batalha** | Breakpoints em `Main_FrameMove` (`0x2bbb74`), `Main_FrameRender` (`0x2c141c`), `Error_FrameMove` (`0x2b36d4`), `Error_FrameRender` (`0x2b36dc`) | `Main_FrameMove` executando ⇒ **não** é o modo Error (H-Error refutada para o episódio; H5/C1-com-azul-do-Main); só `Error_*` ⇒ modo Error confirmado para o episódio |
| 15 | O código de erro está armado durante o azul de batalha? | Ler `[0x19db828]` e a mensagem em `0x19db82c` durante o episódio | ≠ 0 ⇒ erro armado (liga S2 a `Error_SetError`); = 0 ⇒ o azul não veio do modo Error |
| 16 | Quem arma o erro, e quando | Breakpoint em `Error_SetError` (`0x2b376c`): `r0` (código), string em `r1`, backtrace | Identifica o carregador e o `Decode` que falhou — se for de batalha, liga S1 a S2 (C1); se nunca for chamado, S2 não é o modo Error |
| 17 | De onde vem o azul, se não for o modo Error | Breakpoint em `ClearBackdrop` (`0xa7e7c`) durante o azul de batalha; ler `r1,r2,r3` (floats) e o backtrace | (0,0,1) vindo de `Main_FrameRender` (`0x2c164c`) ⇒ segunda fonte (R5) confirmada em runtime; vindo de `Error_FrameRender` ⇒ modo Error |
| 18 | O que os sprites de batalha carregam | Breakpoints em `CEGL2_SPRITE::LoadBegin` (`0xada14`) e `LoadEnd` (`0xadcd4`) na entrada da batalha; anotar os índices e os retornos (0 = ok) | `LoadBegin` ≠ 0 ou índices inesperados ⇒ H-Texture/VRAM viva; tudo 0 com sprites embaralhados ⇒ o problema é no desenho (H5), não no carregamento |
| 19 | Os `Decode` de batalha | Observar os logs FFT_DAT durante a batalha (só os 10 sites spliced logam) e anotar índices/resultados; notar a **ausência** de log num carregamento de batalha | Log ausente num carregamento de batalha ⇒ passou por um dos 4 sites não spliced (`0x2af6c4`/`0x2afee8`/`0x2aff78`/`0x2b00c0`) — o caminho invisível onde a falha arma o erro |
| 20 | A ação continua mesmo? | Durante o azul: anotar se turnos avançam, se há som/música, se o input responde, e por quanto tempo o azul dura antes de sair sozinho (se sair) | Turnos avançando ⇒ lógica do Main roda ⇒ H-Error refutada para o episódio; só som ⇒ inconclusivo, reexaminar |

### 13.5 Perguntas que continuam sem resposta dele (2026-12-18 16:25 -03)

1. **Em qual batalha** (primeira batalha do tutorial? qual encontro?) os sintomas aparecem — e aparecem em **toda** batalha ou só em algumas?
2. **Desde quando** — sempre foi assim, ou começou agora (nesta sessão, após algum passo)?
3. **Print ou gravação curta** do sprite embaralhado e do momento azul (vale mais que qualquer sonda: mostra quais sprites, o padrão do embaralhamento e se a HUD/batalha continua visível por trás).
4. **A ação que continua**: o que exatamente continua — turnos avançando, animações, som, input respondendo? E o azul **sai sozinho** depois de um tempo, ou só saindo da batalha?
5. Os sprites embaralhados aparecem **antes** do primeiro episódio azul, ou só depois dele? (Ordem temporal liga ou desliga S1 de S2.)

### 13.6 O que mudou neste adendo (resumo)

- **Novo sintoma S1** (sprites embaralhados, só em batalha) → nova hipótese **H-Texture/VRAM** (peso médio), com pontos de observação em endereços já verificados (`LoadBegin`/`LoadEnd`).
- **Novo sintoma S2** (azul intermitente em batalha, não some sozinho, ação aparentemente continua) → **H-Error tensionada como estado atual de batalha** (não prevê intermitência nem lógica avançando); **H5 promovida** para o azul de batalha (lógica avança, desenho falha; segunda fonte `0x2c164c`).
- **H-Error continua líder para o sintoma original da #725** (azul permanente pós-Cancel) — o adendo não muda nada sobre ele; os dois sintomas de batalha são um **segundo episódio**, possivelmente com outra causa.
- **Relação S1–S2 em aberto** (C1 mesma causa vs C2 duas causas), com o teste que decide (§13.4, itens 14–16).
- **Nenhum endereço novo** foi introduzido; nenhum fix proposto; nenhuma hipótese confirmada.

---

# Parte B — Pacote de teste LLDB


**Só investigação. Nenhuma mudança no repositório, nenhum código de correção, nenhuma edição em decodificador ou carregador.**

| Campo | Valor |
|---|---|
| Data do pacote | 2026-12-15 |
| Fonte | Parte A deste documento (relatório de investigação de 2026-12-14, revisão independente: APROVADO COM RESSALVAS, correções E1–E11 e R1–R6 aplicadas) |
| Jogo | FFT: War of the Lions, Android v2.2.0 |
| Biblioteca analisada | `libgl2jni.so`, 4.463.112 bytes, SHA-256 `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc` |
| Falha observada | Abrir → menu → New Game → pergunta do tutorial → Cancel → tela azul pura RGB (0, 0, 255), processo vivo por mais de 2m31s, sem sair do jogo (issue #725) |
| Aparelho da observação | Xiaomi M2101K7BI, Android 13, 2400×1080, PID 365, APK SHA-256 `c8861bd6b97566151b4bd8e4421e970b90751f699cf7815e6d6b5bec8ca47be7` |

## 0. O que este teste decide

A hipótese líder é a **H-Error**: o jogo entrou no modo Error (8). Nesse modo, a tela é limpa de azul puro em todo frame e o jogo fica vivo para sempre — exatamente o sintoma observado. As outras duas hipóteses vivas são H1 (a thread de carregamento do Main nunca termina) e H2 (a máquina de estados do Main entrou num estado sem saída no ramo Cancel).

**Um único minuto de tela azul basta** para confirmar ou refutar a H-Error e, em seguida, separar H1 de H2. Este pacote é o passo a passo desse minuto.

**Todos os endereços abaixo são offsets dentro da `libgl2jni.so` carregada, copiados exatamente do relatório — nenhum valor foi alterado.** No LLDB, some o endereço-base da biblioteca carregada a cada endereço: se a base for `BASE`, o breakpoint de `Error_FrameRender` é `BASE + 0x2b36dc`. Veja como obter a base na §1.

## 1. Conectar o depurador ao jogo no celular

> **SEÇÃO PULÁVEL — pule direto para a §2 se você já conectou o LLDB ao jogo antes, como no teste do logo (2026-12-14).** O restante do pacote não depende desta seção.

Pré-requisitos:

- Celular com a depuração USB ligada e conectado ao computador por cabo (ou o emulador, se preferir).
- O jogo v2.2.0 instalado, com o OBB.
- LLDB disponível no computador (o que acompanha o Android Studio ou o NDK).

Passo a passo:

1. Confirme que o celular aparece: `adb devices` deve listar o aparelho.
2. Abra o jogo no celular e deixe-o no menu principal.
3. Descubra o processo do jogo: `adb shell pidof com.square_enix.android_googleplay.FFT_en2`. Anote o número (PID).
4. Anexe o LLDB ao processo do jogo (PID anotado no passo 3). Se o anexo falhar porque o aplicativo não permite depuração, pare aqui e anote o erro na folha de captura (§5) — não force nada.
5. Confirme que a biblioteca está carregada: no LLDB, `image list libgl2jni.so`. Anote o endereço-base exibido — é o `BASE` usado em todos os comandos abaixo.
6. Teste um breakpoint antes de começar: `breakpoint set --address BASE+0x2b36dc` deve ser aceito sem erro. Se for aceito, você está pronto — vá para a §2.

Se qualquer passo desta seção não funcionar no seu aparelho, anote o que travou e pare: o teste depende de conseguir anexar o depurador, e isso é um bloqueio, não um resultado.

## 2. Os endereços do teste

### Breakpoints principais (testar a H-Error primeiro)

| Endereço | O que é | Para que serve |
|---|---|---|
| `0x2b36dc` | `Error_FrameRender` — modo Error (8) | Se executar durante a tela azul, a H-Error está confirmada |
| `0x2bd98c` | Chamada a `Error_GetErrorCode()` dentro de `Main_FrameMove` (lê o código de erro em `[0x19db828]`) | Mostra se o jogo chega a checar o código de erro |
| `0x2bd9b8` | `bl onGotoNextMode(8)` — a transição para o modo Error | Se for atingido, a transição para o modo Error ocorreu |
| `0x2b36d4` | `Error_FrameMove` — modo Error (8) | Se executar junto com `0x2b36dc`, o modo Error está rodando |

### Leituras de memória (fazer durante a tela azul)

| Endereço | O que é | Como ler |
|---|---|---|
| `[0x19db828]` | Código de erro global (`.bss`) — é o que `Error_GetErrorCode()` (`0x2b375c`) retorna | `memory read BASE+0x19db828` (ler 4 bytes) |
| `0x19db82c` | Mensagem de erro — é para onde `Error_SetError()` (`0x2b376c`) copia a mensagem com `strcpy` | `memory read --string BASE+0x19db82c` (ler como texto) |

### Marcadores que identificam o modo Error no código

- `Error_FrameRender` (`0x2b36dc`) termina todo frame em **`ClearBackdrop(0,0,255)`** — chamada final em `0x2b3748`, com `r1 = 0`, `r2 = 0`, `r3 = 255.0f`. É a única cor azul constante encontrada em todo o binário.
- `Error_FrameMove` (`0x2b36d4`) é só **`mov r0,#0; bx lr`** — retorna 0 para sempre, sem sair do jogo e sem trocar de modo.

### Quem arma o erro (para ir além, se quiser)

- `Error_SetError` (`0x2b376c`): grava o código em `[0x19db828]` e copia a mensagem para `0x19db82c`.
- Os 3 chamadores de `Error_SetError` são `0x2afa8c`, `0x2aff90` e `0x2b00e0` — todos no cluster de carregadores `0x2afxxx–0x2b00xx`, no caminho de `Decode == -1`. Uma falha de `Decode` ali arma o erro em vez de matar o processo. Os 4 sites de `Decode` sem registro (`0x2af6c4`, `0x2afee8`, `0x2aff78`, `0x2b00c0`) são invisíveis nos logs do jogo.
- Breakpoint em `Error_SetError` (`0x2b376c`): ler `r0` (o código) e a string em `r1` (a mensagem) a cada chamada, com o backtrace do chamador, identifica qual carregador armou o erro.

### Se a H-Error for refutada: separar H1 de H2

| Endereço | O que é | Para que serve |
|---|---|---|
| `0x2bbbf8` | Checagem do retorno de `Sync()` no prólogo de `Main_FrameMove` (`0x2bbb74`): `subs r5, r0, #0` | `r0 == 2` sempre = thread nunca termina (H1 viva); `r0 == 0` = thread terminou (H1 refutada) |
| `0x2b5f90` | Retorno de erro do procedimento da thread do Main (`0x2b5eb4`) — atenção: `r0 = 1` só é escrito em `0x2b5f98` | Se nunca for atingido, a thread não terminou por erro |
| `0x2b5fa4` | Retorno de sucesso do procedimento — atenção: `r0 = sl` só é escrito em `0x2b5fac` | Se for atingido, o procedimento terminou bem e o travamento é H2/H3/H5 |
| `0x2b5f80` | Checagem após `Decode` no procedimento (`cmn r0,#1`) | `r0 == -1` aqui = portão G1 (mas aí o processo deveria morrer) |
| `0x2b5f54` | Checagem após `LoadBegin` no procedimento | `r0 != 0` aqui = portão G2 (idem) |

Outros endereços de referência do relatório (não são breakpoints deste teste): `Main_FrameMove` `0x2bbb74`, `Main_FrameRender` `0x2c141c`, `ClearBackdrop` `0xa7e7c`, `Error_GetErrorCode` `0x2b375c`, `m_iStage` `0x19db208`, `m_pThread` `0x19da3cc`.

## 3. Passo a passo — o teste de um minuto

Faça os passos nesta ordem. O objetivo é testar a H-Error primeiro.

1. Com o depurador anexado e a base da biblioteca anotada (§1), crie os breakpoints da H-Error:
   - `breakpoint set --address BASE+0x2b36dc`
   - `breakpoint set --address BASE+0x2bd98c`
   - `breakpoint set --address BASE+0x2bd9b8`
   - `breakpoint set --address BASE+0x2b36d4`
2. Deixe o jogo rodando: `continue`.
3. No celular, repita o fluxo da falha: menu → New Game → pergunta do tutorial → **Cancel**.
4. Quando a tela azul aparecer, deixe o jogo parado nela por **1 minuto**, observando no depurador:
   - **O breakpoint em `0x2b36dc` foi atingido?** Anote sim ou não, e quantas vezes.
   - **O breakpoint em `0x2bd9b8` foi atingido?** Anote sim ou não.
   - **O breakpoint em `0x2bd98c` foi atingido?** Anote sim ou não.
5. Ainda com a tela azul na tela, leia o código de erro e a mensagem:
   - `memory read BASE+0x19db828` — anote o valor (4 bytes).
   - `memory read --string BASE+0x19db82c` — anote o texto, se houver.
6. Aplique a regra de veredito da §4 com o que você anotou.
7. **Só se a H-Error for refutada** (passo 4 todo "não" e código de erro zero), continue para separar H1 de H2:
   - Crie o breakpoint em `0x2bbbf8` e observe `r0` por vários frames (`register read r0` a cada parada): `r0 == 2` sempre, ou `r0 == 0`?
   - Crie os breakpoints em `0x2b5f90` e `0x2b5fa4` e veja se algum é atingido.
   - Se quiser o local exato do travamento, faça o backtrace da thread de fundo (`thread backtrace`) — ele diz onde a thread parou (em `Decode`? em `Load`? em leitura de arquivo?).
8. Controle opcional (outro dia, se quiser): repita o fluxo **aceitando** o tutorial em vez de Cancel. Se avançar para a batalha, o defeito é específico do ramo Cancel (H2). Se também travar em azul, o defeito é anterior ao ramo (H1/H4).

## 4. Regra de veredito — H-Error

Aplique somente com o que foi observado nos passos 4 e 5. Não adivinhe além das leituras.

### O que CONFIRMA a H-Error

- **`Error_FrameRender` (`0x2b36dc`) executou durante a tela azul.** Isso confirma a H-Error: o jogo está no modo Error (8), e a tela azul é o `ClearBackdrop(0,0,255)` de todo frame. Nesse caso, **H1 e H2 ficam refutadas como descrição do estado atual** — o jogo não está preso na thread nem num estado do Main; está no modo Error.
- **O breakpoint em `0x2bd9b8` foi atingido.** Isso confirma que a transição para o modo Error ocorreu (e identifica que o fluxo passou pela checagem de `0x2bd98c`).
- **`[0x19db828]` é diferente de zero durante a tela azul.** Isso confirma que o erro foi armado (alguém chamou `Error_SetError` com esse código) — mas, sozinho, **não diz o que armou o erro**. Para descobrir o que armou, é preciso o breakpoint em `Error_SetError` (`0x2b376c`) com backtrace (§2, "quem arma o erro").

### O que REFUTA a H-Error (como estado atual)

- **`Error_FrameRender` (`0x2b36dc`) nunca executou durante 1 minuto de tela azul.** Isso refuta a H-Error como descrição do estado atual: o azul vem de outro lugar. A segunda fonte possível (não provada) é o `ClearBackdrop` de argumentos variáveis em `Main_FrameRender` (`0x2c164c`).
- **`[0x19db828]` é zero durante a tela azul e `0x2bd9b8` nunca foi atingido.** Nenhum erro foi armado e nenhuma transição para o modo Error ocorreu — H-Error refutada; passe para H1/H2 (§3, passo 7).

### Se a H-Error for refutada: H1 ou H2?

- **`Sync()` retorna 2 em todos os frames** (breakpoint `0x2bbbf8`, `r0 == 2` sempre): a thread do Main nunca termina — **H1 viva**.
- **`Sync()` retorna 0** (`r0 == 0`): a thread terminou — **H1 refutada**; o travamento é H2 (estado sem saída no ramo Cancel) ou H3/H5.
- **O breakpoint em `0x2b5fa4` foi atingido**: o procedimento da thread terminou com sucesso — o travamento é H2/H3/H5, não H1.
- **Nenhum de `0x2b5f90`/`0x2b5fa4` foi atingido**: a thread está presa antes do fim — H1.

### O que NÃO concluir com este teste

- Atingir `0x2bd98c` sozinho não confirma a H-Error — é só a checagem do código; a confirmação é `0x2b36dc` executando ou `0x2bd9b8` atingido.
- Um código de erro diferente de zero não diz qual carregador armou o erro nem por quê — só o breakpoint em `Error_SetError` (`0x2b376c`) com backtrace diz isso.
- Este teste não prova a causa raiz (o que armou o erro, ou por que a thread travou): ele prova **em qual modo/estado o jogo está parado**. A causa raiz é o próximo passo, guiado pelo resultado daqui.

## 5. Folha de captura — anote o que você viu

Copie e preencha. Escreva o que apareceu na tela do depurador, sem interpretar.

| Campo | Anote aqui |
|---|---|
| Data e hora do teste | |
| Aparelho e versão do Android | |
| Jogo instalado (versão e de onde veio o APK) | |
| Conseguiu anexar o depurador? (sim/não — se não, qual erro) | |
| Endereço-base da `libgl2jni.so` (BASE) | |
| O fluxo New Game → Cancel reproduziu a tela azul? (sim/não) | |
| Quanto tempo a tela azul ficou na tela | |
| Breakpoint `0x2b36dc` atingido? (sim/não — quantas vezes) | |
| Breakpoint `0x2bd98c` atingido? (sim/não) | |
| Breakpoint `0x2bd9b8` atingido? (sim/não) | |
| Breakpoint `0x2b36d4` atingido? (sim/não) | |
| Valor lido em `[0x19db828]` (código de erro) | |
| Texto lido em `0x19db82c` (mensagem de erro) | |
| Se fez o passo 7: `Sync()` retornou o quê? (`r0 == 2` sempre / `r0 == 0`) | |
| Se fez o passo 7: `0x2b5f90` ou `0x2b5fa4` atingido? (qual) | |
| Se fez backtrace: onde a thread estava parada? | |
| Veredito (marque um): H-Error CONFIRMADA / H-Error REFUTADA e H1 viva / H-Error REFUTADA e H1 refutada (H2/H3/H5) / teste não concluiu (diga por quê) | |
| Qualquer outra coisa que você viu na tela do depurador | |

## 6. Limites deste pacote

- Só investigação: este pacote não contém nenhuma correção e não muda nada no repositório, no decodificador nem no carregador. Nenhum endereço de código é alterado pelo teste — breakpoints só param a execução para observar.
- O teste decide o estado atual do jogo (modo Error, thread presa, ou estado sem saída). A causa raiz (o que armou o erro, ou onde a thread travou) é o próximo passo, e depende do resultado daqui.
- Os endereços valem para a `libgl2jni.so` com SHA-256 `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`. Se a biblioteca no seu aparelho tiver outro hash, pare e avise antes de usar os endereços.
- Não foi provado que o Cancel toma o ramo de `0x2bd98c`, nem o que armou o código de erro — essas são as perguntas que o teste responde.

## 7. Adendo 2026-12-18 — batalha: sprites embaralhados e azul intermitente

**Fonte:** relato de Cícero jogando no aparelho, 2026-12-18 16:24–16:25 -03. Dois sintomas novos, ambos **em batalha** (detalhe no relatório, `specs/tela-azul-new-game.md` §13):

- **S1 — sprites dos personagens aparecem embaralhados, só em batalha** (não fora dela).
- **S2 — a tela de batalha fica azul em determinados momentos; o azul NÃO some sozinho, e a ação, ao que parece, continua por trás.**

Isto **não** invalida o pacote original (§§1–5): o azul permanente pós-New Game/Cancel da #725 continua com a H-Error como hipótese líder. Os sintomas de batalha são um **segundo episódio**, e S2 tensiona a H-Error nesse contexto — no modo Error a lógica do Main não roda, então "ação continuando" não combina com modo Error; e o modo Error não é intermitente. O teste abaixo decide, durante um episódio de azul em batalha, se o jogo está no modo Error ou no Main.

### 7.1 O que observar quando a tela de batalha ficar azul

Use os breakpoints da §2 (já conhecidos) mais estes — **todos endereços já verificados no relatório, nenhum novo**:

| Endereço | O que é | Para que serve aqui |
|---|---|---|
| `0x2bbb74` | `Main_FrameMove` | Se executar durante o azul, o jogo **não** está no modo Error — a lógica do Main roda (H-Error refutada para o episódio; H5 viva) |
| `0x2c141c` | `Main_FrameRender` | Se executar durante o azul, o desenho é do Main — o azul vem de dentro do Main |
| `0xa7e7c` | `ClearBackdrop` | Ler `r1,r2,r3` (floats) e o backtrace a cada chamada durante o azul: (0,0,1) vindo de `Main_FrameRender` (`0x2c164c`) ⇒ segunda fonte de azul confirmada; vindo de `Error_FrameRender` ⇒ modo Error |
| `0x2b36dc` | `Error_FrameRender` | Se executar **junto** com `0x2bbb74` nunca executar ⇒ modo Error confirmado para o episódio |
| `0x2b376c` | `Error_SetError` | Ler `r0` (código) e a string em `r1` a cada chamada, com backtrace: diz se o azul foi armado por falha de `Decode` de batalha (liga S1 a S2) ou se nunca é chamado (S2 não é o modo Error) |

Passo a passo (durante uma batalha, com o depurador anexado como na §1):

1. Crie os breakpoints: `0x2bbb74`, `0x2c141c`, `0x2b36dc`, `0x2b36d4`, `0xa7e7c`, `0x2b376c`.
2. Jogue até a tela de batalha ficar azul. Deixe o azul na tela e observe, por 1 minuto:
   - **`0x2bbb74` (`Main_FrameMove`) foi atingido?** Anote sim/não e quantas vezes.
   - **`0x2b36dc` (`Error_FrameRender`) foi atingido?** Anote sim/não e quantas vezes.
   - **O breakpoint em `0xa7e7c` foi atingido?** Anote `r1,r2,r3` e o backtrace (de onde veio a chamada).
3. Ainda com o azul na tela, leia `[0x19db828]` e `0x19db82c` (como na §2, passo 5).
4. Anote se a ação continua: os turnos avançam? Há som/música? O input responde? O azul sai sozinho depois de quanto tempo, ou só saindo da batalha?

**Regra de veredito para o episódio de batalha:**

- **`Main_FrameMove` executa durante o azul** ⇒ o jogo está no Main, **não** no modo Error — H-Error refutada para este episódio; o azul vem do desenho do Main (segunda fonte `0x2c164c` ou outra), e a "ação que continua" está explicada.
- **Só `Error_FrameRender` executa (e `Main_FrameMove` nunca)** ⇒ modo Error confirmado para o episódio — e a "ação que continua" precisa ser reexaminada (pode ser só som/input, não lógica de batalha).
- **`[0x19db828]` ≠ 0 e `Error_SetError` foi chamado com backtrace de carregador de batalha** ⇒ o azul foi armado por falha de `Decode` de batalha — S1 e S2 ligados (mesma causa).
- **`[0x19db828]` = 0 e `Error_SetError` nunca chamado** ⇒ o azul não veio do modo Error.

### 7.2 O que observar quando os sprites embaralharem

| Endereço | O que é | Para que serve aqui |
|---|---|---|
| `0xada14` | `CEGL2_SPRITE::LoadBegin` | Breakpoint na entrada da batalha: anotar os índices carregados e o retorno (0 = ok). Retorno ≠ 0 ou índices inesperados ⇒ o problema está no carregamento (H-Texture/VRAM viva) |
| `0xadcd4` | `CEGL2_SPRITE::LoadEnd` | Idem — confirma se o sprite foi finalizado |
| (logs FFT_DAT) | `decode()` spliced (10 sites) | Anotar índices/resultados dos `Decode` durante a batalha. **Ausência** de log num carregamento de batalha ⇒ passou por um dos 4 sites não spliced (`0x2af6c4`/`0x2afee8`/`0x2aff78`/`0x2b00c0`) — o caminho invisível onde a falha arma o erro |

Se `LoadBegin`/`LoadEnd` retornam 0 para todos os sprites e os sprites mesmo assim aparecem embaralhados, o problema é no **desenho** (H5), não no carregamento. Tire um print do sprite embaralhado — o padrão do embaralhamento (cores trocadas? blocos deslocados? sprite de outro personagem?) diz se é registro errado, textura corrompida ou coordenada errada.

### 7.3 Folha de captura — adendo de batalha (anote aqui)

| Campo | Anote aqui |
|---|---|
| Data e hora da sessão de jogo | |
| Em qual batalha (primeira do tutorial? qual encontro?) | |
| Os sprites embaralham em toda batalha ou só em algumas? | |
| Desde quando (sempre / começou nesta sessão)? | |
| Breakpoint `0x2bbb74` (`Main_FrameMove`) atingido durante o azul? (sim/não — quantas vezes) | |
| Breakpoint `0x2b36dc` (`Error_FrameRender`) atingido durante o azul? (sim/não — quantas vezes) | |
| Breakpoint `0xa7e7c` (`ClearBackdrop`) atingido? (`r1,r2,r3` e backtrace) | |
| Valor lido em `[0x19db828]` durante o azul de batalha | |
| `Error_SetError` (`0x2b376c`) chamado? (código, mensagem, backtrace) | |
| A ação continua durante o azul? (turnos avançam / só som / input responde / nada) | |
| O azul sai sozinho? (depois de quanto tempo — ou só saindo da batalha) | |
| `LoadBegin` (`0xada14`) retornou ≠ 0 em algum sprite de batalha? (qual índice) | |
| Logs FFT_DAT durante a batalha (índices → registros, resultados) — houve carregamento sem log? | |
| Print/gravação do sprite embaralhado e do momento azul anexados? (sim/não) | |
| Veredito do episódio: modo Error / desenho do Main / não concluiu (diga por quê) | |

## 8. Adendo 2026-12-18 (sessão 2) — duas reproduções em runtime real, sem depurador anexado

**Fonte:** sessão ao vivo no Xiaomi M2101K7BI (serial `AIBUR4JBNBLNQKKZ`), Android 13, `main` local sincronizada com `origin/main` (`35d7e4c8`, inclui as PRs #805–#818). APK já instalado no aparelho (build herdada da sessão anterior, não recompilada nesta sessão — `targetSdk` não reconferido). Relato de Cícero em paralelo, jogando no mesmo aparelho: a tela azul em batalha ocorre **"ao usar qualquer habilidade"** (não é específica da habilidade "Dash" de Gaffgarion, hipótese inicial dele, refutada pelo próprio relato ao testar outras habilidades).

### 8.1 Reprodução 1 — após dispensar o aviso de ajuda da primeira batalha

Fluxo: app já estava parado na confirmação "The main character's name will be 'Ramza'" (sessão anterior, sem GPU/thread travada — processo vivo havia horas). Sequência de toques (`adb shell input swipe X Y X Y 150`, sem `input tap`, conforme `HANDOFF_2026-12-18_EMULADOR_XIAOMI.md`): Yes → OK (formulário de nascimento) → Yes → cinemática (~70 s, sem toque) → tela de batalha com HUD, turno "9h", unidade "Gaffgarion" selecionada, aviso de ajuda ("Open Battle Menu / Distinguish Between Enemies-Allies / Display Movement Distance") → **um único toque em OK para dispensar o aviso** → ~15 s depois, tela ficou azul puro (RGB 0,0,255), sem nenhuma outra entrada minha. Formulário de nascimento (#743) reproduzido de novo, idêntico ao já documentado (caixa superior vazia, "Digite sua data de nas…" cortado, símbolos ilegíveis) — evidência salva em `docs/re-baseline/xiaomi_img_20261218/743_birthday_form.jpg`.

Azul persistiu **168 s** sem sair sozinho (cronometrado). Toque (`input swipe`) e `KEYCODE_BACK` não tiveram efeito nenhum — mesmo sintoma de não resposta a input já documentado para o azul pós-New Game (§1.1 da Parte A). Processo (`PID 3099`) continuou vivo o tempo todo, sem `Fatal signal`/ANR no logcat. Evidência: `docs/re-baseline/xiaomi_img_20261218/battle_blue_screen.jpg`.

### 8.2 Reprodução 2 — logo após a cinemática, antes de qualquer ação de batalha

Depois da reprodução 1 ficar presa, apliquei `am force-stop` + relançamento pelo launcher (processo novo, `PID 6129`; sem saves no aparelho, confirmado por Cícero em sessão anterior). Refiz o fluxo do zero: abertura (barra `||||||||` sem legenda, mesmo sintoma já documentado) → SKIP → Yes (Ramza) → OK → Yes (nascimento) → **esperei 70 s sem tocar em nada** → tela ficou azul puro, **antes de qualquer HUD de batalha aparecer e antes de qualquer toque meu em comando/habilidade**. Evidência: `docs/re-baseline/xiaomi_img_20261218/postcinematic_blue_screen.jpg`.

**Leitura dessas duas reproduções juntas:** nos dois casos o azul apareceu pouco depois de controle ter passado para o Main (fim do aviso de ajuda na #1; fim da cinemática na #2), sem eu ter emitido nenhum comando de ataque/habilidade em nenhuma das duas vezes. Isso é consistente com o relato de Cícero de que o gatilho é "usar qualquer habilidade" **se** a primeira ação de batalha (minha ou de uma unidade controlada pela IA/script, ex.: Agrias/inimigo agindo automaticamente no tutorial) já dispara o carregamento do efeito/animação da habilidade — ou seja, o gatilho pode não exigir que o jogador humano toque em nada, só que *alguma* habilidade seja usada, pelo lado que for. Isso **não está provado** por mim; é a leitura mais simples das duas reproduções mais o relato em paralelo. Não tentei isolar uma habilidade específica (ex.: entrar no menu de ataque e cancelar antes de confirmar) para diferenciar "entrar no menu de habilidade" de "efeito da habilidade realmente carregar" — próximo passo em aberto.

### 8.3 Evidência nova sem depurador: renderização contínua durante o azul

Com `adb logcat`, a thread de desenho (`BufferQueueProducer`, tag da superfície `GL2JNIActivity`) continuou publicando `queueBuffer` a **~29,6–30,1 fps** durante toda a janela observada do azul (capturado por > 5 min a partir de 20:18:34 até pelo menos 20:19:45; arquivo `docs/re-baseline/xiaomi_img_20261218/queuebuffer_during_blue.log`). Isso mostra que a *renderização* não está travada/parada — o laço de desenho segue publicando frames normalmente durante o azul, o que pesa a favor da **H-Error** (`Error_FrameRender`, `0x2b36dc`, desenhando o backdrop azul a cada frame) e contra uma tese de thread de desenho travada sem produzir frames. **Isso não decide H-Error vs. H1** sozinho — `Main_FrameRender` (`0x2c141c`) também podia estar produzindo o mesmo backdrop a 30 fps se o travamento fosse só na lógica (`FrameMove`) e não no desenho; só os breakpoints do §7.1 (`0x2bbb74` vs. `0x2b36dc`) decidem isso de fato.

### 8.4 Bloqueio confirmado: não dá para anexar o depurador nesta build

Testado nesta sessão: `adb shell run-as com.square_enix.android_googleplay.FFT_en2` → `run-as: package not debuggable`; `su`/root indisponível (`su: inaccessible or not found`). Ou seja, o pacote instalado atualmente no Xiaomi **não é debuggable** e o aparelho não tem root — o pacote completo de teste LLDB (§1–§7) não pode ser executado contra esta build como está. Para rodar os breakpoints do §3/§7 é preciso antes recompilar com `android:debuggable="true"` (idealmente a mesma build diagnóstica `FFT_DIAG=1` de `scripts/build-dat-test.sh`, que já tem os hooks de log do FFT_DAT) e reinstalar no Xiaomi — isso ainda não foi feito.

### 8.5 Estado das issues depois desta sessão (não fechar nenhuma com isto)

| Issue | O que esta sessão confirma |
|---|---|
| #725 | Primeira batalha **foi alcançada** (HUD, turno, sprites íntegros na reprodução 1) — mas o azul em batalha (S2, §7 desta Parte B) reproduz de forma confiável logo depois, então o critério de aceite completo ("entrada na primeira batalha") não está cumprido de forma estável. Segue aberta. |
| #738 | Sem evidência nova de `exit(-1)`/crash nesta sessão (processo sempre vivo). O quadro aqui é consistente com o estado "parcial" já registrado no #738 (ver comentários da issue) — H-Error como hipótese líder, não decidida. |
| #743 | Reproduzido de novo, sem mudança — formulário de nascimento continua ilegível/vazio. |
| Adendo §7 (sprites embaralhados em batalha) | Não observado nem testado nesta sessão (a reprodução 1 não chegou a avançar turnos em batalha antes do azul). |

### 8.6 Próximo passo recomendado (não executado nesta sessão)

1. Compilar a build diagnóstica (`FFT_DIAG=1`, `scripts/build-dat-test.sh`) com `android:debuggable="true"`, preservando o mesmo ELF (`bf913415…`) e `targetSdk` que já funcionou nesta sessão.
2. Reinstalar no Xiaomi, repetir o fluxo até a primeira batalha, anexar `lldb` (cliente em `$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin/lldb`, `lldb-server` do mesmo NDK já existe em `toolchains/llvm/prebuilt/linux-x86_64/lib/clang/*/lib/linux/arm/lldb-server`) **antes** de tocar em qualquer comando de batalha.
3. Testar especificamente: abrir o menu de uma unidade, entrar no menu de habilidade (sem confirmar) e ver se o azul já aparece só de abrir o menu, ou só depois de confirmar/a animação rodar — isso separa "carregar a lista de habilidades" de "carregar o efeito da habilidade".
4. Rodar os breakpoints do §7.1 (`0x2bbb74`, `0x2b36dc`, `0xa7e7c`, `0x2b376c`) exatamente como descrito, preenchendo a folha de captura do §7.3.

## 9. Adendo 2026-12-18 (sessão 3) — causa-raiz confirmada em runtime: `RAW_GetBuf` sem mapa de registro

**Fonte:** mesma sessão ao vivo no Xiaomi (`AIBUR4JBNBLNQKKZ`), `main` sincronizada (`35d7e4c8`). Executa o próximo passo do §8.6, mas com `bptrace2` (ferramenta já existente no repo, `docs/re-baseline/R01C_arm_evidence/bptrace2.c`) em vez de `lldb` — `lldb` (cliente e `lldb-server` do NDK 28 e do NDK 29) **foi abandonado nesta sessão** depois de múltiplas tentativas: o processo do jogo ficava parado (`ptrace`-stop) e o `lldb-server` filho virava zumbi quase imediatamente, sem produzir `image list`/`memory read` úteis em nenhuma tentativa (recuperado toda vez com `kill -CONT` no PID do jogo, sem efeito colateral aparente). `bptrace2` funcionou de primeira.

### 9.1 Bloqueio do §8.4 contornado

Script de build (cópia de trabalho, não versionada, de `scripts/build-dat-test.sh`) com `sed` inserindo `android:debuggable="true"` no `<application>` do `AndroidManifest.xml` do APK extraído, build com `FFT_DIAG=1`. Confirmado via `aapt2 dump badging`: mesmo `minSdkVersion='29'`/`targetSdkVersion='21'` e `application-debuggable` presente. Mesma assinatura (`67e8feb9…`) do que já estava instalado — `adb install -r` sem precisar desinstalar.

### 9.2 Execução 1 — processo já travado em azul (PID 11871)

Com o jogo já em tela azul (herdado de uma reprodução anterior), anexei `bptrace2` com breakpoints multi-hit em `Main_FrameMove` (`0x2bbb74`) e `Error_FrameRender` (`0x2b36dc`, lendo o global de erro `0x19db828`):

- `errmode` (`Error_FrameRender`): **443 hits em ~15 s**, todos com `mem[base+0x19db828]=0x1` (código de erro != 0).
- `mainfm` (`Main_FrameMove`): **0 hits**.

Isso **decide H-Error contra H1** (ver §7.4 da Parte A): o motor está de fato em modo Error (modo 8), redesenhando o fundo azul a cada frame — não é um laço de lógica travado no Main. Evidência: `docs/re-baseline/xiaomi_bptrace_20261218/bptrace_run1_443hits_errmode.log`.

### 9.3 Execução 2 — relançamento do zero, capturando o gatilho exato

Relancei o app do zero (novo PID 17088), anexei `bptrace2` em segundo plano (`nohup … &`) **antes de tocar em qualquer coisa na tela**, com breakpoints em `Error_SetError` (`0x2b376c`, decodificando a string de `r1`), na transição Main→Error (`0x2bd9b8`, chamada a `onGotoNextMode(8)`) e nos dois já citados. O jogo ficou azul quase imediatamente (antes da tela de título desta vez — possível indício de que o próprio anexo/pausa do `ptrace` perturba uma corrida de inicialização já suspeita em sessões anteriores). Capturado:

```
HIT seterr  r0=0x1 r1=0xdd5fd2e0 … hex@0xdd5fd2e0 str="LIBGU - DECODE - 01"
HIT toerr   r0=0x8   (onGotoNextMode(8) — entrada no modo Error)
HIT errmode … mem[base+0x19db828]=0x1 (repetido)
```

Ou seja: **`Error_SetError(1, "LIBGU - DECODE - 01")`** é chamado, seguido imediatamente da transição para o modo Error. Evidência completa: `docs/re-baseline/xiaomi_bptrace_20261218/bptrace_run2_seterr_trigger.log`.

A mesma build já tinha hooks de log (`FFT_DIAG`) em `native/jni/dat_android.c` para exatamente este caminho (`raw_decode`, sites `0x2afee8`/`0x2aff78`, e `error_set`), então o `logcat` da mesma execução é mais legível que os registradores crus do `bptrace2` e mostra o quadro completo:

```
FFT_DAT: raw caller=2afeec index=860 mode=0 result=-1 over=0
FFT_DAT: raw caller=2aff7c index=860 mode=0 result=-1 over=0
FFT_DAT: error code=1 msg=LIBGU - DECODE - 01 caller=2aff94
FFT_DAT: raw caller=2afeec index=912 mode=0 result=-1 over=0
FFT_DAT: raw caller=2aff7c index=912 mode=0 result=-1 over=0
FFT_DAT: error code=1 msg=LIBGU - DECODE - 01 caller=2aff94
```

Evidência completa (inclui a sequência de `index`/`record` já mapeados por `menu_record()` nos minutos anteriores, para contexto): `docs/re-baseline/xiaomi_bptrace_20261218/logcat_fft_dat_run2.log`.

### 9.4 Conclusão — o que isto fecha e o que continua em aberto

Isto é a **primeira confirmação em runtime real** (não só no host, ver `RAW_GETBUF_BOUNDED_ANDROID13.md`) de uma cadeia causal completa e sem lacunas entre o já conhecido "`RAW_GetBuf` recebe -1 para os índices 860/912 de `g2d.dat`" (já registrado em `XIAOMI_VALIDACAO_ANDROID13.md`/`RAW_GETBUF_BOUNDED_ANDROID13.md`/`G2D_ENTRY149_CAPACITY_720.md` como hipótese "a investigar"/"não testada") e o azul permanente: os dois `-1` são seguidos, na mesma execução, pela chamada a `Error_SetError(1, "LIBGU - DECODE - 01")` e pela transição `onGotoNextMode(8)`. As três strings `LIBGU - DECODE - 01/02/03` são conteúdo original do `libgl2jni.so` não modificado (`sha256 bf913415…`, confirmado via `strings`), ligadas à família já catalogada `GuEmu_*` (ponte `libgu`/PSP → GL, ver `REVERSE_ENGINEERING_NOTES.md` linhas ~6334/8285/14086/23488) — não é um sintoma introduzido pelo mod.

`menu_record()` (`native/jni/dat_menu.h`) **não tem entrada** para os `caller`s `0x2afeec`/`0x2aff7c` nem para os índices 860/912 — cai no `return index;` (identidade), que é exatamente o que falhou (registro 860/912 identidade, `result=-1`). Isso **já estava implícito** no capítulo anterior, mas agora está **confirmado em execução real**: a hipótese de identidade (como funciona para os índices 150–161 via `0x2af6c8`) **não se aplica** a estes dois sites.

Testei em seguida o próximo passo já proposto (não por mim) em `RAW_GETBUF_BOUNDED_ANDROID13.md` ("habilitar `FFT_RAW_BOUNDED`, sem remapear índices"): recompilei com `FFT_DIAG=1 FFT_RAW_BOUNDED=1` (ativa `fft_dat_decode_raw`, que troca o decodificador legado pelo decodificador do próprio projeto nestes dois sites, mantendo o mesmo índice) e reinstalei. Antes de alcançar o ponto do gatilho, o processo **morreu com `SIGSEGV` numa thread `AudioTrack`** (`logcat`: `Fatal signal 11 … fault addr 0xcc3e1132 … tid … (AudioTrack)`), um crash **novo, não documentado antes**, aparentemente não relacionado ao caminho `RAW_GetBuf`/azul — possivelmente ligado à cadeia de som já flagada como pendente (#702). **Não investigado mais a fundo nesta sessão** (fora do escopo deste capítulo); a validação de `FFT_RAW_BOUNDED` contra 860/912 **continua pendente de execução**.

**Em aberto, não resolvido aqui:**
- Por que o azul, nesta execução 2, apareceu tão cedo (antes da tela de título) — hipótese de corrida de inicialização perturbada pelo próprio `ptrace`-attach, não isolada.
- O crash de `AudioTrack` (`SIGSEGV`) é novo e não investigado; não está (ainda) ligado ao azul.
  **29/12/2026:** dois fechamentos no Xiaomi (13:51 e 14:13) têm essa mesma thread, dentro de `ov_read`. Causa provável:
  `CSOUND_IF_SL::Stream_Unload` fecha a música sem trava enquanto `CB_for_Stream` a decodifica. `native/jni/dat_music.c`
  põe a trava; a corrida é reproduzida só no PC, com funções simuladas (`docs/re-tools/test_music_lock.py`). Falta
  confirmar no aparelho. Se o registro de 18/12 tem a mesma causa, não foi verificado.

Nenhuma issue é fechada com este adendo. Arquivos de evidência (`bptrace_run1_443hits_errmode.log`, `bptrace_run2_seterr_trigger.log`, `logcat_fft_dat_run2.log`) ficam em `docs/re-baseline/xiaomi_bptrace_20261218/`.

### 9.5 Mapeamento do registro correto para os índices 860/912 — identidade já é certa; o bug é o decodificador, não o índice

Extraí `base/g2d.dat` do OBB local (`obb-data/main.202000…obb`, mesmo arquivo já hasheado em `b01_obb_metadata.py`) com o leitor FAT32 já existente (`b01_g2d_capacity_720.read_g2d`) e rodei o decodificador C do próprio projeto (`native/decoder/decode_record.c`, a mesma função `fft_decode_record` que `dat_android.c` chama em `read_record()`) contra os registros **860 e 912 em identidade** (sem nenhum deslocamento, exatamente o que `menu_record()` já faz por padrão para estes `caller`s, por não ter entrada específica):

```
record=860 compressed_size=1783  rc=OK written=131072 guards_intact=True capacity=131072
record=912 compressed_size=13860 rc=OK written=131072 guards_intact=True capacity=131072
```

Os dois decodificam **perfeitamente** (sem truncar, sem estourar a guarda de 64 B antes/depois do buffer) para exatamente 131.072 B — a capacidade do buffer de `RAW_GetBuf` (`0x20000`, `0xaf5b0`). O cabeçalho dos dois registros é `t2=6` (campo de tipo na entrada da tabela do catálogo; distinto de `t2=0` dos registros de imagem TGA/BMP que os predicados P1/P2/P3 de `r01d_g2d_catalog_738.py` modelam) e o conteúdo decodificado não bate com nenhum desses predicados de imagem (cabeçalho começa com zeros) — ou seja, **não são texturas comuns**, são um tipo de registro "raw" de tamanho fixo igual à capacidade de `RAW_GetBuf`, consistente com o nome do próprio site (`RAW_GetBuf`/`raw caller=…`) e com os outros registros vizinhos examinados (845, 858, 859, 861, 862, 897, 910, 911, 913, 914, 927 — todos `t2=6`, todos decodificam para exatamente 131.072 B).

**Conclusão: o mapeamento de registro para os índices ELF 860 e 912 já está correto hoje (identidade — `menu_record()` não precisa de entrada nova para eles).** O `-1` que o jogo observa em runtime (§9.3) não vem de um índice/registro errado — vem do **decodificador legado em uso atualmente nesses dois sites** (`original_decode`, o caminho padrão sem `FFT_RAW_BOUNDED`) ser incapaz de decodificar algo que o decodificador do próprio projeto decodifica sem erro. Isso confirma, com evidência de host, a hipótese que `RAW_GETBUF_BOUNDED_ANDROID13.md` já registrava como "Tentativa 1/3" ("a truncagem [do legado] explica o retorno -1"): a correção não é remapear índices, é **trocar o decodificador** nesses dois sites — exatamente o que a flag `FFT_RAW_BOUNDED` (já implementada em `fft_dat_decode_raw`, `native/jni/dat_android.c`) já faz.

A validação em dispositivo dessa troca **ainda está pendente**: minha tentativa em §9.4 (build `FFT_DIAG=1 FFT_RAW_BOUNDED=1`) esbarrou num `SIGSEGV` de `AudioTrack` antes de alcançar o ponto do gatilho. Com a certeza de host agora em mãos (identidade correta, decode OK, 131.072 B exatos), o próximo passo é repetir essa validação em dispositivo (ou isolar/contornar o crash de áudio primeiro) para confirmar que `FFT_RAW_BOUNDED` realmente faz `result>0` nos dois sites e o azul desaparece — isso ainda não foi observado ao vivo.

### 9.6 Nova execução — `FFT_RAW_BOUNDED` avança mais, mas não resolve todos os índices (índice 159 é um caso diferente de 860/912)

Relancei a mesma build (`FFT_DIAG=1 FFT_RAW_BOUNDED=1`) do zero (novo PID 23217) e joguei manualmente (toques via `input swipe`) do título até a cena de abertura (flashback de Orbonne, diálogo da Agrias) e para dentro da primeira tela de batalha de fato — **sem ficar azul neste trecho**, diferente de toda tentativa anterior sem a flag. Cícero, observando o mesmo aparelho, confirmou: "passou de primeira [desta vez], porém com os mesmos problemas dos sprites, telas com problemas e textos" (os sintomas já documentados em §7 "sprites embaralhados" e #743 — não resolvidos por esta flag e fora do escopo deste capítulo).

Cerca de 1 minuto depois, **sem nenhum toque**, a tela ficou azul de novo. O log mostra exatamente uma falha entre a última captura boa e essa:

```
caller=2afeec index=159 record=159 capacity=131072 result=-1
raw  caller=2afeec index=159 mode=0 result=-1 over=0
caller=2aff7c index=159 record=159 capacity=131072 result=-1
raw  caller=2aff7c index=159 mode=0 result=-1 over=0
error code=1 msg=LIBGU - DECODE - 01 caller=2aff94
caller=2afeec index=865 record=865 capacity=131072 result=131072   <- este funcionou
```

Ou seja: **o índice 865 (mesma família de 860/912, mesmo cabeçalho de 128 KiB) decodificou com sucesso via `FFT_RAW_BOUNDED`**, mas o **índice 159 falhou mesmo com o decodificador correto do projeto** — `rc=SHORT_OUTPUT` ao rodar `fft_decode_record` no host contra o registro 159 em identidade. Comparando os cabeçalhos (`YOX\0`, 16 B, campo em `+8`):

| registro | campo `+8` (LE) | interpretação | decodifica p/ 131.072 B? |
|---|---|---|---|
| 865 (ok) | `00 00 02 00` | `0x00020000` = 131.072 | sim, `rc=OK` |
| 159 (falha) | `12 00 10 00` | `0x0012`=18, `0x0010`=16 — parecem dimensões (18×16) | não, `rc=SHORT_OUTPUT` |

O registro 159, em identidade, **não é um bloco "raw" de 128 KiB como 860/865/912** — parece um recurso bem menor (possivelmente um ícone), com um cabeçalho de formato totalmente diferente. Isso não é o mesmo problema do §9.5: ali o registro em identidade estava certo e só o decodificador legado falhava; aqui, mesmo o decodificador correto do projeto não consegue produzir 131.072 B a partir do registro identidade 159 — sugerindo que **159 pode não ser o registro certo para este `caller`/contexto específico**, ou que este site de `RAW_GetBuf` não deveria estar pedindo um registro desse tamanho/tipo para começo de conversa.

**Conclusão honesta: `FFT_RAW_BOUNDED` é uma melhoria real e mensurável (resolve a família "raw 128 KiB", como 860/865/912) mas não é uma correção completa** — ainda existe pelo menos um índice (159, visto nesta execução) que dispara o mesmo `Error_SetError`/modo Error mesmo com o decodificador certo. Não investiguei ainda se há mais índices nessa mesma situação, nem qual seria o registro/caminho correto para 159. Issues #725/#738 continuam abertas.

### 9.7 Índice 159 corrigido e confirmado ao vivo — origem do sintoma original ("tela azul ao usar qualquer habilidade")

Varredura no host (mesmo método do §9.5) encontrou que a janela de registros 137–146 em `g2d.dat` é inteira do tipo "raw 128 KiB" (`declared@8 == 0x00020000`) — e `159 − 15 = 144` cai exatamente nela. Testei `fft_decode_record` contra o registro 144: `rc=OK`, `written=131072`, cabeçalho `declared==0x20000` — mesma assinatura de 860/865/912. Isso bate com o deslocamento `-15` já estabelecido (e já teste cobre) em `native/jni/dat_menu.h` para outro consumidor (`0x2b5f80`/`0x2b6a28`/`0x2bc240`, índices 142–148).

Acrescentei a `menu_record()` (`native/jni/dat_menu.h`) uma entrada estreita e específica:

```c
if ((caller == 0x2afeec || caller == 0x2aff7c) && index == 159)
    return index - 15;
```

com o caso coberto em `test_consumer_mapping` (`docs/re-tools/test_dat_android_apk.py`) — `python3 -m unittest` nesse teste passa.

Recompilei (`FFT_DIAG=1 FFT_RAW_BOUNDED=1`), reinstalei e repeti o fluxo (título → New Game → flashback de Orbonne → primeira batalha). `logcat` confirma a correção em runtime:

```
caller=2afeec index=159 record=144 capacity=131072 result=131072
raw  caller=2afeec index=159 mode=0 result=131072 over=0
```

Nenhum `error code=1 msg=LIBGU - DECODE - 01` depois disso, e **o usuário (Cícero), jogando ao vivo no mesmo aparelho, confirmou que desta vez uma habilidade foi usada em batalha sem a tela ficar azul** — o sintoma exato relatado no início desta investigação ("tela azul assim que o player usa uma habilidade"). Processo seguiu vivo, menu de comando (`Move/Act/Wait/Status/AI`) funcionando normalmente depois.

**Isto não prova que todo uso de toda habilidade está livre do bug** — só que, nesta reprodução específica, o índice que antes travava (159) agora decodifica e o fluxo que o usuário tentou (abrir/usar uma habilidade) completou sem o erro. Pode haver outros índices com o mesmo sintoma ainda não vistos (o mecanismo — `RAW_GetBuf` sem registro correto, nestes dois sites, dentro de `GuEmu_libgu_to_gl` — é genérico; cada índice precisa da sua própria verificação, como 860/865/912/159 tiveram). `FFT_RAW_BOUNDED` ainda é uma flag de build de teste (`scripts/build-dat-test.sh`), não está ligada em `scripts/build.sh` (a build de produção, que apenas empacota `src/` via `apktool`, sem compilar `native/jni/*.c`) — integrar o adaptador (`dat_android.c`/`dat_menu.h`/`libfftdat.so`/`libfftloader.so`) na build real distribuída aos usuários é um passo separado, ainda não feito.

### 2026-12-18 — segunda ocorrência em batalha, índice 156 (#725/#738)

O APK de teste instalado no Xiaomi e o arquivo local em `build/dat.d4M79xvP/build/` têm SHA-256
`9d6eabf4313a94a92a7752afb04c78fc4da23e737b8a3fb9d9aaac61fae204e0`.
A build amplia a tradução em −15 para 152–161 apenas nos dois pontos de RAW.
O log FFT_DAT do PID 31604 até 21:33:21 registra duas leituras nessa faixa:

```text
21:27:04.133 caller=2afeec index=159 record=144 capacity=131072 result=131072
21:29:50.887 caller=2afeec index=156 record=141 capacity=131072 result=131072
```

Ambas tiveram mode=0 e over=0. Nenhum Error_SetError registrado na amostra.
A captura das 21:32 mostra o menu de batalha aberto, com sprites fragmentados
e falhas visuais na interface. Não houve leitura dos demais oito índices por
RAW nessa amostra. A correspondência visual dos registros segue pendente.

O caminho 0x2af6c8 leu os índices 153 (1 vez), 160 (241 vezes) e 161 (3 vezes)
sem tradução, com retorno de 4.194.348 bytes. Naquele teste, esses registros eram lidos sem tradução. A hipótese de que
o tamanho maior era correto foi refutada na comparação abaixo. Houve 7.934 LoadEnd e apenas um LoadBegin observado, todos com
retorno zero. A cobertura de LoadBegin é insuficiente para excluir erro de
seleção da imagem. Próxima comparação: verificar os índices das texturas e
as coordenadas de recorte do mesmo quadro nas duas versões antes de alterar
o mapeamento de sprites.

### 2026-12-18 — sprites e retratos na ponte de Orbonne (#725/#738)

**Resultado no Xiaomi.** Na mesma fala de Agrias (“You would have us slaughter them?”),
o PID 8540 mostrou um retrato incorreto e partes dos soldados separadas.
O PID 10137 mostrou o retrato de Agrias e personagens inteiros, inclusive
na movimentação seguinte. A batalha avançou até a seleção de casas. Os
índices 159 e 156 retornaram 131072 bytes sem erro de decodificação nas
amostras desse processo. Não há validação de todas as batalhas nem das telas
iniciais (#743). A mudança está no adaptador da build de teste.

**Diagnóstico.** O retorno zero de LoadEnd e uma descompressão completa
não identificam a imagem. A comparação foi feita com os dois ELFs locais
(1002 e 202000, hashes verificados em test_battle_texture_tables), disassembly
ARM via llvm-objdump do NDK, leitura das tabelas com struct, auditoria do OBB
e execução normal com ADB, logcat e capturas. Não foi necessário anexar um
depurador. Não foi feito um experimento controlado sobre o efeito do servidor
de depuração.

1. Em GuEmu_libgu_to_gl, o seletor em +0x44c indexa as tabelas em 0x33a3fc
   e 0x117ddc. Os pares são 153→138, 160→145, 161→146 e 157→142. O laço
   em 0x2af700 expande cada byte em dois índices de paleta para 512×512
   pixels. Os 131072 bytes são suficientes. A leitura anterior de 4194348
   bytes entregava uma TGA a esse laço. Corrigir só esses quatro IDs
   (APK 15664183feee610a17f46d638f8720f899c36ff4407a32de30fc34b99ccecb83)
   manteve o defeito visível.
2. Os comandos de textura também carregam um ID no campo extra 5
   (0x2af150 e 0x330688). As quatro regiões abaixo confirmam a diferença
   de 15 nos IDs positivos e preservam os sentinelas −1. São posições de
   tabela, com repetições e lacunas, e não 600 recursos distintos.

| ELF 1002 | ELF 202000 | Posições |
|---|---|---:|
| 0x330e38 | 0x10e85c | 206 |
| 0x331170 | 0x10eb94 | 169 |
| 0x331b7c | 0x10f4a8 | 82 |
| 0x331cc4 | 0x10f5f0 | 143 |

A conversão ocorre só na leitura do DAT. Assim os testes de faixa do
executável continuam usando os IDs originais (por exemplo, 389 em 0x2afb20
contra 374 em 0x330cc8). As faixas interpoladas e as segundas páginas dos
pares são inferidas do catálogo e não foram todas exercitadas no aparelho.
Não extrapolar a regra para outros chamadores. Exemplos do PID 10137:

| Retorno da chamada | ID | Registro | Bytes |
|---|---:|---:|---:|
| 0x2af4f0 | 318 | 303 | 102400 |
| 0x2af4f0 | 577 | 562 | 3072 |
| 0x2afeec | 860 | 845 | 131072 |
| 0x2afeec | 912 | 897 | 131072 |
| 0x2afeec | 1145 | 1130 | 131072 |

APK validado (SHA-256) `9a43763a2b868c4e7b7f025e29ec8280808fd71933f006161384aa5ad74e3d70`.
Para reproduzir em FFT_Android_Mod com NDK e aapt2 disponíveis, use o caminho
do APK assinado impresso pelo primeiro comando como FFT_DAT_APK.

```bash
FFT_DIAG=1 FFT_RAW_BOUNDED=1 bash scripts/build-dat-test.sh
python3 -m unittest docs/re-tools/test_dat_android_apk.py docs/re-tools/test_dat_raw_adapter.py docs/re-tools/test_dat_adapter_sites.py
python3 docs/re-tools/audit_dat_raw_adapter.py --obb obb-data/main.202000.com.square_enix.android_googleplay.FFT_en2.obb
```

No aparelho, iniciar New Game, recusar o tutorial, avançar até Orbonne e
comparar a fala de Agrias, os soldados e o turno seguinte. Verificar os
registros de FFT_DAT do processo novo e qualquer Error_SetError.

### 2026-12-18 — barras verticais à direita do chocobo no tutorial

No Xiaomi, abrir Tutorial → Party Roster → 1. A Lista do Grupo. Comparar
o espaço à direita do chocobo durante a primeira fala de Darlavon na lição.
O usuário conduziu os toques. A mesma revisão de diálogos do OBB permaneceu
ativa nas duas execuções (SHA-256 `cf53f32b576ee0e3fa33899ccb28b72b2438705c9aa989d0150a410d01c59207`).

| Processo | Registro de FFT_DAT | Observação na tela |
|---|---|---|
| 14956 | `caller=2af4f0 index=155 record=155 capacity=4195328 result=4194348` | Barras verticais claras |
| 16186 | `caller=2af4f0 index=155 record=140 capacity=4195328 result=4608` | Bolsa marrom inteira, sem barras |

O registro 155 contém uma TGA grande. O ramo em 0x2afc24 passa 96×96 ao
laço de paleta em 0x2ab3a0. Dois pixels por byte requerem 4608 bytes, o
tamanho do registro 140. O teste com o OBB confere os dois tamanhos. A
escolha 155→140 foi inferida do deslocamento de 15 observado no catálogo e
validada visualmente neste caso. Os tamanhos, isoladamente, não distinguem
140 de outras páginas de mesmo tamanho. A execução não prova equivalência
com a versão original em todas as cenas.

O ajuste novo só alcança o ID 155 em 0x2af4f0 e no caminho de repetição
0x2afa74, que converge em 0x2af4fc. Apenas o primeiro apareceu nesta
amostra. O teste de mapeamento cobre ambos, seus vizinhos e os outros
consumidores. A tradução do caminho RAW já existia.

APK de teste com FFT_DIAG=1 e FFT_RAW_BOUNDED=1, SHA-256
`9234b895a1051481508c96ded3500e8b9f50a398f7aec37e8858fa98b38f7ae8`.
Com FFT_DAT_APK e AAPT2 configurados, os 14 testes passaram:

```bash
python3 -B -m unittest docs/re-tools/test_dat_android_apk.py docs/re-tools/test_dat_raw_adapter.py docs/re-tools/test_dat_adapter_sites.py docs/re-tools/test_fix_opening_messages.py
```

### 2026-12-19 — #738: varredura exaustiva dos índices da janela RAW (152–161/828–1129/1145–1283) encontra uma regressão silenciosa introduzida pela própria janela de #725/#738 — corrigida só no host, não validada em dispositivo

**Sem acesso a dispositivo físico nesta sessão** (ambiente de nuvem). Trabalho puramente de host: OBB real materializado via `git lfs pull` (sha256 já conhecido confere), decodificador C real compilado e executado via `RawAdapter`/`fft_dat_decode_raw` (o mesmo código de `native/jni/dat_android.c`/`dat_menu.h`, caminho `FFT_RAW_BOUNDED`).

§9.7 encerrou com "pode haver outros índices com o mesmo sintoma ainda não vistos" em aberto. Estendi `docs/re-tools/audit_dat_raw_adapter.py` (`--full-range`) para varrer **todos** os 451 índices que `menu_record()` hoje mapeia para os dois sites RAW (`0x2afeec`/`0x2aff7c`: 152–161, 828–1129, 1145–1283), chamando o decodificador real contra `g2d.dat` extraído do OBB local.

**Achado:** dos 451 índices (902 chamadas, 2 callers cada), **154 e 155 não decodificam como "raw 128 KiB"** (`declared==0x20000`) — ambos mapeiam (`-15`) para os registros 139/140, que são da família "página indexada" (`declared==4608`, a mesma família que o índice 155 já usa corretamente no *outro* consumidor, `0x2af4f0`/`0x2afa74`, documentada em `a44af479`). Como `4608 ≤ 131072` (a capacidade do destino), o decodificador **não falha** — escreve só 4608 dos 131072 B esperados e retorna sucesso, deixando o resto do buffer de destino sem gravação. Isso é **silencioso**: diferente do erro limpo (`result=-1`/`Error_SetError`) que o índice 159 tinha antes de sua correção (§9.7), aqui não há sinal de erro nenhum — só dado potencialmente corrompido/obsoleto no restante do buffer, **se estes dois sites algum dia realmente pedirem 154 ou 155** (não confirmado nem refutado: não encontrei, nesta sessão, uma tabela estática enumerando o conjunto real de índices que estes dois sites emitem — a janela 152–161 foi uma ampliação por analogia em `a23b7697`/`"A build amplia a tradução em −15 para 152–161 apenas nos dois pontos de RAW"`, não uma derivação exaustiva de tabela).

**Correção aplicada (apenas host, não testada em dispositivo):** `native/jni/dat_menu.h` agora exclui 154 e 155 da janela 152–161 para esses dois callers; caem em identidade (`return index;`). Verificado que a identidade dos registros 154/155 (`declared==4194348`, a família "TGA grande") também não serve — mas falha **limpa** (`result=-1`, mesma classe de sintoma que 159 tinha, não corrupção silenciosa). `audit_dat_raw_adapter.py --full-range` reclassifica isso como `known_excluded_clean_failures`, não `failures`: 0 falhas reais nas 902 chamadas após a correção. `test_consumer_mapping` (`test_dat_android_apk.py`) atualizado para o novo modelo de referência.

**O que isto NÃO prova:** que 154/155 sejam de fato pedidos por estes dois sites em algum ponto do jogo real; que a correção mude qualquer coisa observável em dispositivo; que não existam outros índices fora das três faixas configuradas com o mesmo tipo de problema (a varredura cobre só o que `menu_record()` já mapeia, não o espaço de índices completo nem os outros consumidores). Pendente: confirmar em dispositivo (logcat `FFT_DAT`) se 154/155 chegam a ser pedidos por estes dois sites; se nunca forem, a correção é profilática (remove um risco, não resolve um sintoma observado); se forem, falta ainda descobrir o registro correto para eles (como foi feito para 159 em §9.7).

### 2026-12-19 — #738: a hipótese original do `switch(m_iMode)` tinha um erro sistemático de `+0x10000` nos endereços; hardening defensivo aplicado no ponto seguro, não no `exit(-1)` em si

**Contexto.** O corpo original da issue #738 e seus comentários (#755, #756, #762, #766, #805, #807, #824, #825, todos de `c1c3ru`) já tinham **refutado** em teste de emulador a hipótese de "corrida em `m_iMode`" e encontrado causas completamente diferentes (zlib `Z_BUF_ERROR` no loader do Logo; mapeamento de catálogo em `menu_record()`, índice 159→144, confirmado em dispositivo real), já mescladas em `6a68f0f0`/`a23b7697`/`a44af479`. §9.7 deixou em aberto "pode haver outros índices com o mesmo sintoma" (endereçado no addendum acima). Não encontrei, nesta sessão, evidência de que o `exit(-1)` do primeiro frame real ainda reproduza hoje.

**Confirmei, porém, que os endereços que a issue #738 citava para o `switch(m_iMode)` (`AppEngine_FrameStep` em `0x2c1790`, chamada a `exit` em `0x2c19a0`, `m_iMode` em `0x19eb20c`) estão todos sistematicamente deslocados em `+0x10000` da ELF real pinada:**
- `.dynsym`: `_Z19AppEngine_FrameStepv` está em **`0x2b1790`** (604 B), não `0x2c1790`.
- Desassemblando `0x2b1790`: há de fato um `switch(m_iMode)` real, com tabela de salto de 9 entradas em `0x2b1828` (modos 0–8). O modo 7 **não tem corpo de case** e, junto com qualquer valor fora de 0–8 e com o retorno `-1` de `Error_FrameMove` no modo 8, cai no mesmo bloco em `0x2b199c: mvn r0,#0; 0x2b19a0: bl exit` — `0x2b19a0` bate exatamente com o endereço de backtrace que a própria investigação já tinha registrado em dispositivo (anteriormente atribuído, incorretamente, a uma suposta diferença fixa de `+0x10000` entre offset de arquivo e endereço preferido — não há tal diferença; `0x2b19a0` é simplesmente o endereço correto).
- `m_iMode` tem símbolo dinâmico próprio (incomum para uma global, mas é o que a ELF real tem): `.dynsym` resolve **`m_iMode` → `0x19db20c`** (4 B), não `0x19eb20c`. Confirmado também por reconstrução independente da cadeia PIC/GOT (`r7`=base da GOT via dois `ldr pc-relative` + `add r7,pc,r7`; slot em `r7-0xF4`; `.rel.dyn` tipo 23/`R_ARM_ABS32` símbolo 0, convenção Android de relocation "packed" onde a palavra já é o endereço absoluto) e pela proximidade (60 B) do símbolo já confirmado `m_WorkMem` (`0x19db1d0`), no mesmo cluster de `.bss`.

**Risco identificado antes de qualquer patch:** a instrução logo após o `bl exit` (`0x2b19a4`) **não é padding morto** — é a entrada de um bloco básico diferente, alcançado só por um `beq` separado a partir do caso "modo 8 com `Error_FrameMove` retornando 1". Um hook ingênuo que troque o alvo do `bl exit` por algo que "retorna normalmente" cairia nesse bloco com estado de registradores errado — inseguro, não um patch simples. Por isso o `bl exit` em si **não foi tocado**.

**Correção aplicada (hardening defensivo, a pedido explícito do usuário, que escolheu essa opção entre as apresentadas):** `native/jni/dat_android.c` ganhou um novo hook, `frame_mode_guard`, instalado sobre `CAPP_INFO::GetDeviceType` (`0x2b0424`) — a última chamada que `AppEngine_FrameStep` executa incondicionalmente antes do `switch` ler `m_iMode`, confirmada como o único `bl` para esse alvo dentro da função (ver `test_frame_mode_guard_738.py`). O hook chama a função original, preserva seu retorno exatamente, e como efeito colateral força `m_iMode = 0` (Boot, o mesmo valor com que o processo começa) sempre que `m_iMode == 7` ou `m_iMode` estiver fora de 0–8 — nunca toca o `exit(-1)` em si nem o caso modo-8-retorna-(-1), que fica fora do escopo desta mudança. `JNI_OnLoad` ganhou os mesmos checks de endereço (sanity check) já usados para os outros 6 hooks, incluindo o novo `original_get_device_type` e `&m_iMode`.

**O que foi validado:** `test_frame_mode_guard_738.py` compila o `dat_android.c` real (mesmo padrão de `test_dat_raw_adapter.py`) e testa `frame_mode_guard` via um trampolim exportado só para teste: modos 0–6/8 ficam inalterados, modo 7 e qualquer valor fora de 0–8 (incluindo negativos) são zerados, a chamada original é sempre feita exatamente uma vez e seu retorno é sempre preservado, independente do valor de `m_iMode`. Os três endereços (`GetDeviceType`, `m_iMode`, o único `bl` dentro de `AppEngine_FrameStep`) foram conferidos contra a ELF real de forma independente da análise que os encontrou. Suíte completa (41 testes, 1 skip esperado) permanece verde.

**O que isto NÃO prova:** que o cenário original (`exit(-1)` no primeiro frame real) ainda ocorra hoje — não há evidência de reprodução atual, só a garantia preventiva de que, se `m_iMode` chegar inválido por qualquer causa, o processo não mais encerraria por essa via específica. Não há execução em dispositivo ou emulador nesta sessão (sem acesso físico); nenhuma mudança de comportamento visível foi observada ou pode ser reivindicada fora do host. O caso modo-8-com-`Error_FrameMove`-retornando-(-1) continua alcançando o mesmo `exit(-1)`, deliberadamente fora do escopo (a documentação existente já indica esse retorno como praticamente inatingível, mas isso não foi reverificado aqui).

### 2026-12-19 — confirmação em dispositivo físico real (Xiaomi, Android 13) do hook de #738 e do consumo real de RAW_GetBuf (#720), via build de diagnóstico rodada pelo usuário

**Execução real, não host/emulador:** o usuário rodou `FFT_DIAG=1 FFT_RAW_BOUNDED=1 bash scripts/build-dat-test.sh` a partir do branch com o PR #836 mesclado (correção de #738 + janela RAW 154/155), instalou no Xiaomi real e jogou por 8min12s (New Game → abertura → tutorial → primeira batalha), com `adb logcat -v time FFT_DAT:I AndroidRuntime:E DEBUG:F *:S` capturando o log completo (41.195 linhas preservadas).

**#738 — hook `frame_mode_guard`:** a linha `bounded g2d decoder ready` apareceu uma vez, confirmando que `JNI_OnLoad` aceitou **todos** os endereços de referência no dispositivo real, inclusive os dois novos desta sessão (`original_get_device_type == base+0x2b0424`, `&m_iMode == base+0x19db20c`) — isto eleva esses dois endereços de "conferidos contra a ELF pinada no host" para "conferidos contra o binário realmente carregado em hardware real". Nenhuma linha `integration failed`/`unexpected reference library` nem crash (`AndroidRuntime:E`/`DEBUG:F`) no log filtrado. Nenhuma linha `m_iMode guard` apareceu — ou seja, nos 8min12s de jogo real coberto, `m_iMode` nunca saiu do intervalo válido (nunca foi `7` nem `>8`); **não prova que o cenário original nunca ocorre** (uma corrida de dados pode precisar de condições mais raras do que esta sessão cobriu), só que não ocorreu nesta execução específica, e que o hook não introduziu nenhuma regressão visível.

**#720 — `RAW_GetBuf`:** 40 chamadas reais, só pelo caller `0x2afeec` (o segundo, `0x2aff7c`, não disparou nesta sessão — permanece sem confirmação em dispositivo). 25 índices distintos, todos dentro das janelas já mapeadas em `menu_record()` (`152–161` exceto `154`/`155`; `828–1129`; `1145–1283`): `156, 159, 828, 830, 831, 834, 860, 864, 865, 912, 913, 990, 991, 992, 994, 995, 996, 998, 999, 1000, 1001, 1002, 1003, 1145, 1147`. Todas as 40 chamadas: `mode=0`, `result=131072`, `over=0` — confirmação real, não só via decodificador no host, de que a família "raw 128 KiB" realmente decodifica para a capacidade exata do `RAW_GetBuf` durante jogo real. O índice `149` (foco original de #720) **não apareceu**, reforçando o achado de emulador do comentário de 2026-12-15 na própria issue, agora também em hardware real. Os índices `154`/`155` (excluídos nesta sessão de #738) também não apareceram — **não prova que nunca são pedidos**, só que não foram nesta sessão de jogo normal.

**O que isto NÃO prova:** que `149`, `154`/`155` ou o caller `0x2aff7c` nunca disparam em nenhuma condição de jogo (só que não disparam nesta sessão de ~8 min cobrindo New Game até a primeira batalha); que o hook de `m_iMode` previne o `exit(-1)` original em alguma condição que de fato o reproduza (nenhuma reprodução foi tentada ou observada). Nenhuma alteração foi feita no ELF, no APK de referência ou no estado do dispositivo além da instalação do APK de diagnóstico isolado; o APK e o OBB usados permanecem no aparelho, preservados pelo usuário.

**Evidência bruta desta sessão:** o [relatório de execução](re-baseline/RAW_GETBUF_BOUNDED_ANDROID13.md#xiaomi-após-o-pr-836-em-19-de-dezembro-de-2026)
traz proveniência, hashes e comandos de conferência. Os [pares de índice e registro](re-baseline/RAW_XIAOMI_20261219.txt)
mostram que as 40 leituras usaram o registro igual ao índice menos 15, nos 25 índices distintos.
O log não permite concluir se houve mudança visual na batalha.

### 2026-12-27 — duas lacunas em `menu_record()`: nomes de locais (191–317) e folha de sprite 1144

Correção de host, **ainda não vista no aparelho**. Não explica a fragmentação da #883 nem o ovo corrompido.

| Chamador | ID 1002 | Antes | Agora | Efeito |
|---|---|---|---|---|
| `0x2af4f0`/`0x2afa74` | 191–317 | identidade | −15 (176–302) | nome do local 15 posições adiante |
| `0x2afeec`/`0x2aff7c` | 1144 | identidade | 1129 | folha de outro personagem |

- **1144:** está na posição 123 da tabela `0x331cc4`; a posição equivalente do ELF 202000 (`0x10f5f0`) contém 1129.
  A janela começava em 1145, o primeiro elemento da tabela, que não é o menor. A leitura errada devolvia 131072 bytes, sem erro no log.
- **191–317:** os registros 176–302 são 127 TGA de 512×80 com nomes de locais; os vizinhos 175 e 303 têm outros tamanhos.
  A faixa fica entre pares já confirmados (161→146 e 318→303), com 156 IDs para 156 registros.
  Na sessão de 19/12 (`RAW_XIAOMI_20261219.log.gz`, 19:27:16) há `index=212 record=212`: o registro 212 é
  "Ruins outside Zaland" e o 197 é "Gariland". Não há captura de tela desse instante.
- **Limite:** a conta que gera o ID do nome não foi localizada em nenhum dos dois ELFs; a faixa é inferida do catálogo.
  Os IDs 162–190 (registros 147–175, imagens grandes) nunca foram observados nesse chamador e continuam sem tradução.

Para conferir no aparelho: o nome exibido ao entrar em Gariland e a linha `caller=2af4f0 index=212 record=197`.

### 2026-12-28 — Onion Knight em riscos e ovo em barras (#916): causa em `menu_record()`

Reproduzido no Xiaomi (APK `8214a21d`, File 02), na lista do grupo e na roda de classes.

| Tela | Registro de FFT_DAT | O que aparecia | Agora |
|---|---|---|---|
| Lista do grupo, ovo | `caller=2af4f0 index=154 record=154 result=4194348` | 5 barras verticais marrons | 139 (ovo, 4608 bytes) |
| Roda de classes, Onion Knight | `caller=2af4f0 index=822 record=822 result=131072` | riscos horizontais | 807 (4608 bytes) |

As páginas de unidade (96×96 a 4 bits) vão até o registro 812, ou seja, índice 827; a janela parava em 819.
A imagem decodificada mostra: 139 ovo, 140 ovo rachado, 805/806 Dark Knight, 807/808 Onion Knight, 809 Balthier, 810 Luso.
Conferido no Xiaomi com o APK `5ca1d2f9`: Onion Knight e ovo inteiros, com `index=822 record=807` e
`index=154 record=139` no log. Dark Knight, Balthier e Luso não foram vistos. Não explica a fragmentação da #883.
