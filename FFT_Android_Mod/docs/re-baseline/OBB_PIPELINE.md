# Pipeline do OBB PT-BR (mapa de 28/12/2026)

Mapa do que gera o OBB traduzido a partir do OBB de referência do repositório. Levantado por leitura dos
scripts e dos docs; os passos marcados **confirmado** foram executados em 28/12/2026 no host (arquivos
temporários, sem tocar no aparelho nem em saves).

## Cadeia verificada (confirmado)

| # | Script | Entrada (SHA-256) | Saída (SHA-256) |
|---|---|---|---|
| 1 | `docs/re-tools/fix_opening_messages.py SAÍDA.obb` | `obb-data/main.202000…FFT_en2.obb` (`ca56bc16…`, Git LFS) | `c03ad640…` (desde #917, commit `6289a31e`) |
| 2 | `translation/tools/patch_story.py ENTRADA.obb SAÍDA.obb` | `c03ad640…` (pin no script) | `ed449954…` |

- Os dois scripts recusam arquivo de entrada com SHA diferente do esperado e não sobrescrevem a saída.
- Até 27/12 o passo 1 gerava `cf53f32b…` (commit `ccf05ceb`, #743), e o `patch_story.py` fixava esse valor.
  O commit `6289a31e` (#917) passou a corrigir também o cabeçalho da entrada 38; a saída mudou e o pin do
  passo 2 ficou obsoleto (o script recusava com `OBB original inesperado`). Reproduzido: a versão `ccf05ceb`
  do passo 1 gera exatamente `cf53f32b…`.
- Os dois patches não se sobrepõem: #917 altera 52 bytes (offsets 15 204 400–15 204 478); o `patch_story.py`
  altera 741 211 bytes (4 604 094–12 191 577). Comparação byte a byte de uma execução; não é prova geral.

## Fora da cadeia verificada (pendente)

| Script | O que faz | Lacuna |
|---|---|---|
| `translation/tools/patch_movies.py` | Gera MP4 com legenda PT-BR e, com `--insert`, grava no OBB (`r+b`). Exige ffmpeg com libx264, Pillow e a fonte P052. O vídeo de abertura usa `intro_movie.py`. | Ordem em relação ao passo 2 e SHA de entrada não verificados. |
| `translation/tools/repack_fftpack.py` | Reconstrói `fftpack.bin` (entradas 36–43) a partir de `translation/ptbr/*.json`. | Caminhos fixos de outra máquina (`/home/c1c3ru/Downloads/...`, pendrive) e saída em `/tmp/fft_work/fftpack_new.bin`; nada no repositório consome esse arquivo. Papel atual (possivelmente substituído pelo passo 1) não confirmado. |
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

A partir de `FFT_Android_Mod`, com saídas inexistentes (cada OBB ocupa ~816 MB):

```bash
python3 -B docs/re-tools/fix_opening_messages.py /tmp/opening.obb
python3 -B translation/tools/patch_story.py /tmp/opening.obb /tmp/story.obb
```
