# R01D — #738: por que o carregador de imagem recusa a entrada 145 no modo Main (ARM32/TCG) e qual registro o OBB 202000 oferece

Continua `R01C_R738_SYNC_CAUSA.md` (R01C). Nenhuma issue é fechada. **#725–#728/#732 continuam exigindo aparelho físico.** Ambiente: AVD `fft23arm` (Android 6.0, armeabi-v7a, QEMU TCG 1 vCPU, SELinux permissivo, root) ≠ Xiaomi M2101K7BI / Android 13: não se afirma equivalência. **#738 não é declarada resolvida**; #702/#743/#720 continuam pendentes (ver seção 6).

Nenhum byte do ELF/APK/OBB foi alterado. ELF 1002 `libgl2jni.so` sha256 `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc` (conferido). ELF 202000 (extraído do APK 2.2.0 do repositório, só leitura) `67029c994d671c2ad573754f069c6bc8720344710eb61460b8d19a7877b30387` (igual ao registrado em `LOGO_BOOT_ANDROID13.md`). `g2d.dat` do OBB 202000 sha256 `1a084eaa…c78` (1.269 entradas). Os experimentos "com ajuste" mudam **apenas registradores em memória** via ptrace.

## 1. Alvo, critério e estado inicial

- Alvo: #738, ramo Main. Thread `0x2b5eb4` carrega a entrada 145, `CG2D_LOADER::Load` (`0xa2240`) devolve 1, `Sync()==1`, `exit(-1)`.
- Critério: explicar (a) a seleção de ramo/índice, (b) o formato aceito por `0xa2240`, (c) qual registro o ELF deveria pedir no OBB 202000; e testar por intervenção em registrador se o registro previsto faz `0xa2240` devolver 0 e `Sync()==0`.
- Inicial: R01C (ajuste r3+=0x10 em `0xb6244` passa o Logo; Main morre em `0xa2240`); `G2D_BOOT_CALLERS_720.md` (adaptador −15 observado no Android 11 traduzido: `2b5f80` 145→130).

## 2. Seleção de ramo/índice (estático, símbolos de `.dynsym` do ELF 1002; confirmado)

Nomes verificados em `.dynsym` (não são rótulos do Ghidra): `0x2b044c = CAPP_INFO::GetDeviceScale`, `0x2b043c = CAPP_INFO::IsDeviceiPhoneRetina4inch`, `0x2cb904 = __aeabi_fcmpge`, `0xb6cd8 = CFILE_DAT::Load(int,int,int)`, `0xb6e70 = CFILE_DAT::Decode(int,uchar*,int)`, `0xada14 = CEGL2_SPRITE::LoadBegin`, `0xa2240 = CG2D_LOADER::Load(char*,uchar*,uint,uint)`.

`0x2b5eb4` (thread de carga do Main):

1. `x = CAPP_INFO::GetDeviceScale()` (campo `+0x54` do objeto global); `fcmpge(x, 2.0f)` (`0x2cb904` chama `__aeabi_cfrcmple`, que compara `2.0 <= x`; `LS` → 1).
2. `x < 2.0`: intervalo `[0x8e, 0x8e]` = índice **142**, ainda `r2 = 0x8f`.
3. `x >= 2.0`: `IsDeviceiPhoneRetina4inch()` (`+0x4c`): 0 → índice **145** apenas (`sb=0x91`, `r2=0x92`); ≠ 0 → **145 e 146** (`sb=0x92`, `r2=0x93`; 146 vai ao slot de imagem 3, os demais ao slot 0).
4. Para cada índice: `CFILE_DAT::Load(f, início, fim)` em `0x2b5f08`; `CFILE_DAT::Decode(f, idx, CWORK_MEM::Get(), 0)` em `0x2b5f7c`; `CEGL2_SPRITE::LoadBegin(slot, 0, CWORK_MEM::Get(), …)` → `0xa2240`.

O ramo observado (só 145) implica `x >= 2.0` e `IsDeviceiPhoneRetina4inch()==0` (**inferência** a partir do ramo tomado; o valor de `x` não foi lido).

No ELF 202000 a função equivalente é `0x33e008` e usa os mesmos getters (importados via PLT: `_ZN9CAPP_INFO14GetDeviceScaleEv`, `_ZN9CAPP_INFO25IsDeviceiPhoneRetina4inchEv`, `_ZN9CFILE_DAT6DecodeEiPhi` em `0x36be30`, `LoadBegin` em `0x36be90`): `x < 2.0` → **127**; `x >= 2.0` → **130**, e **130 e 131** se o flag for ≠ 0. A estrutura (limiar 2.0, flag, slots) é idêntica; só os números diferem: **142→127, 145→130, 146→131 (−15)**. Ou seja: o ELF 1002 pede "a textura de alta resolução do Main", cujo número no catálogo do OBB 202000 é 130.

## 3. Formato aceito por `0xa2240` (estático; parcialmente modelado)

`0xa2240` tenta três decodificadores em sequência, cada um sobre o buffer de `Decode`; o primeiro que devolve não zero marca sucesso (guarda o tipo em `[obj]`: 1, 0xb ou 8) e devolve 0; se os três falham, devolve **1** (`0xa23c0: mov r0,#1`).

| Ordem | Função | Tipo | Verificação inicial (lida no disassembly) |
|---|---|---|---|
| 1 | `0xa3e34` → parser `0xa341c` | 1 | `b[0]=='B' && b[1]=='M'` (BMP), ou `b[0]|b[1]<<8 == 0` e `b[2]|b[3]<<8 ∈ {1,2}` (cabeçalho TGA de 18 bytes: tipo 1 mapeado em cor, 2 truecolor) |
| 2 | `0xa6c90` → `0xa6618` | 0xb | `u32` little-endian em `+0 == 0x10` e `(u32@+4 & 7) ≤ 3` |
| 3 | `0xa5d90` → `0xa574c` | 8 | cabeçalho de 18 bytes: `w=int16@0xc`, `h=int16@0xe`; exige `(w−1) ≤ 0x7ffe` sem sinal e `h>0`; depois tabela por `bpp@0x10` (não modelada) |

Os registros com imagem no OBB 202000 são TGA tipo 2: `00 00 02 00 00 00 00 00 00 00 00 00 | w16 h16 | bpp desc`, com rodapé de 26 bytes (inflado = 18 + w·h·bpp/8 + 26: p.ex. 1024·1024·4 + 44 = 4.194.348). O buffer da entrada 145 começa com `ff ff ff ff` (`b[0]|b[1]<<8 = 0xffff`): falha o decodificador 1; `u32 = 0xffffffff ≠ 0x10` falha o 2; `w = int16(0xffff) = −1` falha o 3 (`w−1` = `0xfffffffe > 0x7ffe`). Portanto `0xa2240` devolve 1 por construção, não por erro de leitura.

Limite: os decodificadores 2 e 3 foram lidos só até a verificação de cabeçalho; os testes de `docs/re-tools/r01d_g2d_catalog_738.py` implementam apenas essas condições **necessárias** (um registro que as satisfaz não é provado aceito). Para registros que **não** as satisfazem, a recusa (retorno 1) é conclusiva.

## 4. Catálogo do OBB 202000 (host; `r01d_g2d_catalog_738.py`, só números)

| Índice ELF 1002 | Registro cru: tamanho inflado / início | Registro −15 | Conteúdo do −15 |
|---|---|---|---|
| 142 | 131.072 B, `10 11 11 …` (sem cabeçalho) | 127 | TGA 512×512, 32 bpp, 1.048.620 B |
| **145** | **131.072 B, `ff ff ff ff …` (sem cabeçalho)** | **130** | **TGA 1024×1024, 32 bpp, 4.194.348 B** |
| 146 | 131.072 B, `ff ff ff ff …` | 131 | TGA 256×1024, 32 bpp, 1.048.620 B |
| 143, 144 | 131.072 B, zeros | 128, 129 | TGA 512×512 |
| 147, 148, 149 | TGA (4.194.322, 4.194.348, 8.388.652 B) | 132, 133, 134 | TGA 1024×1024 (4.194.348 B cada) |

Leitura: no OBB 202000 os registros 141–146 são blobs sem cabeçalho de 131.072 B (compatíveis com o buffer `RAW_GetBuf` de 131.072 B de `G2D_ENTRY149_CAPACITY_720.md`, **hipótese não provada**), e as texturas do Main estão em 127–134. A faixa 142–146 do ELF 1002 aponta, nesta versão de catálogo, para dados que **não são imagem**. 888 dos 1.269 registros não satisfazem nenhuma condição de cabeçalho (recusa certa por `0xa2240`); 381 satisfazem alguma (condição necessária).

## 5. Experimento causal (ARM32/TCG; ajuste temporário de registrador)

Hipótese H5: o `0xa2240` recusa a 145 porque o catálogo é deslocado em −15 neste OBB; pedir o registro 130 ao `Load` e ao `Decode` (o que o adaptador `dat_menu.h` faz para `0x2b5f80`) faz o Main passar. Ajustes (`bptrace2`, em memória do processo; cópia em `R01D_arm_evidence/att9.sh`): `0xb6244` r3+=0x10 (R01C), `0x2b5f08` r1−=15, r2−=15 (`Load`), `0x2b5f7c` r1−=15 (`Decode`).

Tentativa 1/3 (`h5a`, `att9.sh`, com breakpoint por quadro em `0x2b1824`). Observado (`R01D_arm_evidence/h5a_bpt.log`):

- Logo (entradas 3, 4, 5) como no R01C: `0xa2240` aceito, `m_iMode` 3.
- `ldr2_entry` (`0x2b5eb4`), `load2` com `r1=0x91 r2=0x92` (valores antes do ajuste), `dec_call` `r1=0x91`.
- `dec_ret` (`0x2b5f80`): `r0 = 0x40002c` = **4.194.348**, igual ao inflado do registro 130 no host.
- Cabeçalho entregue a `0xa2240` (primeiros 18 bytes, dump de 64 B local, não versionado): `00 00 02 00 00 00 00 00 00 00 00 00 00 04 00 04 20 08` = TGA tipo 2, 1024×1024, 32 bpp, descritor 8; coincide com o início do registro 130 no host.
- `ada14ret` (`0x2b5f50`): **r0 = 0** (R01C: `img_ret` 1); `thr2_ok` (`0x2b5fa4`) atingido, `thr2_fail` (`0x2b5f90`) não.
- `main_sync_ret` (`0x2bbbf8`): `Sync()` devolveu 2 enquanto a thread de carga rodava e **0** na chamada seguinte (hit#43); `exitcall` (`0x2b19a0`): 0 hits. `m_iMode` observado 3 → 1 → 2 (hits de `0x2b1824`, r3 = 3, 1, 2).
- Em ~140 s depois, o processo do jogo foi morto com sinal 9 junto com a reinicialização do runtime Android (sistema: "Application Not Responding: system"; `binder: release 949:…` ao 09:45:18; bootanim reiniciado). **Causa não provada**; hipótese: `system_server` sem CPU (TCG 1 vCPU, jogo + tracer) — não foi feito controle sem tracer. Não há `exit(-1)` do jogo (`exitcall` 0 hits) nem sinal fatal do jogo no logcat; também não há evidência de que o jogo esteja saudável nesse intervalo.
- `fn2b2b7c` (`0x2b2b7c`), `blsite` (`0x2b2bac`), `chkSeDouble` (`0x2bf008`): **0 hits**. #702 não foi alcançada (sem entrada; o jogo estava no modo 2 sem toque).

Interpretação: o −15 em `Load`/`Decode` basta para o Main passar do carregamento da textura 145 (`0xa2240`=0, `Sync()==0`, sem `exit(-1)` nesta execução). Isto **confirma por intervenção** H5 neste ambiente.

H5b (tentativa 2/3, repetição enxuta `att10.sh` sem breakpoint por quadro, para observar o modo 2 sem sobrecarga): **não concluída**. Após o reinício do runtime da tentativa 1 apareceu o diálogo "Application Not Responding: system" e o app ficou parado em binder sem o tracer anexar; reinício do guest (`setprop sys.powerctl reboot`) não voltou a responder ao adb em >15 min (qemu a 100% de CPU). Emulador encerrado com `adb emu kill`. Sem dado novo; a estabilidade no modo 2 fica **pendente**.

## 6. Efeito nas issues (somente o que a evidência sustenta)

- **#738:** o bloqueio do modo Main no ELF cru + OBB 202000 é de catálogo (índice 145 ≠ registro 130), não de formato do decodificador nem de leitura: **confirmado (estático + 1 execução ARM32/TCG com ajuste de registrador)**. Isso não é uma correção entregue; a correção de produção é o adaptador (`dat_menu.h`/`dat_android.c`), que já mapeia `0x2b5f80` (−15), validado só no Android 11 traduzido e no aparelho (`LOGO_BOOT_ANDROID13.md`, `G2D_BOOT_CALLERS_720.md`). Os sintomas históricos de SIGSEGV/SIGABRT **não** foram reproduzidos aqui; **#738 permanece aberta** até validar sem ajuste de registrador (APK com adaptador) em ARM32.
- **#720:** com o mapeamento −15, o ELF pediria o registro 134 (4.194.348 B) onde o índice 149 do ELF aparece como fim exclusivo de `Load` em `0x2bc204`; o registro 149 cru (8.388.652 B) não é decodificado por nenhum par mapeado (consistente com `G2D_ENTRY149_CAPACITY_720.md`). Não resolve os chamadores sem mapa nem `RAW_GetBuf`: **pendente**. Nota: 142–146 (131.072 B) coincidem com a capacidade do buffer de `RAW_GetBuf`; relação com os chamadores `0x2afee8/0x2aff78` não verificada.
- **#702/#743:** não alcançadas (0 hits de `0x2bf008`); **pendente**.

## 7. Reflexão (protocolo)

```text
Alvo: #738 — Main: 0xa2240 devolve 1 para a entrada 145 (OBB 202000)
Tentativa: 1/3
Evidência: h5a — Load/Decode com −15: dec_ret=4194348, ada14 r0=0, Sync()=0, exitcall 0 hits
Hipótese da falha: catálogo do OBB 202000 deslocado −15 vs ELF 1002 (CONFIRMADA neste ambiente)
Mudança proposta: APK com o adaptador (sem ajuste de registrador) em ARM32 e entrada de toque para seguir até #702
Validação seguinte: 0 hits de exitcall + hits de 0x2bf008 com entrada
Status: confirmado (causa do Sync==1 no Main, ARM32/TCG); #738 pendente
```

| Hipótese | Tentativas | Evidência | Status |
|---|---|---|---|
| H5: 145 (ELF) = 130 (OBB 202000); o −15 faz `0xa2240` aceitar | h5a | seção 5 | confirmado (ARM32/TCG, intervenção) |
| H6: `0xa2240` recusa 145 por falha de leitura/descompressão | R01C + estático | buffer 145 = 131.072 B de zlib correto; recusa por cabeçalho | refutado |
| H7: o jogo segue estável no modo 2 sem tracer pesado | h5a morto aos ~140 s por reinício do sistema | seção 5 / seção 8 | pendente |

## 8. Cobertura, não executado, riscos

- Executado: análise estática dos dois ELF (Capstone/pyelftools); host (1.269 registros); 1 execução de intervenção completa (h5a) no AVD `fft23arm`, uma repetição enxuta (h5b) que não produziu dados (seção 5). Emulador encerrado com `adb emu kill`.
- Não executado: aparelho físico/Android 13; APK com adaptador em ARM32; entrada de toque; `-smp`; controle sem tracer (para a morte por sinal 9 do runtime); leitura do valor de `GetDeviceScale` em execução; os outros carregadores (`0x2b6a28`, `0x2bc240`, Options) neste ambiente; CI.
- Riscos: Android 6/TCG/SELinux permissivo; apenas uma execução completa do experimento causal; o ajuste de registrador não é correção; `m_iMode` 2 não foi nomeado (só observado).
- Reprodução: `bptrace2` (R01C) e `R01D_arm_evidence/att9.sh`, `att10.sh`, `run_dbg9.sh`; host: `python3 -I docs/re-tools/r01d_g2d_catalog_738.py <g2d.dat>`. Logs completos em `/var/tmp/fft-emu/artifacts/r01d/` (fora do repositório; sem assets).
