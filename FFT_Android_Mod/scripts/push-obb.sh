#!/bin/bash
# Envia o arquivo de expansão (.obb) para o caminho que o app espera no
# dispositivo/emulador conectado.
# Uso: scripts/push-obb.sh [ARQUIVO.obb]
#   Sem argumento: envia o OBB de referência de obb-data/ (em Android 13 traz o
#   defeito do formulário de nascimento, #743).
#   Com argumento: envia esse arquivo (ex.: o gerado por scripts/build-obb.sh),
#   sempre com o nome exato que o app exige no destino.
# Variáveis: ADB (caminho do adb; senão usa o do PATH ou do SDK em ANDROID_HOME,
#            ANDROID_SDK_ROOT ou ~/Android/Sdk). ANDROID_SERIAL escolhe o aparelho.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

OBB_SIZE=815622218
src="${1:-$OBB_LOCAL_PATH}"

if [ -z "${ADB:-}" ]; then
  ADB="$(command -v adb || true)"
  for sdk in "${ANDROID_HOME:-}" "${ANDROID_SDK_ROOT:-}" "$HOME/Android/Sdk"; do
    [ -n "$ADB" ] && break
    [ -n "$sdk" ] && [ -x "$sdk/platform-tools/adb" ] && ADB="$sdk/platform-tools/adb"
  done
fi
if [ -z "$ADB" ] || [ ! -x "$ADB" ]; then
  echo "adb não encontrado. Instale o platform-tools ou defina ADB=/caminho/do/adb." >&2
  exit 1
fi

if [ ! -f "$src" ]; then
  echo "Não encontrado: $src" >&2
  if [ "$src" = "$OBB_LOCAL_PATH" ]; then
    echo "Coloque o .obb em $OBB_DIR/ com esse nome exato (ou gere um com scripts/build-obb.sh)." >&2
  fi
  exit 1
fi
if [ "$(stat -c %s "$src")" != "$OBB_SIZE" ]; then
  echo "Tamanho inesperado em $src (esperado $OBB_SIZE bytes); não envio." >&2
  echo "Se for um ponteiro Git LFS, baixe o objeto: git lfs pull --include=\"obb-data/*.obb\"" >&2
  exit 1
fi

echo "== criando diretório no device =="
"$ADB" shell mkdir -p "$OBB_DEVICE_DIR"

echo "== enviando $(basename "$src") ($(du -h "$src" | cut -f1)) como $OBB_FILE_NAME =="
"$ADB" push "$src" "$OBB_DEVICE_DIR/$OBB_FILE_NAME"

echo "== confirmando no device =="
"$ADB" shell ls -la "$OBB_DEVICE_DIR/"
