#!/bin/bash
# Gera o OBB PT-BR corrigido a partir do OBB de referência (obb-data/, Git LFS).
# Cadeia (ver docs/re-baseline/OBB_PIPELINE.md):
#   1. docs/re-tools/fix_opening_messages.py   (#743/#917: endereços das mensagens)
#   2. translation/tools/patch_story.py         (falas da história)
#   3. translation/tools/patch_tutorial.py      (tutorial, taverna, crônica, biografias, Escrituras)
#      translation/tools/patch_world_menus.py   (menus das cidades e falas da taverna)
#      translation/tools/patch_images.py        (objetivos, rótulos e nomes de lugares, que são imagem)
#      translation/tools/unit_sheet.py          (palavras da folha de personagens)
#   4. translation/tools/patch_movies.py        (legendas dos vídeos; pulado com --sem-videos)
#
# Uso: scripts/build-obb.sh [--verificar] [--sem-videos] [SAÍDA.obb]
#   --verificar   confere entrada, dependências e espaço em disco e sai, sem gerar nada.
#   --sem-videos  só os passos 1 a 3 (segundos, em vez de ~6 min); basta para testar texto.
#   SAÍDA.obb     padrão: build/obb/<nome do OBB do jogo>. Não pode existir nem ficar em obb-data/.
# Variável: PYTHON (padrão python3) — use para apontar um venv com opencv-python-headless.
#
# Nunca escreve em obb-data/ e nunca toca em aparelho ou saves. Para enviar ao aparelho,
# o OBB precisa ter exatamente o nome main.202000.<pacote>.obb no destino (o comando
# abaixo, impresso ao final, já faz isso).
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
cd "$PROJECT_ROOT"

PYTHON="${PYTHON:-python3}"
OBB_SIZE=815622218
FONT="/usr/share/fonts/opentype/urw-base35/P052-Roman.otf"  # caminho fixo em patch_movies.py

verificar=0
videos=1
out=""
for arg in "$@"; do
  case "$arg" in
    --verificar) verificar=1 ;;
    --sem-videos) videos=0 ;;
    -h|--help|--ajuda) sed -n '2,18p' "${BASH_SOURCE[0]}"; exit 0 ;;
    -*) echo "Opção desconhecida: $arg" >&2; exit 2 ;;
    *) [ -z "$out" ] || { echo "Mais de uma saída informada." >&2; exit 2; }; out="$arg" ;;
  esac
done
out="${out:-$BUILD_DIR/obb/$OBB_FILE_NAME}"

# --- saída: segura antes de qualquer trabalho caro ---
out_abs="$(realpath -m "$out")"
ref_abs="$(realpath -m "$OBB_DIR")"
case "$out_abs/" in
  "$ref_abs"/*) echo "Recusado: a saída não pode ficar em obb-data/ (é o OBB de referência)." >&2; exit 1 ;;
esac
if [ -e "$out_abs" ]; then
  echo "Recusado: $out_abs já existe (não sobrescrevo)." >&2
  exit 1
fi

# --- entrada ---
if [ ! -f "$OBB_LOCAL_PATH" ]; then
  echo "Não encontrado: $OBB_LOCAL_PATH" >&2
  exit 1
fi
# (captura antes do grep: "grep -q" fecha o pipe cedo e, com pipefail, daria falso resultado)
cabecalho="$(head -c 64 "$OBB_LOCAL_PATH" | tr -d '\0' || true)"
if grep -q "git-lfs.github.com" <<<"$cabecalho"; then
  echo "$OBB_LOCAL_PATH é um ponteiro Git LFS, não o OBB." >&2
  echo "Baixe o objeto (~816 MB, pode gerar custo de banda): git lfs pull --include=\"$OBB_LOCAL_PATH\"" >&2
  exit 1
fi
if [ "$(stat -c %s "$OBB_LOCAL_PATH")" != "$OBB_SIZE" ]; then
  echo "Tamanho inesperado em $OBB_LOCAL_PATH (esperado $OBB_SIZE bytes)." >&2
  exit 1
fi

# --- dependências ---
"$PYTHON" -c "import PIL" >/dev/null 2>&1 || { echo "Falta o módulo Python PIL (pillow), usado nas imagens." >&2; exit 1; }
if [ "$videos" = 1 ]; then
  faltam=()
  command -v ffmpeg >/dev/null 2>&1 || faltam+=("ffmpeg")
  if command -v ffmpeg >/dev/null 2>&1; then
    codificadores="$(ffmpeg -hide_banner -encoders 2>/dev/null || true)"
    grep -q libx264 <<<"$codificadores" || faltam+=("ffmpeg com libx264")
  fi
  for mod in numpy PIL cv2; do
    "$PYTHON" -c "import $mod" >/dev/null 2>&1 || faltam+=("módulo Python $mod")
  done
  [ -f "$FONT" ] || faltam+=("fonte $FONT (pacote fonts-urw-base35)")
  if [ "${#faltam[@]}" -gt 0 ]; then
    echo "Faltam dependências dos vídeos:" >&2
    printf '  - %s\n' "${faltam[@]}" >&2
    echo "cv2 vem de opencv-python-headless; use PYTHON=/caminho/do/venv/bin/python, ou --sem-videos." >&2
    exit 1
  fi
fi

# --- espaço em disco: 2 OBBs intermediários (+ ~0,6 GB de vídeos) ---
mkdir -p "$BUILD_DIR"
need_mb=1800
[ "$videos" = 1 ] && need_mb=2500
free_mb=$(( $(df -Pk "$BUILD_DIR" | awk 'NR==2{print $4}') / 1024 ))
if [ "$free_mb" -lt "$need_mb" ]; then
  echo "Espaço insuficiente em $BUILD_DIR: ${free_mb} MB livres, preciso de ~${need_mb} MB." >&2
  exit 1
fi

if [ "$verificar" = 1 ]; then
  echo "OK: entrada, dependências e espaço conferidos. Saída seria: $out_abs"
  exit 0
fi

stage=$(mktemp -d "$BUILD_DIR/obb.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT

echo "== 1/4 endereços das mensagens (fix_opening_messages) =="
"$PYTHON" -B docs/re-tools/fix_opening_messages.py "$stage/opening.obb"

echo "== 2/4 falas da história (patch_story) =="
"$PYTHON" -B translation/tools/patch_story.py "$stage/opening.obb" "$stage/story.obb"
rm -f "$stage/opening.obb"

echo "== 3/4 tutorial, taverna, crônica e cidades (patch_tutorial, patch_world_menus) =="
"$PYTHON" -B translation/tools/patch_tutorial.py "$stage/story.obb"
"$PYTHON" -B translation/tools/patch_world_menus.py "$stage/story.obb"
"$PYTHON" -B translation/tools/patch_images.py "$stage/story.obb"
"$PYTHON" -B translation/tools/unit_sheet.py "$stage/story.obb"

if [ "$videos" = 1 ]; then
  echo "== 4/4 legendas dos vídeos (patch_movies; ~5 min) =="
  mkdir "$stage/mp4"
  "$PYTHON" -B translation/tools/patch_movies.py "$stage/story.obb" "$stage/mp4"
  "$PYTHON" -B translation/tools/patch_movies.py --insert "$stage/story.obb" "$stage/mp4"
else
  echo "== 4/4 vídeos pulados (--sem-videos) =="
fi

mkdir -p "$(dirname "$out_abs")"
mv "$stage/story.obb" "$out_abs"

echo
echo "OBB gerado: $out_abs ($(du -h "$out_abs" | cut -f1))"
sha256sum "$out_abs"
echo "O SHA muda a cada rodada de tradução e, nos vídeos, com a versão do ffmpeg; confira o tamanho, não um SHA fixo."
echo "Enviar ao aparelho (nome exato no destino; não passa por obb-data/):"
echo "  adb shell mkdir -p $OBB_DEVICE_DIR && adb push \"$out_abs\" \"$OBB_DEVICE_DIR/$OBB_FILE_NAME\""
