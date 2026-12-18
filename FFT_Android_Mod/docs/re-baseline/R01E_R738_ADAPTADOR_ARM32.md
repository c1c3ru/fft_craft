# R01E — #738: adaptador de índices/decoder (PR #719) em ARM32 real (TCG), sem ajuste de registrador

Continua `R01C_R738_SYNC_CAUSA.md` (Logo: ELF entrega N-32 bytes ao zlib), `R01D` (PR #805, ainda draft: entrada 145 = registro 130, -15, `0xa2240` rejeita o blob de 131072 B) e `G2D_BOOT_CALLERS_720.md` (chamadores hookeados, observados só no x86 traduzido). Nenhuma issue é fechada. **#738 NÃO está resolvida**; #725–#728/#732 continuam exigindo aparelho físico; #702/#743/#720 permanecem pendentes.

Ambiente: AVD `fft23arm` (Android 6.0, API 23, armeabi-v7a, QEMU TCG 1 vCPU, `/data` 3 GB, SELinux `setenforce 0`, root) em `/var/tmp/fft-emu/Sdk-old`; `uname -m = armv7l`, processo do jogo ARM32 nativo. **Não equivale ao Xiaomi M2101K7BI / Android 13** (CPU emulada, GPU swiftshader, SELinux permissivo, ART/linker de Android 6). Nenhum byte do ELF (`libgl2jni.so` sha256 `bf913415…4850bc`, conferido por `sha256sum -c` dentro de `build-dat-test.sh`), do APK de referência ou do OBB foi alterado. Nenhum payload do OBB é publicado (só números/hashes).

## 1. Pergunta e critério

Com o APK diagnóstico do adaptador (`native/jni/dat_android.c` + `native/decoder`, build por `scripts/build-dat-test.sh`) em ARM32 real, **sem tracer e sem ajuste de registrador**: passa o Logo e o Main (entrada 145 -> registro 130), e se sustenta no modo 2, sem `exit(-1)`? Critério: ausência de `exit(-1)`/sinal fatal enquanto o processo vive; linhas `FFT_DAT` dos chamadores esperados; `m_iMode` lido por leitura leve; ≥3 execuções + controle sem adaptador.

## 2. Cobertura estática do adaptador (código, `dat_android.c:97-98`)

Lista de BLs substituídos: `0x2af4ec, 0x2afa70, 0x2b3e28, 0x2b5654, 0x2b5f7c, 0x2b6a24, 0x2bc23c, 0x2c5958, 0x2c5a38, 0x2c75c0` (+ `0x2b5f4c` sprite, só observa).
- **Logo**: a thread de carga do Logo é `0x2b5598` (R01C) e o BL para `CFILE_DAT::Decode` (`0xb6e70`) está em `0x2b5654` (log `caller=2b5658`, i.e. LR) -> **coberto** (substitui a chamada que, no ELF, entrega N-32 bytes ao zlib).
- **Main**: BL em `0x2b5f7c` (log `caller=2b5f80`), dentro da thread `0x2b5eb4` (R01C/R01D) -> **coberto** (o adaptador mapeia 145 -> registro 130 via `menu_record`).
- Não cobertos (passam ao decoder legado sem log): `RAW_GetBuf` (`0x2afee8`, `0x2aff78`), `0x2af6c4`, `0x2b00c0` (já registrado em G2D_BOOT_CALLERS_720).

## 3. Achado novo (bloqueio de ambiente/adaptador): o APK diagnóstico não carrega em Android 6 sem alteração do loader

Tentativas (sempre APK construído com `build-dat-test.sh` copiado FORA do repo em `/var/tmp/fft-emu/artifacts/r01e/proj/scripts/`; apktool 2.7.0 `--use-aapt2 --aapt /usr/bin/aapt2` como em G2D_BOOT_CALLERS_720; NDK 28.2.13676358). O APK `r720b/diag.apk` (sha256 `60e2cd62…aa5dd`, conferido) **não instala**: `INSTALL_FAILED_OLDER_SDK` — `build-dat-test.sh:17` força `minSdkVersion: 29` ("reservas recursivas do linker NDK a partir do Android 10").

| Tentativa | Mudança (única, com motivo) | Resultado observado (logcat) | Status |
|---|---|---|---|
| A (A1) | `minSdkVersion: 21` (cópia do script); loader/adaptador inalterados | instala; `FFT_DAT: load failed: dlopen failed: invalid extended flags to android_dlopen_ext: 0x401` -> `UnsatisfiedLinkError: JNI_ERR returned from JNI_OnLoad ... libfftloader.so`, processo morre. Causa (inferência com evidência da mensagem): `ANDROID_DLEXT_RESERVED_ADDRESS_RECURSIVE` não existe no linker do Android 6 | confirmado |
| B (B1) | loader sem `RESERVED_ADDRESS_RECURSIVE` (só `RESERVED_ADDRESS`) | `load failed: dlopen failed: library "" not found` -> mesma `UnsatisfiedLinkError` (o processo fica vivo como zumbi do diálogo de crash; **sobrevivência de B1 não é evidência de nada**) | refutado como contorno |
| C (C1) | sem loader (`System.loadLibrary("fftdat")` direto) | `FFT_DAT: integration failed at 2af4ec, distance 304793624` (o BL ARM só alcança ±32 MiB) -> `JNI_ERR` | refutado |
| D / D2 | loader **experimental** `dat_loader_api23d.c` (nesta pasta): `System.loadLibrary("gl2jni")` antes, reserva de 4 MiB PROT_NONE adjacente à `libgl2jni.so` (lida de `/proc/self/maps`), `android_dlopen_ext(RESERVED_ADDRESS)` do `libfftdat.so` por caminho absoluto; depois `System.loadLibrary("fftdat")` para o `JNI_OnLoad` do adaptador (D1 sem esta linha: loader ok mas sem adaptador — sem log "bounded g2d decoder ready") | `loader: gl2jni=[a1561000,a19a4000) region=0xa1161000` e `bounded g2d decoder ready` (3 execuções) | **funciona** |

Consequência: **o adaptador como está no repo (loader com `RECURSIVE`, minSdk 29) não roda em Android 6**; a medição abaixo usa o loader D2 (rotulado como contorno de ambiente; **o `dat_android.c`, `splice_runtime.c` e `decoder/*` usados são exatamente os do repo**, só o `dat_loader.c` e o smali de carga mudam). O mesmo risco de distância BL (<32 MiB) vale para qualquer dispositivo onde o loader recursivo não exista; no Android 13 o loader original é o que foi usado no x86 (R720b).

## 4. Resultados (APK D2, sha256 `d7b45636…9d`, 3 execuções, SEM tracer, sem ajuste de registrador)

Linhas `FFT_DAT` (`R01E_arm_evidence/D2_*/fftdat_lines.txt`), idênticas nas 3 execuções até onde há dados (tempos relativos ao `bounded g2d decoder ready`, TCG):

| t (s) | caller | index -> registro | result | observação |
|---|---|---|---|---|
| ~3-5 | 2b5658 | 3, 4, 5 -> 3, 4, 5 | 460844 / 1843244 / 1843244 | **Logo: passou** (antes, no ELF puro: `Z_BUF_ERROR` -> `Sync()==1`) |
| ~22-35 | 2b5f80 | 145 -> 130 | 4194348 | **Main: passou** (sem bloqueio de `0xa2240`); depois `main sprite LoadBegin result=0` |
| ~150-165 | 2bc240 | 148 -> 133 | 4194348 | (idem x86); repetido em D2_2 (~+300 s) e D2_3 (~+370 s) |

Nenhum `result` negativo; nenhum `exit`/`Fatal signal`/`FATAL EXCEPTION` do processo do jogo (as linhas `fatal_lines=1` do timeline são o `System.exit status 0` do processo anterior, PID distinto).

| Execução | Sobrevivência (observada) | Fim | Leituras de `m_iMode` (u32 em `base+0x19db20c`, por `/proc/PID/mem`, ~30 s) |
|---|---|---|---|
| D2_1 (com leituras+screencap) | ≥ 392 s (processo vivo ao fim programado) | por duração | 2, 2, 1, 1, 1, 1, 2 (t=34..360 s; lacuna de 114 s por lentidão do adb) |
| D2_2 (idem) | ≥ 430 s | por duração | 3 (37 s), 2, 2, 1, 1, 1, 1, 2, 2 (355 s) |
| D2_3_light (sem leituras de `m_iMode`/screencap, poll 30 s, só `ps`) | ≥ 384 s | por duração | n/a (controle de carga do observador) |

Controle sem adaptador (E1, E2; APK `ctrlE_noadapter.apk` sha256 em `apk_sha256.txt`: mesma build, mas smali sem `loadLibrary` dos `.so` do adaptador): **morre ~12–17 s após o lançamento (detectado por `ps`)**, `Zygote: Process … exited cleanly (255)` = `exit(-1)` (reprodução do #738 no mesmo ambiente, sem tracer). Isto separa o efeito do adaptador do efeito do ambiente: **mesmo ambiente/mesma imagem: sem adaptador morre; com adaptador sobrevive ≥ 384–430 s**.

### ANR/CPU (observação, causa não provada)
Sem tracer, após ≥ ~100 s a tela passa a mostrar o diálogo de sistema "Process system isn't responding" (`D2_2/t120.png`, `final.png`; md5 em `apk_sha256.txt`; o `final.png` de D2_3_light é byte-idêntico ao de D2_2). Ele pode ter sido herdado de execuções anteriores (o diálogo não é dispensado por relançamento) — **origem não determinada**; não há `am_anr` do pacote do jogo nas janelas das execuções (`anr_lines.txt` vazio em D2_3_light), apenas ANRs de `system`/`systemui`/`gms` do próprio AVD, anteriores. Consequência: os screenshots NÃO mostram o jogo (só o diálogo) — **não há evidência visual do estado do jogo**.

## 5. O que se afirma e o que não

- **Confirmado (observação ARM32/TCG, 3 execuções):** com o adaptador (loader D2) o jogo passa o Logo sem ajuste de registrador (índices 3/4/5 pelo adaptador), decodifica a entrada 145 como registro 130 (4.194.348 B) sem `exit(-1)`, atinge `m_iMode` 1 e 2 e vive ≥ 384–430 s sem sinal fatal; sem o adaptador o mesmo ambiente morre em ~12–17 s com `exit(-1)`.
- **Confirmado (build/execução):** o APK diagnóstico original do PR #719 (loader recursivo, minSdk 29) não instala nem carrega em API 23.
- **Inferência:** a sobrevivência observada é do caminho coberto pelo adaptador; as leituras de `m_iMode` são amostras de 30–114 s, sem ordem de transição provada (1 <-> 2 plausível, não verificado).
- **Não provado / pendente:** (a) estado visual (tela coberta pelo ANR do sistema) e se o jogo realmente renderiza o menu/Main; (b) o que acontece após 7 min, toque/New Game/batalha; (c) caminhos legados `RAW_GetBuf`/`0x2af6c4`/`0x2b00c0` (sem log); (d) #702 (`BL 0x2bf008`) — sem hits porque não houve tracer, **não coletado**; (e) equivalência com Android 13/aparelho; (f) o loader D2 é contorno de ambiente e não está no repo/APK final — para Android < 10 seria necessário um loader do repo equivalente (decisão do mantenedor; não feito).
- **Não executado:** tracer (`bptrace2`) anexado ao APK do adaptador; toque/entrada; aparelho físico; reprodução bit a bit com apktool 3.0.3; CI.

## 6. Reflexão (protocolo)

```text
Alvo: #738 — adaptador PR #719 em ARM32/TCG, sem registrador
Tentativa: loader 4/4 variantes (A,B,C refutadas; D2 confirmada); medições 3 + 2 controles
Evidência: R01E_arm_evidence/{A1,B1,C1,D2_*,E*}/ (timelines, fftdat_lines, death_lines)
Hipótese da falha (A/B/C): loader recursivo/distância BL — A,C confirmadas por mensagem; B causa ("library \"\" not found") não investigada
Mudança proposta: loader do repo compatível com API<29 (ou documentar minSdk 29) e anexar tracer enxuto só depois do controle
Validação seguinte: tracer com `*` hits em 0x2bf008 (#702) e dispensar o diálogo ANR antes de screencap
Status: Logo+Main sem registrador = confirmado (ARM32/TCG); #738 = pendente
```

## 7. Comandos e artefatos

- Build (cópia fora do repo, só `minSdkVersion` 21 / loader D2 / smali diferem): `ANDROID_NDK_HOME=/var/tmp/fft-emu/Sdk/ndk/28.2.13676358 nice bash scripts/build-dat-test-D.sh` (`R01E_arm_evidence/build-dat-test-D.sh`, `…-A_minsdk21.sh`, `dat_loader_api23d.c`).
- Emulador: `emulator -avd fft23arm -memory 2048 -partition-size 3072 -gpu swiftshader_indirect -no-window -no-audio -no-snapshot -port 5554` (`ANDROID_AVD_HOME=/var/tmp/fft-emu/avd`, `Sdk-old`), `setenforce 0`; `adb install -r -d`.
- Observação: `R01E_arm_evidence/run_obs.sh <tag> <s>` (logcat, `ps`, `m_iMode` por `su dd /proc/PID/mem`, screencap). Bug conhecido: em A1 `pidof` do Android 6 devolve todos os PIDs (timeline de A1 inútil; as conclusões de A1 vêm do logcat).
- Logs completos e APKs: `/var/tmp/fft-emu/artifacts/r01e/` (não versionados). Emulador encerrado com `adb emu kill` ao fim.
