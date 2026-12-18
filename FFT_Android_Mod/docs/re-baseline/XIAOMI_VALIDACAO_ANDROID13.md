# Xiaomi M2101K7BI / Android 13 — validação do 6a071c99 (call sites + hooks FFT_DIAG)

Nenhuma issue é fechada. **#725–#728/#732 NÃO estão concluídas** (ver seção 6). Imagens: `xiaomi_img/` (JPG reduzidos). Logs completos e APKs ficam em `/var/tmp/fft-emu/artifacts/xiaomi/` (não versionados).

## 1. Alvo e estado inicial

- Aparelho: Xiaomi M2101K7BI (serial AIBUR4JBNBLNQKKZ), Android 13. Nenhum emulador iniciado. Sem saves (declarado pelo usuário).
- Instalado antes: APK `7d8b1c7d…9b3c` (versionCode 1002, minSdk 29, **targetSdk 21**, cert SHA-256 `67e8feb9…c74c`, "CN=Android Debug"); OBB 202000 `main.202000.…obb`, 815.622.218 B, hash `ca56bc16…` (conferido pelo usuário/sessão anterior; aqui só o tamanho foi reconferido).
- Branch: `origin/worktree-re-702-720-743` tinha apenas o commit **6a071c99** além da main (`git log origin/main..origin/worktree-re-702-720-743`); cherry-pick em branch própria `xiaomi-validacao-android13` (base `origin/main` 5b954ae6). Nenhum push naquela branch.
- Teste: `docs/re-tools/test_dat_adapter_sites.py` com o venv `/var/tmp/fft-emu/venv-r01`: **1 teste, OK** (14 BLs para `CFILE_DAT::Decode`; 12 no adaptador + 2 `RAW_GetBuf` legado). Cobertura estática apenas.

## 2. Defeito encontrado no 6a071c99 (corrigido aqui)

`fft_diag_install()` (dat_diag.c) **nunca era chamada**: com `FFT_DIAG=1` o APK compilava, mas nenhum hook diag era instalado (1ª execução: zero linhas `FFT_DIAG`). Correção mínima neste PR: `#ifdef FFT_DIAG fft_diag_install(base); #endif` em `JNI_OnLoad` (`native/jni/dat_android.c`). Confirmado: após a correção, logcat mostra `patched site=2afee8, 2aff78, 2b2838, 2b2bac, 2b2b98`.

## 3. Build e instalação

- `FFT_DIAG=1 ANDROID_NDK_HOME=/var/tmp/fft-emu/Sdk/ndk/28.2.13676358 bash scripts/build-dat-test.sh`, feito numa **cópia** do projeto em `/var/tmp/fft-emu/artifacts/xiaomi/proj` (só `scripts/env.sh` ajustado: `BUILD_TOOLS=/usr/bin`, `apktool --use-aapt2 --aapt /usr/bin/aapt2`, como em G2D_BOOT_CALLERS_720). `build/` de referência intocado; `sha256sum -c` do ELF passou (bf913415…).
- APKs: sem a correção `fc77df88…e18a` (não é o testado); **testado: `85a920ad25c78e6433c9ce1aad383278e691195378a46b2923a30af186c48f98`** (com a correção de 2). Não é bit a bit comparável ao APK anterior (apktool 2.7.0 vs 3.0.3).
- Assinatura: certificado do APK puxado do aparelho e do novo, ambos SHA-256 `67e8feb91a773694f555f88702545f66a7e661edf07cf64a5a6140a60878c74c` -> **igual**; `adb install -r` OK; OBB continuou presente (mesmo tamanho).
- **Desvio/confundidor:** o apktool 2.7.0 gera **targetSdk 29** (instalado era 21). Tentativa de forçar 21 (`uses-sdk` no manifest) gerou APK `910f5b6b…` que o Android recusou (`-26: new target SDK 21 doesn't support runtime permissions but the old target SDK 29 does`) depois que o de target 29 estava instalado; para voltar a 21 seria preciso desinstalar (risco ao OBB) e não foi feito. Todas as medições abaixo são com targetSdk 29.

## 4. Resultados de execução (aparelho)

Fluxo (toque com `input swipe X Y X Y 150`): título -> menu (New Game) -> diálogo do tutorial -> Cancel -> abertura ('||||||') -> SKIP -> "Ramza" Yes -> formulário -> OK -> confirmação No/Yes -> Yes -> pergaminho/pena -> **cinemática de vídeo (~2 min 50 s, imagens b09–b12)** -> **tela azul sólida**.

| Passo | Observação | Evidência |
|---|---|---|
| Formulário de nascimento | **Idêntico à linha de base** (caixa superior vazia, "Digite sua data de nas…" cortado, símbolos ilegíveis) com `0x2af6c4` restaurado e hooks diag ativos | `xiaomi_img/b06.jpg` vs `$CLAUDE_JOB_DIR/tmp/xiaomi/s8_small.jpg` |
| Chamadores `FFT_DAT` | `2b5658` idx 3/4/5; `2b5f80` 145->130; `2bc240` 148->133; `2b6a28` 147->132; **`2af6c8` idx 160 (ao recusar tutorial/abrir formulário) e 153 (após Yes)**, todos `result=4194348`; depois `2af6c8` idx 161 (11:28:01) | logcat run 1 |
| `0x2b00c0` | **Não disparou** em nenhuma observação | ausência de linha |
| `RAW_GetBuf` (diag) | Só no fim da cinemática, imediatamente antes do azul: `raw begin caller=2afeec index=860` e `index=912` (g2d.dat, `mode=0`) -> **`result=-1` (nos dois, em ambos os BLs 2afeec e 2aff7c)**; `over=0` | logcat run 1, 11:28:01.8 |
| chkSeDouble / GetParam(40) | `GetParam(40)=1`; `chkSeDouble result` 0 (um 1 em 11:24:29.284); caller `2b2bb0` | logcat run 1 (só log; **não prova áudio**) |
| Pós-cinemática | **Tela azul sólida**, processo vivo (PID 13293), `GL2JNIActivity` com foco; `Thread-6` ~113% CPU (top, 1 amostra); toque central e BACK sem efeito por 3 min; sem Fatal signal/FATAL EXCEPTION | `xiaomi_img/b17.jpg`, logcat, `dumpsys window` |

Repetições (≤3 por hipótese):
- Run 1 (com logs): acima.
- Run 2: toquei no centro a cada 10 s durante a cinemática para tentar pular: **ANR** "Application does not have a focused window" (11:34:12) e o app deixou de existir (aparelho na home). Uma tentativa; ANR provocado por entrada durante o vídeo é hipótese, não causa provada. Não repetir.
- Run 3 (sem toques na cinemática): **azul reproduzido** (`xiaomi_img/d_end.jpg`, PID 18418 vivo após ~3,5 min). Os logs `FFT_*` deste run foram **perdidos** (buffer `main` do logcat de 256 KiB, saturado por ~6,4k linhas do PID); então a repetição dos retornos -1 de 860/912 está **pendente**.

## 5. Hipótese testada

H: "o formulário quebrado vem de BL(s) para `CFILE_DAT::Decode` fora do adaptador (legado)".
- Com todos os 12 sites `m_WorkMem` no adaptador (inclui `0x2af6c4`; `0x2b00c0` nunca disparou) e hooks de log nos 2 `RAW_GetBuf`: o formulário **não mudou** e **nenhum** `RAW_GetBuf` foi chamado antes dele (log mostra só chamadores do adaptador até ali). **Refutada para esta rota** (1 execução com log suficiente, 2 visuais). Causa do formulário (#743) segue desconhecida.
- Achado novo (hipótese a investigar, #720/#702): os 2 únicos hits no caminho legado ocorrem no início do azul e retornam -1 para os registros 860 e 912, que **não** excedem 131072 B (JSON `B01_G2D_CAPACITY_720.json`: ausentes de `record_sizes_over_raw_getbuf`). Logo -1 não é explicável pelo tamanho; hipótese: o decoder legado depende do `Load`/cache que o adaptador substitui, ou índice ELF 1002 vs registro OBB 202000 sem mapeamento neste caminho. Teste que refuta: logar `CFILE_DAT::Decode` legado com o cache preenchido, ou rotear estes BLs pelo adaptador com mapa 860/912 e observar se o azul some.

```text
Alvo: #743/#720 formulário + azul pós-cinemática (Xiaomi)
Tentativa: 1/3 (hipótese legado fora do adaptador), 3 execuções
Evidência: b06 = linha de base; raw index 860/912 = -1 só no fim do vídeo
Hipótese da falha: RAW_GetBuf legado sem cache/mapeamento
Mudança proposta: hook diag de retorno + chamar Load; ou adaptador no BL 0x2afee8/0x2aff78 com registro mapeado
Validação seguinte: azul some e/ou result>0 para 860/912
Status: pendente (formulário: refutado para esta rota)
```

## 6. Aceite por issue (nada concluído)

- **#725**: aparelho/versão/SHA/PID/estado inicial = **confirmado** (seção 1/3); New Game e abertura com telas = **confirmado** até a cinemática; **chegar à primeira batalha e primeira interação = refutado nesta build** (bloqueio: tela azul permanente); último passo funcional/logs/classificação = **confirmado** (travamento visual com processo vivo, não encerramento). Issue segue aberta.
- **#726** (Settings em partida): **pendente**, sem acesso à partida.
- **#727**: áudio audível **pendente (exige o usuário ouvir)**; logs `chkSeDouble` não substituem; controles/câmera/animações em batalha **pendente**; só observado: vídeo da cinemática rodou com vídeo, sem checagem de som.
- **#728** (salvar/recarregar): **pendente**, nenhum ponto de salvamento alcançado.
- **#732**: **pendente** (depende de #725–#728).

## 7. Não executado / riscos

Não executado: batalha, Settings, save/load, áudio audível, tracer, desinstalar/reinstalar com targetSdk 21, CI. Riscos: targetSdk 29 vs 21 (confundidor); logs de runs 2/3 incompletos; observações de CPU de uma amostra; hooks diag só observam. Necessário do usuário: ouvir o áudio na abertura/cinemática; decidir se autoriza desinstalar (`pm uninstall -k`, com backup do OBB de 815 MB) para igualar targetSdk 21. (Superado pela seção 8.)

## 8. Atualização: targetSdk 21 (achado, não mais confundidor) e nova execução

- O apktool 2.7.0 + aapt2 eleva `targetSdkVersion` para `minSdkVersion` (29) ao construir (confirmado por `aapt2 dump badging`: 29 contra 21 do APK instalado originalmente). Correção no stage da cópia (fora do repo): `<uses-sdk android:minSdkVersion="29" android:targetSdkVersion="21"/>` no manifest + `build.sh` do stage (mesma keystore). APK **`4633cf5aa542970d9d0398d1e74fb2375160d9c1af0344b7db58563034d9aef7`**; `libfftdat.so` idêntica à do `85a920ad…` (sha256 `c2ecf827…c7d`); cert `67e8feb9…c74c` igual. Não é bit a bit o `85a920ad…` (só o manifest muda).
- `adb install -r` e `-r -d` **falharam** (-26: runtime permissions, target 21 sobre 29). Com autorização do usuário: OBB conferido antes (aparelho = local `obb-data` = `ca56bc16…70e3`), `pm uninstall -k` + `adb install`: Success, OBB preservado; **hash depois = `ca56bc16…70e3`**; `dumpsys package`: versionCode 1002, minSdk 29, targetSdk 21.
- Execução `e` (targetSdk 21; scripts originais em `docs/re-tools/xiaomi/` no commit `c8773e10`, não recuperados nesta retomada; `logcat -G 16M`, log em arquivo; sem toques na cinemática): **o fluxo divergiu**. Após os toques de título/New Game a tela mostrou o **modo Tutorial** (lições de jobs, "Master Darlavon", HUD de unidades), não o diálogo do tutorial nem a abertura (`xiaomi_img/e_tut.jpg`, `e_scene.jpg`); logcat: `FFT_DAT caller=2af4f0 index=155/800/770…` (registros pequenos de 3072/4608 B) e `caller=2af6c8 index=153`. A causa da divergência (provável toque que escolheu o Tutorial/Okay; timing do menu) **não foi determinada**. Portanto, com targetSdk 21: **formulário NÃO avaliado; tela azul pós-cinemática NÃO avaliada; "primeira batalha de New Game" (#725) NÃO atingida** (o que apareceu é o Tutorial). PID 23156 vivo, sem Fatal signal/FATAL EXCEPTION/ANR no log.
- Texto no Tutorial: HUD e falas em inglês legíveis (`e_scene.jpg`); a caixa/lista de `e_tut.jpg` mostra "Dio / As Trevas / Dark Arts / Demon Magicks" (mistura PT-BR/EN) e falas com prefixos sobrepostos ilegíveis. Causa não investigada (tradução do OBB, layout ou fonte).
- Áudio: o usuário relatou ter ouvido áudio na abertura e na cinemática (relato do usuário, não medição) — #727 segue pendente nos demais itens.
- Hipótese RAW_GetBuf (rotear 0x2afee8/0x2aff78): **não testada** (sem azul observado; sem mapa ELF1002->registro verificado para 860/912/990).
