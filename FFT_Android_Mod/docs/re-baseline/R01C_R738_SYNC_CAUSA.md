# R01C — #738: por que `CTHREAD::Sync` devolve 1 no Logo (ARM32/TCG), e o próximo bloqueio

Continua `R01_R738_ARM_REAL.md` (R01B). Nenhuma issue é fechada. **#725–#728/#732 continuam exigindo aparelho físico.** Ambiente: AVD `fft23arm` (Android 6.0, armeabi-v7a, QEMU TCG 1 vCPU, SELinux permissivo, root) ≠ Xiaomi M2101K7BI / Android 13. Não se afirma equivalência com o aparelho. **#738 não está resolvida**: aqui só se identifica a causa imediata do `Sync()==1` no Logo e o bloqueio seguinte.

Nenhum byte do ELF/APK/OBB foi alterado. ELF `libgl2jni.so` sha256 `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc` (conferido). `g2d.dat` extraído do OBB local (FAT32, leitura apenas, `fat.py`) sha256 `1a084eaa42df9ce457bcd859009ad57be9d79983aedd0b0b4dc3c2c6dfb55c78` (igual ao registrado em `BIRTHDAY_FORM_ANDROID13.md`). Os experimentos "com ajuste" alteram **apenas registradores em memória do processo** via ptrace, não arquivos.

## 1. Alvo, critério e estado inicial

- Alvo: #738; `CTHREAD::Sync` (`0xb9f44`) devolvendo 1 em `0x2b59d0` (handler do modo 3, `0x2b5988`) -> `-1` -> `exit(-1)` em `0x2b19a0`. Depois, #702 (`BL 0x2bf008`).
- Critério: identificar o campo de resultado, quem o escreve, e o dado/estado que leva a 1, com observação de execução (não só estática). Estado inicial: R01B (PR #762) já havia confirmado o caminho (b) e deixado pendente o "porquê".

## 2. Estrutura de `CTHREAD` (estático, ELF `0xb9e78..0xb9fcc`; inferências marcadas)

| Offset | Papel (leitura do disassembly) |
|---|---|
| `+0x00` | handle da thread (passado a `0x71a40`/`0x71a64` pelo trampolim e por `Sync`) |
| `+0x04` | argumento do trampolim (`Create(int)` grava r1 aqui) |
| `+0x08`/`+0x0c` | função da thread e seu argumento (`Register`) |
| `+0x10` | **resultado**: `str r0,[r4,#0x10]` em `0xb9e54` logo após `blx` da função da thread; inicial 2 (`Register`) |
| `+0x14` | estado: 1 rodando, 2 pedido de saída, 4 concluída, 8 junção feita |

`Sync()` (`0xb9f44`): se `[+0x14] != 4` devolve **2** (pendente); senão grava 8, chama `0x71a64(*this,0)` (provável `pthread_join`, **não verificado por símbolo**) e devolve `[+0x10]`. Os chamadores (`0x2b59d0`, `0x2b35c0`, `0x2bbbf8`) tratam 0 = ok, 1 = erro (`-1`), outro = pendente. Observado em execução: `Sync` devolve 2 enquanto a thread de carga roda (`r0=0x2` em `0x2b59d0`).

## 3. Resultado principal (confirmado em execução ARM32/TCG)

Thread de carga do Logo = função `0x2b5598` (registrada em `0x2b5920`; intervalo de entradas de `g2d.dat` `[3..5]` por `stm {3,5,-3}` em `0x2b586c`). Ela devolve 1 se `0xb6e70` (CFILE_DAT::Decode) devolve `-1` ou se `0xada14` (carregador de imagem) devolve não zero (`0x2b5624..0x2b5668`).

Cadeia observada (`a1_inflate_trace.log`, `a5_freeze_trace.log`, `premount_trace.log`):

1. `0x2b5598` (entrada da thread) -> `0xb6e70(obj,i=3,dest=0xa0900000,0)`; tamanho da entrada na tabela do arquivo = `0x206` (`img_b6e70` r3/stack).
2. `0xb6204` inicia inflate (`0xb624c`: rc=0) e chama o `inflate` do ELF 15 vezes com retorno 0 (Z_OK) e **uma 16ª vez com `-5` (Z_BUF_ERROR)** em `0xb62a4`; salta para o tratador de erro `0xb62fc`; `0xb6e70` devolve `-1` (`0x2b565c`: `r0=0xffffffff`); `0x2b5668` (fail) devolve 1.
3. No instante do erro, memória do `z_stream` (congelada, `a5_dmp_inf_err_1_0.bin`/pilha): `avail_in=0`, **`total_in=0x1e6`** para uma entrada de `0x206` bytes.
4. Aritmética do ELF: `0xb6244: sub r7,r3,#0x10` (limite = N-16) e `0xb6264: mov r5,#0x10` (cursor inicial 16); a janela entregue ao zlib é `[16, N-16)` = **N-32 bytes**; o fluxo zlib real da entrada ocupa **N-16 bytes** (cabeçalho de 16). Faltam 16 bytes, incluindo o fim do fluxo.
5. Isso concorda com a conclusão independente já registrada em `LOGO_BOOT_ANDROID13.md` (coleta no Xiaomi por outro agente), que é corroboração, não evidência desta execução.

Verificações que **separam a causa de I/O/timing**:

- Os bytes da entrada 3 lidos pelo app em memória (`a5_dmp_inf_init_1_0.bin`, 0x206 bytes) são **idênticos** ao arquivo `g2d.dat` do OBB no offset `0x14000`. A tabela em memória (`a5_dmp_img_b6e70_1_1.bin`: entrada 3 = `{0x14000, 0x206, 6, 0}`) e a contagem `0x4f5` conferem com o diretório do arquivo (`0x14fc000`). Logo **não é corrupção de leitura**.
- Independente do app: `g2d_scan.py` (zlib do Python) em todas as **1269** entradas comprimidas: 1269/1269 terminam exatamente em N-16 (sem sobra); com a janela N-32 nenhuma terminaria. Para a entrada 3: 460.827 de 460.844 bytes de saída, `eof=False`.
- Montagem do OBB: em `a1` o `OBB: mount - complete` ocorreu ~1,3 s antes da thread de carga; em `premount_trace.log` o OBB foi montado antes do app (`vdc obb mount`; o app recebeu "already mounted") e o resultado foi o mesmo (`thr_fail` -> `exitcall`). Hipótese de corrida de montagem: **refutada neste ambiente**.
- Timing: o `Sync` pendente (2) enquanto a thread roda e o resultado 1 depois são determinísticos pela aritmética acima; não foi testado mais vCPU/`-smp` (ver "Não executado"). Um fator de timing que altere a janela de entrada não é compatível com o código observado (a janela depende só de `N`).

### Experimento causal sem alterar arquivos (ajuste temporário de registrador)

`bptrace2` com `*fix_r3:b6244,+3.10` (soma 0x10 a r3 antes de `sub r7,r3,#0x10`, em memória do processo; o breakpoint em `0xb6244` bateu 4 vezes: entradas 3, 4, 5 e 145). Resultado (`fix1_regpatch_logo_trace.log`): `thr_ok` (`0x2b567c`) atingido, `Sync` devolve 0 (`0x2b59d0` r0=0), `m_iMode` permanece 3 por ~340 frames (~25 s em TCG) e depois vira 1 (Main). Isto **confirma por intervenção** que o fim prematuro do fluxo é a causa do `Sync()==1` do Logo. **Não é uma correção entregue** (não foi aplicado ao ELF; a correção estrutural é a do decoder em `LOGO_BOOT_ANDROID13.md`).

## 4. Próximo bloqueio (observado; causa não provada)

Com o ajuste, o jogo entra no modo 1 (Main) e morre de novo com o mesmo `exit(-1)` (`exitcall` com `m_iMode=1`, `r0=-1`; caminho (b) de novo, `Main_FrameMove` `0x2bbb74` devolve -1 por `Sync==1` em `0x2bbbf4`). Nova thread de carga `0x2b5eb4` (entradas `0x8e..0x93`; neste ramo apenas a **145 = 0x91**):

- `0xb6e70` decodifica a 145 (agora com a janela corrigida; buffer `0xa0900000` começa com `ff ff ff ff...`, igual ao zlib no host: 131.072 bytes, iniciando com `ffffffff`);
- `0xa2240` (carregador de formato de imagem) devolve **1** (`img_ret` `0xada68` r0=1) -> `0xada14` devolve `-1` -> `0x2b5f90` devolve 1 -> `Sync==1` -> `exit(-1)`.
- Em contraste, para as entradas 3, 4 e 5 o buffer começa com cabeçalho de imagem (`00020000 00000000 00000000 ...`) e `0xa2240` foi aceito. No host: entradas 142-146 são blobs de 131.072 bytes sem esse cabeçalho; 147-149 têm cabeçalho `00000200 ... 0004000x`.

Interpretação (hipótese, **não provada**): índice de catálogo esperado pelo ELF (145) não corresponde a uma imagem neste `g2d.dat`, como já suspeitado ("diferenças de catálogo entre versões", `LOGO_BOOT_ANDROID13.md`, #720). A escolha do ramo (só 145) depende de `0x2b044c/0x2cb904/0x2b043c`, **não analisados**. Isto não está dentro do alvo "Sync do Logo" e fica pendente.

## 5. #702 — `BL 0x2bf008` / `chkSeDouble`

Com o ajuste, o jogo chegou ao modo 1, mas **0 hits** em `0x2b2b7c`, `0x2b2bac`, `0x2b2bb0`, `0x2bf008` (`fix1`, `fix4`), pois morre pelo bloqueio da seção 4 antes de qualquer pedido de som. Estado lido em `exitcall` (fix1): `g_FFTState+0xd8=1`, `V2Icon[200]=0`, slot `*(base+0x34615c)=0xa2ffe0d0` (= `base+0x19dd0d0`, mesma relação do R01B). **#702 permanece pendente**; não há observação do efeito do BL.

## 6. Reflexão (protocolo)

| Hipótese | Tentativas | Evidência | Status |
|---|---|---|---|
| H1: `Sync()==1` por corrida de montagem/timing do OBB | `a1` (mount 1,3 s antes) e `premount` (pré-montado), mesmo resultado | `a1_inflate_trace.log`, `premount_trace.log` | refutado (neste ambiente) |
| H2: falha de leitura/corrupção do dado no app | dump em memória vs arquivo do OBB; tabela vs diretório | `a5_*`, `g2d_scan.py` | refutado |
| H3: janela de entrada do inflate (N-32) trunca o fluxo (Z_BUF_ERROR) -> thread devolve 1 | 3 execuções (a1, a5 congelada, premount) + 1 de intervenção (fix1) | `total_in=0x1e6`, 1269/1269, Logo passa com r3+=0x10 | confirmado (ARM32/TCG) |
| H4: após passar o Logo, o jogo avança até #702 | fix1, fix4 | morre em `0xa2240`/entrada 145 | refutado (bloqueio novo) |

Tentativas operacionais descartadas: anexação do tracer por polling em shell perdia a janela (o processo morre ~1-3 s após o GL); EPERM ao anexar a thread principal cedo, resolvido com novas tentativas dentro do tracer (`attach` repetido 100x/100 ms); modo `auto` (tracer em C procura o processo). Ver scripts.

## 7. Ferramentas e comandos (`R01C_arm_evidence/`)

`bptrace2.c` estende o `bptrace.c` do R01B: dump de string/hex no endereço de um registrador (`@N`), dump de memória para arquivo (`#N.LEN`, `pN.OFF.LEN` com 1 desreferência), `!` congela a thread até existir `/data/local/tmp/go`, `+N.V` soma V (hex) ao registrador N (ajuste temporário), anexação com novas tentativas, modo `auto`. Compilação: `armv7a-linux-androideabi23-clang -O1` do NDK 28.2.13676358. Binários usados (sha256 do binário final `c7def135…ba7`; execuções anteriores usaram compilações intermediárias do mesmo fonte, a funcionalidade `+`/`auto` só nas últimas).

- `att5.sh` + `run_dbg7.sh a5`: freeze em `0xb62fc` e coleta de `/proc/<pid>/fd` (arquivos abertos incluem `/mnt/obb/<hash>/base/g2d.dat`).
- `att8.sh` (auto-attach, ajuste `r3+=0x10`, breakpoints Main/#702); `run_dbg8.sh`.
- `g2d_scan.py <g2d.dat>`; `fat.py <obb> get base/g2d.dat <saida>` (extração FAT32 só leitura).
- Logs: `a1_inflate_trace.log`, `a5_freeze_trace.log`, `a5_proc_freeze.txt`, `premount_trace.log`, `fix1_regpatch_logo_trace.log`, `fix4_regpatch_main_trace.log`, dumps `a5_dmp_*.bin`, `fix4_dmp_img_a2240_entry145_hdr.bin`. Logs completos em `/var/tmp/fft-emu/artifacts/r01c/` (fora do repositório).

## 8. Cobertura, não executado e riscos

- Executado: 1 inicialização do AVD (sem `-wipe-data`; app e OBB já instalados), ~8 execuções do jogo com breakpoints (a1, a2-a4 falhas de anexação, a5, premount, fix1-fix4), todas em ARM32 TCG. Emulador encerrado com `adb emu kill` ao final.
- Não executado: `-smp`/mais vCPU (a causa é aritmética de janela, independente de timing; o teste não foi necessário para H3, mas H1 só foi refutada com 2 variações de montagem); aparelho físico; correção real no ELF/decoder (existe trabalho separado em `LOGO_BOOT_ANDROID13.md`); análise de `0x2b044c/0x2cb904/0x2b043c` e do formato aceito por `0xa2240`; continuação após o bloqueio da entrada 145; #702; Android 13.
- Riscos: Android 6 vs 13, TCG, SELinux permissivo; 3 execuções completas por H3; o ajuste de registrador só valida a causa, não é uma correção segura; não se provou que o Xiaomi segue exatamente a mesma cadeia (mas `LOGO_BOOT_ANDROID13.md` registra evidência independente no aparelho para as entradas 3-5 e 145). Nota: a causa aqui é determinística nos dados/código; por isso a antiga hipótese de "corrida de inicialização" da #738 não sustenta o `Sync()==1` observado, mas **isso não prova** que todos os sintomas históricos da issue (SIGSEGV/SIGABRT) tenham a mesma origem.
