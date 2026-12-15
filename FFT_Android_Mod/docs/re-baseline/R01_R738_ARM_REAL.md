# R01 (#702) e #738 — execução ARM32 sob TCG (sem tradução x86) com breakpoints

Complementa `R01_EMULATOR_RUNTIME.md` (AVD x86 + `libndk_translation`) e `EMULATOR_REPRO_738_743.md`.
Nenhuma issue é fechada por este documento. **#725–#728/#732 continuam exigindo aparelho físico.** Não se afirma equivalência com o Xiaomi M2101K7BI / Android 13.

ELF `libgl2jni.so` (armeabi) sha256 `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc` (conferido em `src/lib/armeabi/`; **nenhum byte do ELF/APK foi alterado**; o APK usado é `build/FFT_Android_Mod-signed.apk`, sha256 `e0d61df4…4659`). Estratégia 2 (cópia diagnóstica do ELF) **não foi necessária**.

## 1. Ambiente (o que foi realmente usado)

| Item | Valor |
|---|---|
| AVD | `fft23arm`: `system-images;android-23;google_apis;armeabi-v7a` (Android 6.0, `uname -m` = armv7l, `ro.product.cpu.abilist=armeabi-v7a,armeabi`) |
| Emulador | Android Emulator série 29.x (pacote `emulator-linux-6031357`, versão exata não registrada; `qemu-system-armel`, **TCG, 1 vCPU**, sem KVM) em `/var/tmp/fft-emu/Sdk-old`; `-memory 2048 -partition-size 3072 -gpu swiftshader_indirect -no-window -no-audio -no-snapshot` |
| Processo do jogo | ARM32 nativo no guest (PCs observados são offsets reais do ELF; sem tradutor) |
| Ajustes necessários | `setenforce 0` (ptrace de root em app é bloqueado em Enforcing); partição `/data` de 3 GB (o padrão de ~775 MB não comporta o OBB de 815 MB) |

Diferenças vs. Xiaomi: Android 6.0 vs 13; CPU emulada (TCG, 1 vCPU, muito lento: tempos relativos diferem); GPU swiftshader; SELinux permissivo; userdebug/root. Qualquer comportamento dependente de timing/threads pode divergir.

### Tentativas da Estratégia 1 (e por que mudou)

1. `fft30arm` (arm64-v8a, API 30), emulador 37.3: **recusado** pelo frontend (`FATAL: Avd's CPU Architecture 'arm64' is not supported by the QEMU2 emulator on x86_64 host`). Além disso a imagem tem `abilist32` vazio (sem `/system/lib`): o app 32-bit não rodaria.
2. `fft28arm` (arm64-v8a, API 28) com emulador 29.3: iniciou após contornar um parse de versão do kernel em uma **cópia** do `kernel-ranchu` (4.4.302 -> 4.4.202 só na string; arquivo diagnóstico em `/var/tmp`, não versionado), e o boot ocorreu (com serviços vendor em SIGSEGV), porém `ro.product.cpu.abilist=arm64-v8a` e `/system/lib` não existe: **imagem 64-bit pura**, o app armeabi não rodaria. Descartada.
3. `fft23arm` (armeabi-v7a nativo): **funcionou** (APK instalado, OBB montado, jogo chega a `onSurfaceChanged`).

### Ferramentas de depuração (hipótese e mudança)

- `lldb-server` (NDK r25c, arm) + `gdb-multiarch` 17.1 (`apt-get download` + `dpkg -x` em `/var/tmp`): o attach funciona (após `setenforce 0`) mas o `gdb` fecha a conexão no handshake (`QStartNoAckMode`, mesmo com `set remote noack-packet off`). 3 tentativas: **refutado como caminho viável** (hipótese: incompatibilidade de protocolo gdb 17 x lldb-server 14, não investigada). O cliente `lldb` do NDK não executa no host (dependências de libxml2/ICU/python ausentes).
- Mudança com motivo explícito: tracer ptrace próprio (`R01B_arm_evidence/bptrace.c`, compilado com o clang do NDK r25c para armv7a, ~11 KB, sha256 do binário usado `0547e29c…4038`): anexa a todas as threads, grava `BKPT` ARM (`0xe1200070`) nos endereços pedidos, em cada hit imprime r0–r12/sp/lr/cpsr, palavras de memória em `base+off` e a pilha, restaura a instrução original e continua. Breakpoints "`*`" são re-armados passando por `addr+4` (só instruções não-desvio). `att3.sh` (no device) espera `libgl2jni.so` aparecer em `/proc/<pid>/maps`, calcula a base (mapeamento offset 0) e executa o `bptrace`. `run_dbg5.sh` orquestra via adb.
- Limitação: a re-armação multi-hit só vigia a thread que bateu; outra thread passando pelo mesmo endereço durante a janela (microssegundos) perderia um hit. Sem backtrace por unwinding: só `lr`, pilha e hits em endereços sucessivos.

## 2. Alvo B — #738 `exit(-1)` em `AppEngine_FrameStep`

Endereços: ELF = pc do device (carga com bias, 1º PT_LOAD em vaddr 0/offset 0): `AppEngine_FrameStep` `0x2b1790`, `BL exit` `0x2b19a0`, switch `0x2b1820..0x2b182c`, `m_iMode` `base+0x19db20c`. Disassembly (capstone, bytes do ELF): `0x2b199c: mvn r0,#0; 0x2b19a0: bl exit` é alcançado por **dois** caminhos: (a) `default` do switch (`0x2b182c: b 0x2b199c`, m_iMode fora de 0..8 ou 7) e (b) `0x2b1868: cmn r0,#1; beq 0x2b199c` (o handler do modo retornou -1).

### Observações (execução real, base `0xa1761000`, 2 execuções completas e 1 parcial)

Sequência idêntica em `t17` e `t18` (`R01B_arm_evidence/t1{7,8}_bptrace.log`), thread `GLThread`:

1. `0x2b1824` (hit 1): `m_iMode = 0`; `g_FFTState+0xd8 = 1`; `V2Icon[200] = 0`; slot `*(base+0x34615c) = 0xa313e0d0 = base+0x19dd0d0`.
2. `0x2b1824` (hit 2, ~1 s depois): `m_iMode = 3` (r3=3), **valor válido** (Logo). `0x2b182c` (default) **0 hits**.
3. `0x2b5988` (handler do modo 3, `lr=base+0x2b1950`): entra.
4. `0x2b59d0` (após `bl 0xb9f44` = `CTHREAD::Sync()`, inventário `RE_FUNCTION_INVENTORY.csv`): `r0 = 1`. O código seguinte (`cmp r0,#1; mvneq r0,#0`) devolve `-1`.
5. `0x2b1868` (`cmn r0,#1`): `r0 = 0xffffffff`.
6. `0x2b19a0` (`BL exit`, pc exato): `r0 = 0xffffffff`, `m_iMode = 3`, thread `GLThread`; em seguida todas as threads saem com status 255 (`Zygote: Process … exited cleanly (255)` no logcat, mesmo sintoma da #738 e das capturas `strace` x86).

`t13` (execução parcial; log misturado por duas instâncias do tracer, ver `t13_bptrace_partial_merged.log`) mostra o mesmo `exitcall` com `m_iMode=3`, `r3=2`, `r0=-1` na `GLThread`.

### Conclusão para #738

- `confirmado` (2/2 execuções instrumentadas + 1 parcial; ARM32 TCG): o `exit(-1)` do `BL` em `0x2b19a0` é **executado** na `GLThread` no 2º frame (`m_iMode` 0 -> 3), e o chamador é `AppEngine_FrameStep` (pc exato).
- `refutado` (neste ambiente): a hipótese da issue de que o `exit` vem do **`default` do switch por `m_iMode` inválido/lixo** (corrida de inicialização): `m_iMode` valia 0 e depois 3 (valores válidos) e o hit do `default` (`0x2b182c`) foi 0. O caminho foi o (b): o handler do modo Logo (`0x2b5988`) retornou -1 porque `CTHREAD::Sync()` (`0xb9f44`) retornou 1.
- `pendente` (causa imediata resolvida em `R01C_R738_SYNC_CAUSA.md`: janela do inflate N-32 em `0xb6204`; novo bloqueio na entrada 145): **por que** `CTHREAD::Sync` retorna 1 (resultado da thread de carga: falha de carga de dados/OBB, timing do mount do OBB — no logcat o `OBB: mount - complete` ocorre ~3,7 s antes da morte do processo, o que **não** sustenta nem refuta sozinho uma corrida de mount). Experimento seguinte: breakpoint na função da thread de carga (`CTHREAD` start) e no retorno que grava `[CTHREAD+0x10]`; comparar com OBB já montado. Também pendente: se o Xiaomi segue o mesmo caminho (b) (backtrace do device mostra `+528` = `0x2b19a0`, compatível com (a) e (b)); só aparelho físico decide. A causa-raiz e a correção da #738 **não** estão provadas.

## 3. Alvo A — #702 `BL 0x2bf008` via `0x2b2b7c`/`0x28c320`

Breakpoints armados: entrada de `0x2b2b7c`, o `BL` em `0x2b2bac` (instrução `bl 0x2bf008`), `0x2b2bb0` (retorno) e a entrada de `chkSeDouble` `0x2bf008`.

- `confirmado` (nativo ARM32, 2/2): `*(base+0x34615c) = base+0x19dd0d0` (`0xa313e0d0` com base `0xa1761000`); `g_FFTState+0xd8 = 1` já no 1º frame (portanto o retorno antecipado `+0xd8==0` do harness Unicorn não vale na execução real, como já observado sob tradução); `V2Icon[200] (base+0x19dcca4) = 0`.
- `observado`: em 2/2 execuções instrumentadas **0 hits** em `0x2b2b7c`, `0x2b2bac`, `0x2b2bb0` e `0x2bf008` antes do `exit(-1)` (o processo morre ~1 s após o primeiro frame, antes de qualquer som). Isso **não** prova que o BL "nunca executa" — apenas que não executou antes do `exit`.
- `pendente`: se/quando o `BL` executa e o efeito (retorno de `chkSeDouble`, `r5>=1`). Depende de o jogo passar do Logo (#738). Previsão sintética do Unicorn (`+0xd8=1`, `V2Icon[200]=0` -> `0x2bf008` retorna 0 se chamado) segue sendo previsão, não observação. **#702 não está concluída.**

## 4. Cobertura e riscos

- Executado: 3 execuções com breakpoints ARM reais (t13 parcial, t17, t18) em um AVD ARM32 TCG; slot/estado de jogo lidos de `/proc/<pid>/mem` via ptrace no processo nativo.
- Não executado: aparelho físico; qualquer patch do ELF; caminho do jogo após o Logo; ponto de falha de `CTHREAD` (item pendente acima); backtrace por unwinding (EXIDX); comparação com OBB pré-montado; repetição em outra versão de Android.
- Riscos: TCG 1 vCPU altera timing (a corrida da #738 pode depender disso: o resultado `Sync()==1` pode ser artefato do ambiente); SELinux permissivo; Android 6 vs 13; apenas 2 execuções completas; bps re-armados podem perder um hit em outra thread; durante a campanha o `system_server` do AVD morreu uma vez sob carga (processo do jogo observado vivo >2 min em ANR antes disso; sem relação demonstrada).
- Observação de ambiente: durante a campanha apareceu outro processo `qemu-system-x86_64 -avd fft30` (iniciado por outro agente/sessão, não por este); não foi tocado.

## 5. Evidências

`R01B_arm_evidence/`: `t17_bptrace.log`, `t18_bptrace.log`, `t13_bptrace_partial_merged.log`, `t17_base.txt`, `t17_logcat_excerpt.txt`, `bptrace.c`, `att3.sh`, `run_dbg5.sh`. Logs completos, tentativas gdb/lldb e capturas em `/var/tmp/fft-emu/artifacts/r01b/` (fora do repositório).
