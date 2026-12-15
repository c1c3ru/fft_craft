# #720 — APK diagnóstico ARM-only e chamadores de g2d.dat observados no emulador

Status: **#720 NÃO concluída.** Complementa `G2D_ENTRY149_CAPACITY_720.md` (PR #759); não repete o estático.
Alvo: ELF ARM 1002 sha256 `bf913415…4850bc` (verificado por `sha256sum -c` no próprio `build-dat-test.sh`); OBB 202000 sha256 `ca56bc16…` (prefixo conferido).

## 1. Build do APK diagnóstico (sem alterar scripts commitados nem o APK de referência)

Comando: `ANDROID_NDK_HOME=/var/tmp/fft-emu/Sdk/ndk/28.2.13676358 nice bash scripts/build-dat-test.sh`, executado a partir de uma cópia **fora do repo** em `/var/tmp/fft-emu/artifacts/r720b/proj/`:
`src native keystore original` são symlinks para a worktree; `scripts/{build-dat-test,build,env}.sh` são cópias, com **somente** `env.sh` alterado:

| Contorno | Motivo (saída real) |
|---|---|
| `APKTOOL_JAR`/`BUILD_TOOLS` de `/home/c1c3ru/...` → `/usr/bin` (zipalign, apksigner); função `apktool()` chama `/usr/bin/apktool` | caminhos inexistentes neste host |
| `apktool b ... --use-aapt2 --aapt /usr/bin/aapt2` | o apktool do sistema é 2.7.0 (o script espera 3.0.3). Sem a flag: `res/values/ids.xml:3: error: Found tag id where item is expected` (aapt1). Com aapt2 de sistema o build passou. Nota: o aviso "Could not extract resource aapt2_64 (defaulting to $PATH binary)" é esperado |

O `build/` fica em `/var/tmp/.../proj/build/dat.KqxZCryI` (stage); `build/FFT_Android_Mod-signed.apk` de referência do repo **não foi tocado** (`git status` limpo após o build). Assinatura: keystore de debug do repo (`CN=Android Debug`), `apksigner verify` OK.
Resultado: **sha256 do APK diagnóstico `60e2cd62e947cb6e1e2fbb6c5ff642bc054cdba131cbf836db7ca91ffaeaa5dd`** (cópia em `/var/tmp/fft-emu/artifacts/r720b/diag.apk`; não versionado). Contém `lib/armeabi/{libgl2jni,libfftdat,libfftloader}.so`; `libfftdat.so` tem a string `caller=%x index=%d record=%d capacity=%u result=%d`. Nota: o APK difere do binário do build via apktool 2.7.0 (não reproduz bit a bit o de apktool 3.0.3); só o sha256 acima identifica este artefato.

## 2. Execução (observação)

Ambiente: AVD `fft30` (Android 11 x86_64 KVM, `libndk_translation`, swiftshader_indirect), porta console 5556, `ANDROID_ADB_SERVER_PORT=5038`, sempre `adb -s emulator-5556`; o emulador `emulator-5554` de outro agente não foi usado. **Limitação: o jogo ARM roda traduzido (ABI do processo x86); nada aqui é equivalente ao Xiaomi/ARM nativo.** Instalado com `--abi armeabi`; OBB com `chown media_rw:ext_obb_rw` + `chcon media_rw_data_file`; `pm grant` de READ/WRITE_EXTERNAL_STORAGE.

Duas execuções (logs em `/var/tmp/fft-emu/artifacts/r720b/logcat_a1.txt`, `logcat_a2.txt`; não versionados). Linhas `FFT_DAT`, idênticas nas duas até onde ambas chegaram:

| t (s) | caller | index | record | capacity | result |
|---|---|---|---|---|---|
| ~0,5 | 2b5658 | 3, 4, 5 | 3, 4, 5 | 4195328 | 460844 / 1843244 / 1843244 |
| ~21 | 2b5f80 | 145 | 130 | 4195328 | 4194348 |
| ~72 (run1), ~91 (run2) | 2bc240 | 148 | 133 | 4195328 | 4194348 |
| ~93 (run1 apenas) | 2b6a28 | 147 | 132 | 4195328 | 4194348 |

- Também `main sprite LoadBegin result=0`. Nenhum `result` negativo.
- Run 1 (com toques cegos na tela): SIGSEGV 12-15 11:58:12 após ~140 s, `malloc(4294967295) failed` e `memmove_generic` com endereço `0xdeadcab1`, thread GLThread; **causa não determinada** (pode ser tradutor, áudio/vídeo ou o jogo; não ligada a g2d por evidência alguma, o último `FFT_DAT` foi ~46 s antes). Run 2 (sem toques): vivo ao final (~210 s), sem sinal fatal. Logo, o "jogo morre em 1–3 s" (#738) **não** ocorreu nestas duas execuções com este APK (observação; não se afirma que #738 esteja resolvida).

### O que isto prova e o que não prova (item i)
- **Confirmado (observação):** nos boots observados, os pares (chamador, índice→registro) acima, todos dentro de `m_WorkMem` (4.195.328 B); nenhum registro 149; nenhum caso excedeu a capacidade. Reproduz as observações do Xiaomi em `NEW_GAME_BOOT_ANDROID13.md` (`2bc240/148/133`, `2b6a28/147/132`) e adiciona `2b5658` (3/4/5) e `2b5f80` (145/130) com índices.
- **Inferência/limite:** o log só existe nos 10 sites hookeados pelo adaptador, e só quando `dst == m_WorkMem.aligned`. **Os dois chamadores `RAW_GetBuf` (`0x2afee8`, `0x2aff78`) e `0x2af6c4`/`0x2b00c0` não estão na lista e passam ao decoder legado sem log; a ausência de linhas para eles NÃO prova que não foram chamados.** Não foi possível dizer se algo chegou ao decoder legado/`RAW_GetBuf` nem se a entrada 149 foi pedida por esse caminho. Para fechar isso é preciso instrumentar o legado (p. ex. hook de log, sem mudar retorno, em `0xb6e70` registrando r1/r2/chamador) — não feito aqui (alteraria o código do adaptador; fica como próximo passo).
- Boot/fluxos além da intro/título/menu não foram cobertos (sem New Game, sem batalha).

## 3. Tamanho exato e insuficiente (item ii) — host, decoder C real, registros reais

`docs/re-tools/b01_g2d_limits_720.py <obb>` (só números) → `docs/re-results/B01_G2D_LIMITS_720.json`. Decoder `native/decoder/decode_record.c` (o do adaptador). Guardas de 64 B antes/depois do destino intactas em todos os casos.

| registro | inflado | exata | exata−1 | 4.195.328 (m_WorkMem) | 131.072 (RAW_GetBuf) |
|---|---|---|---|---|---|
| 3 | 460.844 | OK | SHORT_OUTPUT (escrito 0) | OK | SHORT_OUTPUT |
| 130/132/133/160 | 4.194.348 | OK | SHORT_OUTPUT | OK | SHORT_OUTPUT |
| 149 | 8.388.652 | OK | SHORT_OUTPUT | **SHORT_OUTPUT** | SHORT_OUTPUT |

Também: `native/decoder/tests/test_decode_record.py` — 9 testes OK (`python3 -m unittest -v test_decode_record`, no diretório `tests`; `-I` impede o import).
Limites: (a) isso é o decoder isolado; **não** é o caminho do jogo. No jogo, o adaptador só compara com `work.kib*1024` de `m_WorkMem` e devolve -1 em falha; **nenhum caso exato/insuficiente foi forçado no jogo** (exigiria patch de capacidade/índice, o que alteraria a execução). (b) o legado/`RAW_GetBuf` não tem checagem de capacidade (o decoder interno `0xb6204` não recebe uma), portanto "retorno de erro preservado" não é aplicável ali; permanece pendente a prova de que nenhum registro > 131.072 B é pedido por `0x2afee8/0x2aff78`.

## 4. Aceite #720

| Item | Estado |
|---|---|
| (i) índices/registros carregados no boot e chamadores | **parcial/confirmado nos sites hookeados** (tabela acima, emulador traduzido); **pendente** para `RAW_GetBuf`/legado e para a entrada 149 por rotas fora do boot |
| (ii) exato e insuficiente preservando retorno de erro | **confirmado só no decoder isolado/host**; **pendente** no caminho do jogo |
| Demais itens do aceite | sem alteração em relação a `G2D_ENTRY149_CAPACITY_720.md` |

```text
Alvo: #720 — chamadores em execução e RAW_GetBuf
Tentativa: 2/3 (1: sem NDK/APK; 2: APK diagnóstico + emulador traduzido)
Evidência: 4 chamadores com índice/registro logados; RAW_GetBuf não é hookeado, logo sem log
Hipótese da falha: o log do adaptador é cego ao caminho legado — não testada
Mudança proposta: instrumentar 0xb6e70 (log sem alterar retorno) para chamadas não desviadas
Validação seguinte: log caller/r1/r2 para 0x2afee8/0x2aff78; aprovar se nenhum inflado > 131072 B
Status: pendente
```

## Não executado
Aparelho físico; New Game/batalha; instrumentação do caminho legado; forçar capacidade exata/insuficiente no jogo; CI do repo (só doc + ferramenta host); reprodução bit a bit do APK com apktool 3.0.3.
