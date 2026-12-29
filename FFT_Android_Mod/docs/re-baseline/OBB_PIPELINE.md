# Pipeline do OBB PT-BR (mapa de 28/12/2026)

Mapa do que gera o OBB traduzido a partir do OBB de referência do repositório. Levantado por leitura dos
scripts e dos docs; os passos marcados **confirmado** foram executados em 28/12/2026 no host (arquivos
temporários, sem tocar no aparelho nem em saves).

## Cadeia verificada (confirmado)

| # | Script | Entrada (SHA-256) | Saída (SHA-256) |
|---|---|---|---|
| 1 | `docs/re-tools/fix_opening_messages.py SAÍDA.obb` | `obb-data/main.202000…FFT_en2.obb` (`ca56bc16…`, Git LFS) | `c03ad640…` (desde #917, commit `6289a31e`) |
| 2 | `translation/tools/patch_story.py ENTRADA.obb SAÍDA.obb` | `c03ad640…` (pin no script) | `2a066fee…` |
| 2b | `translation/tools/patch_tutorial.py OBB` | `2a066fee…` (grava no próprio arquivo; confere o texto em inglês das 7 lições, dos rumores, das tarefas, da crônica, das biografias, das Escrituras e das frases das tarefas) | muda a cada tradução |
| 2c | `translation/tools/patch_world_menus.py OBB` | saída do 2b (grava no próprio arquivo; exige os endereços já corrigidos pelo passo 1) | muda a cada tradução |
| 3a | `translation/tools/patch_movies.py OBB PASTA` | `2a066fee…` (só lê; confere o marcador `ftyp` no offset de cada vídeo, sem pin de SHA) | 10 MP4 em `PASTA`, cada um com o tamanho exato da tabela `ptbr/movies.json` |
| 3b | `translation/tools/patch_movies.py --insert OBB PASTA` | `2a066fee…` (grava no próprio arquivo, que precisa ser uma cópia de trabalho) | sem o passo 2b: `39ed111846d6a573501d3ab3fc96d9fdc9a5208332f61069711e4511881f5368` |

- Os dois scripts recusam arquivo de entrada com SHA diferente do esperado e não sobrescrevem a saída.
- Até 27/12 o passo 1 gerava `cf53f32b…` (commit `ccf05ceb`, #743), e o `patch_story.py` fixava esse valor.
  O commit `6289a31e` (#917) passou a corrigir também o cabeçalho da entrada 38; a saída mudou e o pin do
  passo 2 ficou obsoleto (o script recusava com `OBB original inesperado`). Reproduzido: a versão `ccf05ceb`
  do passo 1 gera exatamente `cf53f32b…`.
- Os dois patches não se sobrepõem: #917 altera 52 bytes (offsets 15 204 400–15 204 478); o `patch_story.py`
  altera 741 211 bytes (4 604 094–12 191 577). Comparação byte a byte de uma execução; não é prova geral.
- Cadeia completa executada em 28/12/2026 no host, em arquivos temporários (~6 min: ~4 min para os vídeos 00–07,
  ~1 min para 09 e 11). Diferenças do OBB final em relação ao do passo 1: 741 211 bytes na história e
  240 030 385 bytes nos vídeos; **0 bytes fora dessas regiões** e a região do #917 intacta. Os vídeos ocupam
  os bytes 237 133 824–529 003 624, disjuntos dos outros patches, então a ordem entre 2 e 3 não altera o resultado.
- Cobertura de vídeos: a tabela `ptbr/movies.json` tem 10 vídeos (00–07, 09, 11); o OBB tem 12 MP4 (00–11) e
  não foi verificado se 08 e 10 têm legenda a traduzir.
- O SHA final `39ed1118…` vem de **uma única execução**. O MP4 depende da versão do ffmpeg/libx264, então o SHA
  pode variar em outra máquina mesmo com o tamanho exato; determinismo não testado.
- Não instalado nem aberto no aparelho; nenhum save foi tocado. O OBB final não foi validado visualmente.

### Dependências do passo 3 (não estão no docstring do `patch_movies.py`)

- ffmpeg com libx264, Pillow, numpy e a fonte `/usr/share/fonts/opentype/urw-base35/P052-Roman.otf` (caminho fixo).
- **OpenCV (`cv2`)**, importado por `intro_movie.py` para o vídeo 09 (abertura). Sem ele, a geração falha no 09
  com `ModuleNotFoundError: No module named 'cv2'` (reproduzido). Nesta verificação foi usado um ambiente
  virtual descartável com `opencv-python-headless` (cv2 5.1.0).

## Fora da cadeia verificada (pendente)

| Script | O que faz | Lacuna |
|---|---|---|
| `translation/tools/repack_fftpack.py` | Reconstrói `fftpack.bin` (entradas 36–43) a partir de `translation/ptbr/*.json`. | Caminhos fixos de outra máquina (`/home/c1c3ru/Downloads/...`, pendrive) e saída em `/tmp/fft_work/fftpack_new.bin`; nada no repositório consome esse arquivo. Sem alterações desde o commit inicial (14/10/2026). Papel atual (possivelmente substituído pelo passo 1) não confirmado. |
| `translation/tools/build_help_blocks.py`, `build_system_messages.py` | Blocos de ajuda embutidos na `libgl2jni.so`. | Afetam o APK (chamados por `scripts/build.sh`), não o OBB. |
| `scripts/push-obb.sh` | Copia `obb-data/*.obb` para o aparelho. | Envia o arquivo de `obb-data/`, que continua sendo o de referência (com o defeito da #743). |

## Pontos em aberto

- O que "original" significa (parcialmente resolvido em 28/12/2026): comparação cluster a cluster (4096 B) entre
  `obb-data/*.obb` (`ca56bc16…`) e o OBB embutido no ZIP, com os clusters mapeados aos arquivos da imagem
  FAT32, mostrou que **só `/base/fftpack.bin` difere** (50 304 de 52 041 clusters, ~97% do arquivo), mais 6
  clusters fora de arquivos (boot/FAT/diretórios, não investigados). Vídeos, cenas da história e gráficos são
  idênticos nos dois. Consequências: (a) é consistente com o ZIP ser o inglês e `ca56bc16…` ter o texto do
  sistema em PT-BR (o `fftpack.bin` guarda essas entradas), mas o texto **não foi lido** para confirmar o
  idioma; (b) `ca56bc16…` não traz legendas de vídeo nem falas da história, o que combina com a ordem
  `fix_opening_messages` → `patch_story` → `patch_movies`. Por que ~97% do arquivo difere (mais do que as
  entradas 36–43) não foi investigado.
- O README ainda diz que `obb-data/` está fora do git; o arquivo está em Git LFS.
- Distribuição do OBB corrigido (#743): decisão do mantenedor pendente.

## Reproduzir a cadeia verificada

A partir de `FFT_Android_Mod`, com saídas inexistentes (cada OBB ocupa ~816 MB; os MP4 somam ~240 MB):

```bash
python3 -B docs/re-tools/fix_opening_messages.py /tmp/opening.obb
python3 -B translation/tools/patch_story.py /tmp/opening.obb /tmp/story.obb
python3 -B translation/tools/patch_tutorial.py /tmp/story.obb            # grava em /tmp/story.obb
python3 -B translation/tools/patch_world_menus.py /tmp/story.obb         # menus das cidades e taverna
mkdir /tmp/mp4
python3 -B translation/tools/patch_movies.py /tmp/story.obb /tmp/mp4      # exige cv2, ffmpeg, Pillow, numpy
python3 -B translation/tools/patch_movies.py --insert /tmp/story.obb /tmp/mp4   # grava em /tmp/story.obb
```
