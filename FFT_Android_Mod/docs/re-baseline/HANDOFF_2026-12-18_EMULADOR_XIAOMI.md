# Handoff 2026-12-18 — validação em emulador e Xiaomi (#702 #720 #725–#728 #732 #738 #743)

Documento para outro agente retomar o trabalho sem depender da conversa original. Tudo abaixo vem de comandos executados; hipóteses estão marcadas. **Nenhuma issue foi fechada.** Leia `AGENTS.md` antes (protocolo Reflexion, máx. 3 tentativas por hipótese).

## 1. Estado das issues

| Issue | Estado | Evidência | O que falta |
|---|---|---|---|
| #738 (exit(-1) no 1º frame) | parcial | `R01C_R738_SYNC_CAUSA.md`, `R01D_R738_MAIN_CATALOGO.md`, `R01E_R738_ADAPTADOR_ARM32.md`. Causa imediata em ARM32/TCG: Logo (ELF entrega N-32 B ao zlib em `0xb6244`) e Main (índice 145 ↔ registro 130, −15). Com o adaptador do PR #719 o jogo sobrevive ≥384 s no emulador. | Validar no Xiaomi sem o ajuste de registrador. A hipótese original "corrida em `m_iMode`" foi **refutada no emulador** (default do switch: 0 hits). |
| #702 (slot de som 0x34615c / BL 0x2bf008) | parcial | Slot = `base+0x19dd0d0` confirmado em runtime (emulador x86 e ARM32). No Xiaomi (build diag): `SysSE_Play GetParam(40)=1` e `chkSeDouble caller=2b2bb0 result=0` apareceram no log. | Relato do usuário: ouviu áudio na abertura/cinemática (**relato, não medição**). Falta cadeia de chamadas/efeito formalizados e confirmar o contexto do log. |
| #720 (consumidor de g2d.dat 149) | parcial | `G2D_ENTRY149_CAPACITY_720.md`, `G2D_BOOT_CALLERS_720.md`. Só o registro 149 excede m_WorkMem. Nenhum consumidor de 149 demonstrado. | Sites `RAW_GetBuf` (`0x2afee8`/`0x2aff78`, buffer 131.072 B, decoder legado) e `0x2b00c0`; identidade de m_WorkMem em 8/12 sites. |
| #743 (formulário de nascimento ilegível) | pendente | `BIRTHDAY_FORM_ANDROID13.md`, `XIAOMI_VALIDACAO_ANDROID13.md`. Reproduzido no Xiaomi com a build 7d8b1c7d. A hipótese "BLs legados fora do adaptador (0x2af6c4/0x2b00c0)" foi **refutada** para essa rota (formulário idêntico com 0x2af6c4 restaurado). | Causa desconhecida. |
| #725–#728, #732 | pendentes | #725: aparelho/SHA/PID, New Game e abertura confirmados na build 7d8b1c7d. | Primeira batalha e primeira interação **nunca foram alcançadas** em New Game. #726/#727/#728/#732 dependem disso. |

## 2. Ambiente (hospedado em `/var/tmp/fft-emu`, disco raiz; `/home` está quase cheio — não escrever artefatos grandes lá)

- SDK `/var/tmp/fft-emu/Sdk` (adb em `platform-tools/adb`; `~/Android/Sdk` é link simbólico). NDK r28c em `Sdk/ndk/28.2.13676358`.
- AVDs mantidos: `fft30` (x86_64 API 30, KVM, tradução ARM→x86) e `fft23arm` (API 23 armeabi-v7a, TCG 1 vCPU, emulador antigo em `Sdk-old`, `setenforce 0`, /data 3 GB). Os AVDs arm64 foram apagados (não funcionavam em host x86).
- Tracer ptrace próprio: `FFT_Android_Mod/docs/re-baseline/R01C_arm_evidence/bptrace2.c` (gdb/lldb refutados). Em 1 vCPU o tracer por quadro causa ANR do sistema.
- Instalar o APK no emulador: `adb install --abi armeabi`. OBB: `chown media_rw:ext_obb_rw` e `chcon media_rw_data_file` (ver `EMULATOR_REPRO_738_743.md`).
- Build diagnóstica: `scripts/build-dat-test.sh` com `ANDROID_NDK_HOME`; os caminhos de `/home/c1c3ru` não existem aqui (usar `/usr/bin/{apktool,zipalign,apksigner}`, `--use-aapt2 --aapt /usr/bin/aapt2`). Em Android 6 o loader do adaptador (`ANDROID_DLEXT_RESERVED_ADDRESS_RECURSIVE`, minSdk 29) **não carrega**; houve um loader experimental fora do repo (`R01E_arm_evidence/dat_loader_api23d.c`).
- **Nunca** use `pkill -f` (casou com a própria linha de comando e matou o shell). Use `adb emu kill`.
- Hook de leitura do harness bloqueia PNG grande: converter com `convert x.png -resize 540x -quality 70 x.jpg` e ler o JPG.

## 3. Aparelho físico (Xiaomi M2101K7BI, Android 13, serial `AIBUR4JBNBLNQKKZ`, 1080×2400, jogo em paisagem 2400×1080)

- **Toque:** `input tap` é ignorado pelo jogo. Usar `adb -s AIBUR4JBNBLNQKKZ shell input swipe X Y X Y 150`. Coordenadas = (posição na captura de 540 px) × 4,444. **Não tocar durante a cinemática** (gerou ANR).
- O usuário confirmou que **não há saves** no aparelho.
- App `com.square_enix.android_googleplay.FFT_en2`, OBB 202000 em `/sdcard/Android/obb/<pkg>/` (sha256 `ca56bc16…70e3`, igual ao `FFT_Android_Mod/obb-data/`, que serve de backup).
- Histórico de instalações: (a) build 7d8b1c7d (`targetSdk 21`, 4 hooks) — a original do aparelho; (b) build 85a920ad (6a071c99 + correção de `fft_diag_install`, `targetSdk 29` por efeito do aapt2); (c) build 4633cf5a (mesma `libfftdat.so` da (b), manifesto com `targetSdk 21`), instalada via `pm uninstall -k` + `adb install` porque `install -r` recusa downgrade de targetSdk (`-26`). Mesma assinatura (cert SHA-256 `67e8feb9…c74c`).

## 4. Resultados no Xiaomi (observados)

- Build 7d8b1c7d/85a920ad (targetSdk 21/29): título → diálogo do tutorial (Cancel) → abertura sem legenda (barra `||||||||`) → SKIP → "main character's name will be Ramza" (Yes) → **formulário de nascimento quebrado** (caixa superior vazia, "Digite sua data de nas…" cortado, símbolos ilegíveis) → OK → No/Yes sem texto → Yes → pergaminho → cinemática de vídeo (~2 min 50 s) → **tela azul sólida permanente** (processo vivo, sem crash, toque e BACK sem efeito; 2 de 2 execuções sem toques). Antes do azul, `RAW_GetBuf` pediu `g2d.dat` índices 860/912 (e 990 em outra execução) e recebeu `-1` (`over=0`).
- Build 4633cf5a (targetSdk 21): a execução desta rodada levou ao **modo Tutorial** (lições de jobs), e **não** ao New Game/formulário/cinemática; causa do desvio **desconhecida**. **Isso significa que a tela azul NÃO foi reavaliada com targetSdk 21. Não se pode afirmar que targetSdk 29 era o confundidor.** No Tutorial, HUD e falas em EN legíveis; a lista "Dio / As Trevas / Dark Arts / Demon Magicks" mistura PT-BR e EN, e falas aparecem com prefixos repetidos sobrepostos (causa não investigada: tradução, layout ou fonte).
- Os carregadores sem remapeamento (`0x2af4f0`, índices 765–800, 4.608 B cada) usam `record = index`. Hipótese **não provada**: texturas pequenas de texto/HUD vindo do registro errado por numeração de versão.

## 5. PRs

Mergeados na `main`: #754, #755, #756, #759, #762, #763, #766, #805, #807. **#808 foi mergeado pelo usuário (14:47) com os commits `7c639ff1` e `4950f4b8`, mas SEM o commit `c8773e10`** (branch `origin/xiaomi-validacao-android13`). Desde então, outra sessão (#811–#814) já reconstruiu manualmente o texto da seção 8 de `XIAOMI_VALIDACAO_ANDROID13.md` e os JPGs (`xiaomi_img/e_tut.jpg`, `e_scene.jpg`) diretamente na `main`, anotando que os scripts originais de `c8773e10` "não recuperados nesta retomada". **Atualização desta sessão:** comparado byte a byte `origin/main` vs `origin/xiaomi-validacao-android13` (`git merge-base --is-ancestor c8773e10 origin/main` = não) — só os dois scripts (`docs/re-tools/xiaomi/flow2.sh`, `x.sh`) continuavam ausentes (texto e imagens já idênticos); restaurados verbatim de `c8773e10` (`diff` vazio) nesta sessão. A branch `worktree-re-702-720-743` (commit `6a071c99`, de outra sessão) **não** é da `main`; não dar push nela. Dois defeitos nesse commit: `fft_diag_install()` nunca era chamada (corrigido no #808).

## 6. Próximos passos sugeridos (ordem)

1. ~~Conferir os checks do #808 (commit `c8773e10`) e mergear se todos passarem.~~ **Feito**: #808 já mergeado; o texto/imagens de `c8773e10` já estavam na `main` via #811–#814; os dois scripts que faltavam foram restaurados nesta sessão.
2. No Xiaomi, voltar ao título e iniciar **New Game** com a build 4633cf5a, registrando se aparece o diálogo "tutorial?" e se o formulário fica legível com `targetSdk 21`. Perguntar ao usuário se prefere tocar manualmente. Entender por que o fluxo foi ao Tutorial.
3. Se a tela azul persistir após a cinemática: rotear `0x2afee8`/`0x2aff78` (`RAW_GetBuf`) pelo adaptador com mapa verificado ou apenas logar o retorno do legado. Não inventar mapa de índices.
4. Para o texto/HUD: comparar o conteúdo dos registros 765–800 do OBB com o que o ELF espera (só números/hashes; **não publicar assets nem payloads**).
5. Só depois: #726 (Settings durante a partida), #727 (áudio, controles, animações), #728 (salvar/recarregar em slot livre) e consolidar em #732.
6. Comentar nas issues com o estado real e só fechar com evidência de cada item do aceite.

## 7. Limites que valem para qualquer conclusão

Emulador (Android 6/11, TCG/tradução, SELinux permissivo) ≠ Xiaomi/Android 13: não alegar equivalência. #725–#728 e #732 exigem aparelho físico. Não publicar OBB/APK/payloads; commitar só docs, scripts e JPG pequenos.
