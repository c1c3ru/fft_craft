# R01 (#702) — execução real no AVD: slot `0x34615c` e estado de jogo

Complementa `R01_SOUND_SLOT_RUNTIME.md` (§1–§4, estático/Unicorn). Este documento é a tentativa de runtime.

Alvo: slot `0x34615c`, `g_FFTState+0xd8` (`base+0x19dd1a8`), `V2Icon[200]` (`base+0x19dcca4`), `m_iMode` (`base+0x19db20c`, extra).
Ambiente: AVD `fft30` (Android 11 x86_64, userdebug, root, KVM, `libndk_translation`), pacote `com.square_enix.android_googleplay.FFT_en2`, mesmo ELF (`bf913415…`). Ver `EMULATOR_REPRO_738_743.md` (PR #755). **O ELF ARM roda sob tradução x86; o processo é x86 de 32 bits; não se afirma equivalência com o Xiaomi/Android 13.** Os endereços guest são visíveis em `/proc/<pid>/maps` e `/proc/<pid>/mem`.

## Método

`R01_emulator_evidence/poll_slot3.sh` (executado no AVD, root): polling rápido de `pidof`; ao ver o mapeamento da imagem `libgl2jni.so` (offset 0, >= 0x342000 bytes) espera o slot deixar de ter o valor in-file pré-relocação (`0x019dd0d0`), faz `SIGSTOP`, snapshot das 4 palavras + `maps`, `SIGCONT` e registra a linha do tempo das mudanças até o processo morrer. Leitura por `dd bs=4096 skip=<página>` + `od -j`: o `sh` do AVD tem aritmética de 32 bits com sinal, e `dd bs=4 skip=addr/4` / `bs=1 skip=addr` falham com "< 0" (hipótese para a leitura vazia dos agentes anteriores; coerente com o erro observado, não testado no script antigo).

## Resultados

### Slot `0x34615c` — CONFIRMADO em runtime sob tradução (2/2)

| Execução | base (mapeamento offset 0) | `*(base+0x34615c)` | delta | esperado |
|---|---|---|---|---|
| run1 | `0xe8a01000` | `0xea3de0d0` | `0x19dd0d0` | `0x19dd0d0` |
| run2 | `0xe89c4000` | `0xea3a10d0` | `0x19dd0d0` | `0x19dd0d0` |

A hipótese refutável (delta != `0x19dd0d0`) **não foi refutada**. Base varia entre execuções (ASLR), delta constante. Numa tentativa preliminar com o processo pausado cedo, o slot continha o valor in-file `0x019dd0d0` (ainda não relocado), consistente com `R_ARM_RELATIVE`. O segmento RW aparece em `base+0x343000` (offset de arquivo `0x342000`), coerente com os `PT_LOAD`.

### Estado de jogo (linha do tempo, sem breakpoints)

- run1: `gfs_d8=0` no snapshot pós-relocação; `gfs_d8=1` entre +0.28 s e +0.46 s; `mimode=3` em +1.09 s; `V2Icon[200]=0` em todas as amostras; processo morre em ~+1.95 s.
- run2: `gfs_d8` 0 -> 1 em +0.30 s; `V2Icon[200]=0`; `mimode=0` até a morte (~+0.6 s).
- Granularidade da amostragem por `dd` em shell: ~10–300 ms; valores transitórios curtos podem ter sido perdidos.

## Conclusões e status

- `confirmado` (runtime/tradução): slot = `load_base + 0x19dd0d0` (2/2).
- `observado`: `g_FFTState+0xd8` passa a 1 pouco depois da relocação (2/2), portanto o retorno antecipado do harness estático (`+0xd8 == 0`) não vale na execução real; `V2Icon[200]` ficou 0 (2/2).
- `pendente`: se `0x2b2b7c` foi chamado com `r5>=1` e se `BL 0x2bf008` executou. Não há breakpoint/trace de PC; o estado lido é condição necessária, não prova de execução. Com `+0xd8=1` e `V2Icon[200]=0`, o harness Unicorn prevê `0x2bf008` retornando 0 se chamado (sem escrita de dados) — previsão sintética, não observação.
- `pendente`: valores antes/depois de um efeito sonoro. O jogo morreu em ~0.6–1.95 s (#738), antes de qualquer som; nada foi disparado. Nenhum valor inventado.
- Não executado: gdbserver/gdb/ptrace (sob ndk_translation o PC do host é código traduzido), aparelho físico, patch de diagnóstico no ELF. Riscos: artefato do tradutor; `+0xd8=1` pode diferir em ARM nativo; 2 amostras apenas.
- **#702 não está concluída**: slot confirmado em runtime; execução efetiva do BL e efeito sonoro seguem pendentes (próximo passo: aparelho físico ou instrumentação que registre a chamada em `0x2b2b7c`/`0x2bf008`).

## Evidências

`R01_emulator_evidence/`: `run1.log`, `run2.log`, `run{1,2}.maps_libgl2jni.txt`, `poll_slot3.sh`, `rd.sh`. Maps completos e logs brutos: `/var/tmp/fft-emu/artifacts/r01/` (fora do repositório).
