# Tentativa de reprodução em emulador: #738 e #743

Status geral: #738 `parcialmente reproduzido (sintoma de saída/crash), causa pendente`; #743 `não reproduzível (o jogo não chega ao título)`.
Nenhuma issue é fechada por este documento. #725–#728/#732 continuam exigindo aparelho físico.

## Ambiente (limitações)

- AVD `fft30`: Android 11 x86_64 (`google/sdk_gphone_x86_64/generic_x86_64_arm64:11`, userdebug), KVM, tradução ARM `libndk_translation` (confirmada em `/proc/<pid>/maps`: `lib/arm/libgl2jni.so` mapeado sem `x`, mais `libndk_translation_proxy_libGLESv2/EGL/OpenSLES`), GPU swiftshader_indirect. O processo do jogo é x86 de 32 bits (`crash_dump32`, `ABI: 'x86'`).
- Diferente do Xiaomi M2101K7BI/Android 13 (ARM nativo, GPU real). **Nenhuma equivalência com o dispositivo físico é afirmada.** Uma falha aqui pode ser artefato do tradutor.
- APK `FFT_Android_Mod/build/FFT_Android_Mod-signed.apk` (`--abi armeabi`), ELF `libgl2jni.so` sha256 `bf913415…` (mesmo das issues), targetSdk 21.

## Ajustes de ambiente necessários (não são alterações do jogo)

1. Tela `ReviewPermissionsActivity` (targetSdk 21): toque em "Continue" resolveu.
2. O OBB empurrado via adb root ficou com contexto SELinux `storage_file`; o app recebeu `avc: denied { read }` e `IllegalArgumentException: Couldn't get OBB info` em `GL2JNIActivity.mountObb`. Correção: `chcon u:object_r:media_rw_data_file:s0` + `chown media_rw:ext_obb_rw` no `.obb` em `/data/media/0/Android/obb/<pkg>/`. Depois disso: `OBB: mount - complete`.
3. Um diálogo `DeprecatedTargetSdkVersionDialog` aparece (comportamento do Android 11 para targetSdk 21).

## #738 — resultados observados

Fluxo: o boot/licença/OBB passa; `GL2JNIView: onSurfaceCreated` e `onSurfaceChanged` são logados; o processo morre em cerca de 1 s a 3 s. Doze lançamentos observados (logs `logcat_run*.txt` em `/var/tmp/fft-emu/artifacts/`):

| Resultado | Ocorrências | Detalhe |
|---|---|---|
| SIGSEGV SEGV_MAPERR na thread principal | 3 | fault addr `0xd539bbac`, `0xd539bab0`, `0xbd172580` (strace) |
| SIGSEGV SEGV_MAPERR, thread "InsetsAnimation" | 3 | fault addr `0x4` |
| Saída limpa sem sinal (inclui strace_try1: `exit_group(-1)`) | 5 | Zygote: `exited cleanly (255)` |
| SIGABRT (SI_QUEUE, enviado pelo próprio processo) seguido de `exit_group(-1)` | 1 | strace_try2.log |

- Com `strace -f -e trace=exit_group,exit,tgkill,kill`, duas capturas (tentativa 1 sem sinal; tentativa 2 após SIGABRT) mostram `exit_group(-1)` (`strace_try1.log`, `strace_try2.log`). Isso é compatível com `exit(-1)` do `default` do `switch(m_iMode)` em `AppEngine_FrameStep` (ELF: `_Z19AppEngine_FrameStepv` em `0x2b1790`, 604 bytes pelo `readelf`; `m_iMode` em `0x19db20c`, o que confirma o deslocamento de `0x10000` do Ghidra descrito na issue), mas **não prova** que o `exit` veio dessa função: o strace não mostra o chamador.
- A variação entre SIGSEGV (várias threads/endereços) e saída limpa reproduz qualitativamente a variação descrita na #738 e sustenta a hipótese de estado não inicializado/corrida. No emulador, porém, não se pode excluir que parte dos SIGSEGV venha do tradutor ARM->x86.
- Tombstone: o `crash_dump32` foi encerrado por SIGKILL (`Untracked pid ... received signal 9`) e `/data/tombstones` ficou vazio. Não há backtrace nativo. Os `eip` (ex.: `dfd97c77`) estão em código traduzido; não foram simbolizados.
- Hipótese testada e **inconclusiva**: ler `m_iMode` (`base + 0x19db20c`) via `/proc/<pid>/mem` durante o boot (`poll_mimode.sh`, 2 tentativas). A leitura retornou vazio (o `dd` com `skip` grande/endereço sign-extended falhou ou o processo morreu antes). Nenhum valor de `m_iMode` foi observado. Próximo passo sugerido: usar `gdbserver`/`strace -e trace=none` com um breakpoint em `exit` via gdb multiarch, ou um patch de diagnóstico que logue `m_iMode`, e anexar ao processo antes do primeiro `step()`. Não repetido (limite de 3 tentativas atingido para esta abordagem).
- Atenção: o hipotético teste "o `sleep(500)` não resolve" da issue não foi repetido aqui.

## #743 — resultado

Não foi possível reproduzir: o processo encerra antes de qualquer tela do jogo (as capturas mostram apenas o diálogo de permissão/deprecação do Android). Sem acesso ao New Game, o formulário de nascimento não pôde ser avaliado, e o emulador com swiftshader também não é equivalente ao GPU do Xiaomi para o sintoma de texto/campos corrompidos. Pendente: depende de resolver #738 no emulador ou de teste no aparelho físico.

## O que não foi executado

- Nenhum teste no aparelho físico; nenhuma execução do fluxo New Game/tutorial/Ramza.
- Nenhum build/teste de regressão do repositório (mudança só de documentação).
- Sem simbolização dos endereços traduzidos.

## Evidências (fora do repositório, por espaço)

`/var/tmp/fft-emu/artifacts/`: `logcat_run1.txt`, `logcat_run2.txt`, `logcat_run3_{1..5}.txt`, `run3_{1..5}.png`, `s1.png`, `s2.png`, `maps_run2.txt`, `strace_run.log`, `strace_try{1,2}.log`, `poll_mimode.sh`.
