# #720 — entrada 149 de `base/g2d.dat` e capacidade por família de destino

Status geral: **#720 NÃO concluída.** Itens 1 (parcial), 2 (estático) e 4 (parcial) avançaram; o item 3 (tamanho exato/insuficiente no caminho real) e toda observação de execução continuam pendentes.
Alvo: ELF ARM 1002 SHA-256 `bf913415…4850bc`; OBB 202000 SHA-256 `ca56bc16…70e3` (FAT32, `base/g2d.dat` com 22.024.016 B, 1.269 entradas).
Ferramenta/teste: `docs/re-tools/b01_g2d_capacity_720.py`, `test_b01_g2d_capacity_720.py`; dados numéricos (sem payload) em `docs/re-results/B01_G2D_CAPACITY_720.json`.
Evidência anterior reaproveitada, não repetida: `B01_G2D_INDEX149_736.json` (#749), notas "limites de entrada e saída", `NEW_GAME_BOOT_ANDROID13.md`.

## Resultados (host/estático, reproduzíveis)

1. **Só a entrada 149 do OBB 202000 excede a capacidade.** Das 1.269 entradas (todas zlib, `flags=2`), a 149 infla para 8.388.652 B (declarado = inflado); nenhuma outra passa de 4.194.348 B. Capacidade utilizável de `m_WorkMem` = 0x1001·1024 = **4.195.328 B** (a alocação é 4.195.392 B antes do alinhamento a 64; o log do aparelho imprime `capacity=4195328`). As 30 entradas de 4.194.348 B (inclui 130, 132–136, 148, 150–156, 160–175 entre outras) cabem com folga de **980 B** — só com destino em offset 0.
2. **Famílias de destino, por BL de `CFILE_DAT::Decode` (`0xb6e70`), r2 = destino** (verificado por decodificação A32 no ELF; teste `RealElf.test_site_providers`):

| Família | Provedor de r2 | Chamadores | Capacidade | Offset |
|---|---|---|---|---|
| `m_WorkMem` | `0xb9dd4` (`ldr r0,[r0,#4]`) | `0x2af4ec 0x2af6c4 0x2afa70 0x2b00c0* 0x2b3e28 0x2b5654 0x2b5f7c 0x2b6a24 0x2bc23c 0x2c5958 0x2c5a38 0x2c75c0` | 4.195.328 B | 0 (getter sem deslocamento) |
| `RAW_GetBuf` (`CEGL2_TEX_HYBRID`) | `0xaf118` (`ldr r0,[r0,#0x588]`) | `0x2afee8 0x2aff78` | **131.072 B** (`0xaf5b0: mov r0,#0x20000` → alocador `0x2cdf8c`→Thumb `0x2c9a24`, via `0xaf574`, um buffer por slot de 0x88 B) | 0 |
| Autosave (`CCOMP_Z_DEC::Decode`) | `GetTail(0x180000)+0xc006c` | `0x28cc24` | 0x100000 B (nota anterior); contrato separado, não usa tabela DAT | — |

\* `0x2b00c0` é o retry de `0x2af6c4` (reusa `sl` de `0xb9dd4` em `0x2af698`); inferido da disassemblagem linear, **CFG completo não provado**. Todos os 12 usam o getter `0xb9dd4`; a identidade do objeto (mesmo `m_WorkMem`, slot `0x19db1d0`) está provada só para o logo `0x2b5654` (notas) e, por log de aparelho, para `0x2af6c4`, `0x2b6a24`, `0x2bc23c` (guarda `dst == m_WorkMem.aligned` do adaptador satisfeita). Para os demais é **pendente**; a tentativa de resolver o slot GOT por varredura de literais foi inconclusiva (base GOT por função não determinada).
3. **O decoder interno (`0xb6204`) não recebe capacidade** (nota anterior); portanto "cabe" só é verificável comparando o tamanho inflado/declarado do registro com a capacidade da família, o que o adaptador `dat_android.c` faz apenas para `m_WorkMem`.
4. **Consumidor da entrada 149 — sem demonstração.** Dos 14 BLs, nenhum tem índice literal; o único resolvido (`0x2bc23c`) rende 148/144. `149` em `0x2bc204` é o fim exclusivo de `Load` (tier), não alvo de decode. **Números por versão:** o adaptador mapeia índice ELF 1002 → registro OBB 202000 por chamador (`dat_menu.h`: −15 em `0x2b5f80/0x2b6a28/0x2bc240`, +3 em `0x2c595c/0x2c5a3c`; identidade nos demais). Pelo mapa, **nenhum** par (chamador, índice) mapeado produz o registro 149 (ELF 164 não está na lista; +3 chega no máx. a 52). Nos 48 pares mapeados o maior inflado é 4.194.348 B (registros 130, 132, 133 …), todos ≤ capacidade de `m_WorkMem` (JSON `mapped_exposure`: 0 excedem). Nos chamadores sem mapa (identidade) o índice é variável de execução (laços, texturas) e **não foi resolvido** — não se exclui que alguma rota peça 149.
5. **Risco encontrado (hipótese, não confirmada):** a lista de sites de `native/jni/dat_android.c` em main tem 10 BLs (`0x2af4ec 0x2afa70 0x2b3e28 0x2b5654 0x2b5f7c 0x2b6a24 0x2bc23c 0x2c5958 0x2c5a38 0x2c75c0`). Ficam **fora**: `0x2af6c4` e `0x2b00c0` (`m_WorkMem`; `NEW_GAME_BOOT_ANDROID13.md` mostra que `0x2af6c4` foi necessário e testado em build separada, mas a lista em main não o contém: `git grep 2af6c4 origin/main -- native scripts` vazio) e os dois `RAW_GetBuf` (`0x2afee8`, `0x2aff78`). Esses vão ao decoder legado, os `RAW_GetBuf` com buffer de 131.072 B e **sem mapa índice→registro**. Se algum receber registro com inflado > 131.072 B (201 registros: 0–12, 32–33, 37–40, 127–136, 147–302 …), o decoder legado escreve além do buffer. Quais índices chegam lá é pendente de execução.
6. O `Load` original (`0xb6cd8`) lê o intervalo `[início, fim)` por índice físico do arquivo aberto pelo jogo; o adaptador ignora esse buffer e decodifica por fd independente. A extensão lida pelo `Load` não é usada pelo decoder limitado.

## Observação em execução — NÃO realizada

- Não existe APK diagnóstico no repositório nem em disco (o `build/…signed.apk` não contém `libfftdat.so`/strings `caller=`); construí-lo exige NDK r28c (`scripts/build-dat-test.sh`), ausente no host (`/var/tmp/fft-emu/Sdk` só tem cmdline-tools/emulator/platform-tools/system-images; não há sysroot Android para o `clang` do sistema).
- O jogo morre em ~1–3 s no emulador (#738), antes do fluxo que carrega as telas; mesmo com o APK, os índices de boot observáveis seriam só os do logo. O emulador `fft30` não foi iniciado.
- Evidência de execução existente (aparelho, `NEW_GAME_BOOT_ANDROID13.md`, build diagnóstica): `caller=2bc240 index=148 record=133`, `2b6a28 index=147 record=132`, `2af6c8 index=160 record=160`, todos `capacity=4195328 result=4194348`. Consistente com a tabela do host (registros 133/132/160 = 4.194.348 B).

## Aceite

| Item | Estado |
|---|---|
| Identificar consumidores de 149 ou delimitar o que permanece sem evidência; separar números por versão | **parcial**: nenhum consumidor demonstrado; mapa ELF→registro documentado; chamadores sem mapa e saltos indiretos seguem **pendentes** |
| Origem/extensão/alocação/offset/capacidade restante por família, incl. RAW_GetBuf | **parcial (estático)**: tabela acima; identidade de objeto de 8 dos 12 sites `m_WorkMem` e índices dos chamadores `RAW_GetBuf` **pendentes** |
| Validar tamanho exato e insuficiente preservando retorno de erro no caminho do jogo | **pendente**: o decoder limitado (PR #719) tem teste isolado; não há execução no jogo; o ramo `RAW_GetBuf` nem passa pelo adaptador |
| Quais rotas usam o decoder limitado × legado; contrato do autosave separado | **parcial**: limitado só nos sites da lista do adaptador, com `dst == m_WorkMem.aligned`, `mode ≤ 9` e caminho terminando em `/base/g2d.dat`; legado: `RAW_GetBuf` (2), demais fora da lista, autosave (contrato próprio, intocado) |

```text
Alvo: #720 — consumidores da entrada 149 / capacidade por família
Tentativa: 1/3 (hipótese: APK diagnóstico + execução revelam índices de boot)
Evidência: sem NDK nem APK diagnóstico no host; #738 mata o jogo em 1–3 s
Hipótese da falha: ambiente, não o código — não testada
Mudança proposta: obter NDK r28c e rodar build-dat-test.sh; ou observar em aparelho
Validação seguinte: log caller/index/record para 0x2afee8/0x2aff78 e sites identidade; aprovar se nenhum record > capacidade da família
Status: pendente
```
