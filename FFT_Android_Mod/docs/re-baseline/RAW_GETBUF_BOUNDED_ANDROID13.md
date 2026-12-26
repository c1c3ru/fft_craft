# RAW_GetBuf: experimento limitado para #720 / azul pós-cinemática #725

## Alvo e estado inicial

Retomada do handoff de 18/12/2026. Base: `origin/main` em `322ad7db`.
O registro da execução `e` de `c8773e10` (seção 8 de
`XIAOMI_VALIDACAO_ANDROID13.md` e dois JPGs) foi recuperado sem incluir cache
Python nem os scripts de toques temporizados. O desvio anterior para Tutorial
continua sem causa comprovada.

APK puxado do Xiaomi nesta sessão: SHA-256
`4633cf5aa542970d9d0398d1e74fb2375160d9c1af0344b7db58563034d9aef7`.
`dumpsys package`: versionCode 1002, minSdk 29, targetSdk 21. Estado inicial:
Tutorial, PID 23156, HUD com retângulos/listras e diálogo em inglês legível.
O usuário escolheu fazer os toques; o agente só coleta logs/telas.

Critério do experimento: comparar a rota New Game na build instalada e na
variante RAW limitada; observar retorno dos índices 860/912/990 e se a tela
azul após a cinemática é substituída pela primeira batalha. Decodificar bytes
corretamente não basta para provar equivalência dos recursos entre versões.

## Evidência local confirmada

ELF fixado: `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`.
Disassembly de `0x2afeb8–0x2aff94`: ambos os BLs `0x2afee8`/`0x2aff78`
recebem diretamente o resultado de `RAW_GetBuf` (`0xaf118`). A alocação de
131.072 B, offset zero, já está documentada em `G2D_ENTRY149_CAPACITY_720.md`.
`Load` é chamado antes de **ambos** os BLs; portanto a ausência de uma chamada
a `Load` não pode ser assumida como causa do erro.

`CFILE_DAT::Decode` obtém o tamanho total N de `GetSize` em `0xb6eb0` e o
entrega a `CCOMP_Z_DEC::Decode` em `0xb6ec4`. Este calcula N−16 em `0xb6244`,
mas começa a leitura em offset 16 (`0xb6264`, `0xb6288`): extensão efetiva
`record[16:N-16]`, faltando os últimos 16 bytes do stream.

OBB verificado antes da leitura: SHA-256
`ca56bc16ab20f0f395bf1bdb7651b0073698090d395ac76687dc1aabcca370e3`.

| Registro | Registro comprimido (B) | Saída com a extensão antiga (B) | EOF antigo | Saída completa (B) |
|---|---:|---:|---|---:|
| 860 | 1.783 | 125.055 | não | 131.072 |
| 912 | 13.860 | 129.056 | não | 131.072 |
| 990 | 14.568 | 129.181 | não | 131.072 |

São reproduções **no host** da extensão antiga usando Python zlib, não uma
nova execução do decoder legado ARM. Os retornos `-1` no Xiaomi foram vistos
na sessão anterior; ainda falta correlacioná-los com esta causa em execução.

## Alteração mínima e reversível

`FFT_DIAG=1` continua observando o decoder legado. A opção separada
`FFT_RAW_BOUNDED=1` exige `FFT_DIAG=1` e usa o decoder C limitado somente nos
dois retornos de BL verificados (`0x2afeec`/`0x2aff7c`), com capacidade
131.072 B, modo ≤9 e caminho `/base/g2d.dat`. Os índices permanecem idênticos
aos solicitados pelo jogo, sem novo mapa de versão. Outros chamadores,
modos e arquivos continuam no legado. Erros do decoder limitado retornam −1,
sem repetir a tentativa no decoder sem limite.

O leitor do DAT abre um descritor independente, como a rota m_WorkMem
existente. Não modifica a janela/cache do jogo nem a rota de autosave.
O build também passa minSdk 29/targetSdk 21 explicitamente no manifesto do
stage, impedindo que apktool 2.x/aapt2 eleve o targetSdk para 29.

## Validação reproduzível

Executar na raiz do repositório, com Python 3.11+ e compilador C:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s FFT_Android_Mod/docs/re-tools -p 'test_dat*.py' -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s FFT_Android_Mod/native/decoder/tests -p test_decode_record.py -v
PYTHONDONTWRITEBYTECODE=1 python3 FFT_Android_Mod/docs/re-tools/audit_dat_raw_adapter.py --obb FFT_Android_Mod/obb-data/main.202000.com.square_enix.android_googleplay.FFT_en2.obb
PYTHONDONTWRITEBYTECODE=1 python3 FFT_Android_Mod/native/decoder/tests/audit_obb.py --obb FFT_Android_Mod/obb-data/main.202000.com.square_enix.android_googleplay.FFT_en2.obb
```

Resultados: 9 testes do adaptador/APK e 9 do decoder passaram. O teste do APK
requer `FFT_DAT_APK` apontando para o artefato construído; passou em ambas as
variantes (sem essa variável, só esse teste é pulado). Os testes do adaptador
compilam o C real, mas JNI, logging e decoder legado são stubs no host.
Cobrem os dois chamadores, os três índices, capacidade exata, capacidade
insuficiente por um byte sem escrita, arquivo truncado, índice inválido e
retorno ao legado para arquivos/modos/chamadores alheios.

Auditoria do adaptador C sobre os **registros reais do OBB**:
[`RAW_ADAPTER_HOST_720.json`](../re-results/RAW_ADAPTER_HOST_720.json).
Os 16 pares chamador/índice (oito registros, incluindo os novos índices
observados na tentativa manual abaixo) produziram os mesmos bytes de Python zlib.
O registro 149 (8.388.652 B) retornou −1 sem alterar o destino de 131.072 B.
A auditoria geral do decoder comparou 1.269/1.269 registros com sucesso e
rejeitou os 1.269 destinos com capacidade reduzida em um byte.

Build na pasta `FFT_Android_Mod`:

```bash
FFT_DIAG=1 FFT_RAW_BOUNDED=1 BUILD_TOOLS=/usr/lib/android-sdk/build-tools/35.0.1 ANDROID_NDK_HOME=/home/deppi/Android/Sdk/ndk/28.2.13676358 bash scripts/build-dat-test.sh
```

Ambas as variantes compilaram com `-Wall -Wextra -Werror`, passaram
`apksigner verify`, mantiveram o ELF original e minSdk 29/targetSdk 21 no
manifesto compilado. Certificado SHA-256 de ambas:
`67e8feb91a773694f555f88702545f66a7e661edf07cf64a5a6140a60878c74c`.
Comparado ao APK instalado, os únicos membros ZIP fora de `META-INF` que
diferem são `classes.dex` e `lib/armeabi/libfftdat.so`. O baksmali 2.5.2
produziu todos os arquivos smali idênticos para ambos os DEX: diferença de
serialização, sem diferença no código desmontado. Manifesto, recursos e
demais bibliotecas são idênticos byte a byte.
Artefatos de trabalho locais em `/tmp/fft-craft-continue-evidence/`:

| Artefato | SHA-256 |
|---|---|
| `FFT_raw_bounded_target21.apk` | `0db8071c53ce22a9d7d1d81cc6d26028d4cd67ff37399d12cf101d8828d0e9b4` |
| `FFT_legacy_diag_target21.apk` | `8c27bc16619946cb8b5d4569f1c6b1b2e9cff6b45927aa0bd53af01e78124590` |

O primeiro check do APK falhou por uma diferença de nomenclatura no output:
aapt2 usa `minSdkVersion`, enquanto aapt usa `sdkVersion`. O teste foi
corrigido para aceitar ambos, mantendo a exigência dos valores 29 e 21;
as duas variantes passaram depois dessa alteração.

## Tentativa manual com a build instalada (targetSdk 21)

O coletor recebeu duas execuções: PID 28095 (12:17:55–12:18:22) e PID 28817
(12:19:08–12:20:15). Não houve instalação da variante experimental. Recorte
de carregamentos e retornos preservado em
[`RAW_MANUAL_TARGET21_20261218.log`](RAW_MANUAL_TARGET21_20261218.log).

No PID 28095, às 12:18:22, os registros **1066, 1000, 990, 998, 1008 e 996**
retornaram **−1 nos dois chamadores RAW**. O relatório do host foi ampliado
para esses registros: todos produzem exatamente 131.072 B, e a extensão antiga
deixa todos os streams sem EOF. Isso confirma novas falhas no caminho legado
da build instalada, sem provar ainda a relação causal com a aparência da tela.

O PID 28817 carrega os registros pequenos 800/770/769/766/773/774/765/762
pelo retorno `0x2af4f0`, consistente com o padrão da execução anterior do
Tutorial. O usuário relata que New Game foi para as lições e que há trechos
em alemão. Não há registro dos toques/estados internos para explicar a
transição; esse relato não é substituído por uma hipótese de toque incorreto.
O exemplo literal do texto foi solicitado para localizar sua origem.

A captura de tela posterior falhou porque o ADB deixou de listar o aparelho;
os logs recebidos foram preservados. Permanecem pendentes: discriminar a
seleção efetiva de menu/estado e testar a variante RAW após reconectar.

### Esclarecimento posterior do usuário

O usuário confirmou que **cancelou o tutorial**, chegou à **apresentação da
história** e viu o texto substituído por uma sequência de `||||||||`.
Depois, ao pular algumas telas introdutórias, relatou a volta da tela azul na
transição que identificou como entrada na batalha. Esse relato descreve o
caminho da campanha, e não deve ser reinterpretado como escolha do Tutorial.
As execuções anteriores com lições continuam sendo observações separadas.

O sintoma de barras já estava documentado na seção 4 da validação anterior.
Não foi possível obter nova captura nem logs da transição final, pois o ADB
estava sem aparelho conectado. Assim, **primeira batalha alcançada continua
sem comprovação**; existe relato de bloqueio nessa transição. A variante RAW
continua sem instalação/teste no aparelho.

Inspeção local dos primeiros 128 glifos na tabela embutida do ELF (offset de
arquivo `0x355e54`, 35 bytes/glifo, 2bpp, 10×14) produziu dígitos e letras
legíveis em `/tmp/fft-craft-continue-evidence/embedded-font.png`. Isso verifica
somente os bytes estáticos dessa tabela: não identifica a fonte/textura
efetivamente usada pela abertura, os códigos recebidos, a memória em runtime
ou as coordenadas desenhadas. Portanto, **a causa das barras permanece
pendente**; não há justificativa para substituir letras ou encurtar a prosa.

## Instalação da variante RAW e linha de base preservada

Após a reconexão, o USB listava Xiaomi MTP+ADB, mas o servidor da porta
5037 não mostrava dispositivos. O servidor **já existente na porta 5038**
listou `AIBUR4JBNBLNQKKZ` autorizado; usar, neste host,
`/var/tmp/fft-emu/Sdk/platform-tools/adb -P 5038`. Não foi necessário
desinstalar o app nem reiniciar o servidor que detinha a conexão.

Antes da instalação, foram recuperados os logs da execução PID 4806, às
12:26:44–12:29:24, da build com **targetSdk 21** (conferido novamente em
`dumpsys package` antes da troca). Os índices 160/161/153 apareceram no
chamador `0x2af6c8`. Às 12:29:24 os índices **860 e 912** retornaram **−1
em ambos os chamadores RAW**, junto da transição que o usuário relatou azul.
Recorte: [`RAW_BASELINE_TARGET21_20261218.log`](RAW_BASELINE_TARGET21_20261218.log).
Isso elimina a falta de logs dessa rota com targetSdk 21; não é uma medição
visual da batalha nem prova que o targetSdk cause a falha.

`adb -P 5038 -s AIBUR4JBNBLNQKKZ install -r FFT_raw_bounded_target21.apk`:
**Success**, às 12:35:29 de 18/12/2026. `dumpsys package` manteve versionCode
1002, minSdk 29 e **targetSdk 21**. O OBB permaneceu presente com
815.622.218 bytes; não foi regravado e seu hash não foi repetido nesta etapa.
O APK foi puxado de volta do caminho retornado por `pm path`: SHA-256
**`0db8071c53ce22a9d7d1d81cc6d26028d4cd67ff37399d12cf101d8828d0e9b4`**,
igual ao artefato experimental validado no host.

Coleta contínua iniciada antes da navegação manual em
`/tmp/fft-craft-continue-evidence/raw-bounded-target21.log` (servidor 5038).
O usuário foi avisado de que já pode abrir o jogo e repetir o fluxo.
**Estado deste registro: variante instalada, execução/efeito ainda pendentes.**
A hipótese da correção da transição azul continua aberta até observar o
retorno dos recursos e a tela após a cinemática.

## Reflexão / próximo gate

```text
Alvo: #720 / #725, RAW_GetBuf após cinemática
Tentativa: 1/3 (extensão comprimida truncada no legado)
Evidência: três streams não chegam ao EOF com a extensão antiga;
  adaptador C retorna 131072 B exatos nos seis pares do host
Hipótese da falha: a truncagem explica o retorno -1 e pode bloquear a transição
Mudança proposta: habilitar FFT_RAW_BOUNDED no APK de teste, sem remapear índices
Validação seguinte: usuário navega em New Game no Xiaomi; correlacionar logs e tela
Status: pendente em dispositivo; confirmado somente o contrato no host
```

Não concluídos: execução da variante RAW no aparelho, primeira batalha,
formulário legível (#743), equivalência dos recursos 1002/202000, consumidor
de 149, cadeia completa do som (#702), Settings e save/load. Nenhuma issue é
fechada com esta evidência. APK/OBB/payloads não são versionados.

## Adendo 2026-12-18 (sessão 3) — gatilho confirmado via `bptrace2`/logcat em dispositivo real

Sessão seguinte (ver `RE_BLUE_SCREEN_INVESTIGATION.md` §9) rodou com `FFT_DIAG=1`
(sem `FFT_RAW_BOUNDED`, ou seja, decodificador legado nos dois sites) e capturou,
pela primeira vez em dispositivo real, a cadeia completa confirmando a hipótese
deste documento: `raw caller=2afeec index=860 … result=-1` e `index=912 … result=-1`,
seguidos imediatamente de `error code=1 msg=LIBGU - DECODE - 01 caller=2aff94` e da
transição `onGotoNextMode(8)` (via `bptrace2`, ferramenta de `R01C_arm_evidence/`,
usada em vez de `lldb` depois de `lldb` falhar repetidamente neste aparelho — ver
§9 do documento citado). Isso fecha a validação "azul aparece e result=-1 para
860/912" do gate abaixo (metade confirmada: o `-1` causa o azul, via
`Error_SetError`); falta ainda a outra metade (`result>0` com `FFT_RAW_BOUNDED`).

```text
Tentativa: 2/3
Evidência: logcat + bptrace2 em dispositivo real confirmam
  raw(2afeec/2aff7c, index=860|912)=-1 -> Error_SetError(1,"LIBGU - DECODE - 01")
  -> onGotoNextMode(8) -> azul permanente (443 hits de Error_FrameRender, 0 de
  Main_FrameMove, decidindo H-Error vs H1 a favor de H-Error)
Mudança testada: build FFT_DIAG=1 FFT_RAW_BOUNDED=1 instalada no aparelho
Resultado: processo morreu com SIGSEGV numa thread AudioTrack antes de alcançar
  o ponto do gatilho (crash novo, não documentado antes, aparentemente não
  relacionado a RAW_GetBuf/azul — possivelmente #702); FFT_RAW_BOUNDED não foi
  exercitado contra 860/912 neste aparelho
Status: causa-raiz do azul confirmada; correção (FFT_RAW_BOUNDED ou mapa de
  registro correto para 860/912) ainda pendente de validação em dispositivo
```

Evidência: `docs/re-baseline/xiaomi_bptrace_20261218/` (`bptrace_run1_443hits_errmode.log`,
`bptrace_run2_seterr_trigger.log`, `logcat_fft_dat_run2.log`).

## Adendo 2026-12-18 (sessão 3, parte 2) — registro 860/912 confirmado correto em identidade (host)

Rodei `fft_decode_record` (`native/decoder/decode_record.c`, a mesma função que
`dat_android.c` chama em `read_record()`) contra `base/g2d.dat` extraído do OBB
local, nos registros **860 e 912 em identidade** (sem nenhum deslocamento):

```
record=860 compressed_size=1783  rc=OK written=131072 guards_intact=True capacity=131072
record=912 compressed_size=13860 rc=OK written=131072 guards_intact=True capacity=131072
```

Os dois decodificam perfeitamente para exatamente 131.072 B (capacidade de
`RAW_GetBuf`), guardas de 64 B intactas. Cabeçalho de tabela `t2=6` nos dois
(e nos vizinhos 845/858/859/861/862/897/910/911/913/914/927, todos também
`t2=6`, todos também 131.072 B) — um tipo de registro "raw" de tamanho fixo,
distinto dos registros de imagem TGA/BMP (`t2=0`) que os predicados P1/P2/P3
de `r01d_g2d_catalog_738.py` modelam; por isso `aceitavel=False` nesse script
(ele não modela este tipo), o que é esperado e não indica problema.

**Isto fecha a "Tentativa 1/3" com uma causa objetiva: o índice/registro já é
o correto (identidade); o `-1` em runtime vem do decodificador legado
(`original_decode`), não de um mapa de registro errado.** A correção
continua sendo `FFT_RAW_BOUNDED` (já implementada), sem precisar de nenhuma
entrada nova em `menu_record()`. Falta só validar em dispositivo que, com
`FFT_RAW_BOUNDED=1`, o retorno vira positivo e o azul some (ver
`RE_BLUE_SCREEN_INVESTIGATION.md` §9.5 para o estado dessa validação —
interrompida por um `SIGSEGV` de `AudioTrack` não relacionado).

## Xiaomi após o PR 836 em 19 de dezembro de 2026

**Resultado.** O processo 29463 registrou 40 chamadas RAW com 25 índices
distintos. Todas vieram de `0x2afeec` e retornaram 131.072 bytes em modo 0,
com `over=0`. O segundo endereço monitorado, `0x2aff7c`, não apareceu.
A sessão foi encerrada pelo jogador. Não há marcação de tela no log para
confirmar a conclusão da primeira batalha ou o resultado visual.

- [Extrato cronológico](RAW_XIAOMI_20261219.txt) com a inicialização e os 40 pares de decodificação e retorno.
- [Log filtrado completo](RAW_XIAOMI_20261219.log.gz) com 41.195 linhas entre 19:20:03.778 e 19:28:16.371, pelo relógio do aparelho.
- [Investigação do modo de execução](../RE_BLUE_SCREEN_INVESTIGATION.md) e [capacidade do destino](G2D_ENTRY149_CAPACITY_720.md).

### Instalação do guard de m_iMode (#738)

A única linha do filtro de integração foi

```text
12-19 19:20:03.778 I/FFT_DAT (29463): bounded g2d decoder ready
```

Em [dat_android.c](../../native/jni/dat_android.c), essa mensagem vem após
as verificações de endereço e a instalação de `frame_mode_guard` no BL
em `0x2b17e4`. Não houve mensagem de falha, correção de modo inválido
ou erro fatal no log filtrado. A instalação passou. O ramo que força Boot
permanece sem demonstração nesta execução. Os nove testes locais de
`test_frame_mode_guard_738.py` passaram.

### Índice solicitado e registro lido (#720)

Em cada par, a linha de `decode_g2d` imediatamente anterior ao retorno RAW
tem o mesmo processo, caller e índice. Os **40 registros lidos correspondem
ao índice menos 15**, inclusive 159 → 144 e 156 → 141. O texto fixo
`index_map=identity`, impresso por esta build, diverge das leituras observadas
e foi depois corrigido para `menu_record` em [dat_diag.c](../../native/jni/dat_diag.c). Para esta build, valem os campos `index` e `record`
do log, coerentes com [menu_record](../../native/jni/dat_menu.h).
Isso atualiza a hipótese de identidade registrada nas tentativas anteriores.

| Índice | Registro | Chamadas |
|---:|---:|---:|
| 156 | 141 | 1 |
| 159 | 144 | 1 |
| 828 | 813 | 1 |
| 830 | 815 | 1 |
| 831 | 816 | 2 |
| 834 | 819 | 1 |
| 860 | 845 | 1 |
| 864 | 849 | 1 |
| 865 | 850 | 4 |
| 912 | 897 | 1 |
| 913 | 898 | 3 |
| 990 | 975 | 1 |
| 991 | 976 | 4 |
| 992 | 977 | 1 |
| 994 | 979 | 2 |
| 995 | 980 | 1 |
| 996 | 981 | 1 |
| 998 | 983 | 1 |
| 999 | 984 | 3 |
| 1000 | 985 | 1 |
| 1001 | 986 | 2 |
| 1002 | 987 | 1 |
| 1003 | 988 | 3 |
| 1145 | 1130 | 1 |
| 1147 | 1132 | 1 |

**Limites.** Os índices 154 e 155 não apareceram nos dois sites RAW nesta
janela. A exclusão deles no código não foi exercitada. A lista acima é uma
amostra de uso real. Ainda falta observar o segundo caller e investigar
154/155 se surgirem em outra sessão. O tamanho retornado e `over=0`
não demonstram a correção visual dos recursos.

### Proveniência e reprodução

Xiaomi M2101K7BI, variante ARM32, commit
`f39afa40b6a0346606571ab37ad62f0f1bd166ce` com o merge `dfb426ba`.
Instalação por `adb install -r`. O OBB principal de 815.622.218 bytes já
estava no aparelho e foi preservado. Seu hash não foi medido nesta sessão.

| Artefato | SHA-256 |
|---|---|
| ELF original | `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc` |
| APK de diagnóstico assinado | `cfff829ffbe04ed3b9f0625c3c9060296bddd37ea9239477465887ac21585013` |
| Log descompactado | `631838e576b8b2cf0f82b69d7854ea474377302ebe99ac699ede4559bb5fbcfc` |

Para repetir a build em `FFT_Android_Mod`, executar
`FFT_DIAG=1 FFT_RAW_BOUNDED=1 bash scripts/build-dat-test.sh`.
O filtro de captura foi `adb logcat -v time FFT_DAT:I AndroidRuntime:E DEBUG:F '*:S'`.
Para reproduzir os dois greps e conferir a tradução a partir do arquivo salvo,
executar em `docs/re-baseline`

```sh
log=RAW_XIAOMI_20261219.log.gz
gzip -dc "$log" | sha256sum
zgrep -E 'bounded g2d decoder ready|integration failed|unexpected reference library|m_iMode guard' "$log"
zgrep 'raw caller=' "$log"
zgrep -E 'bounded g2d decoder ready| (raw )?caller=(2afeec|2aff7c) ' "$log" | cmp - RAW_XIAOMI_20261219.txt
```
