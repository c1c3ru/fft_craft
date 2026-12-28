#!/bin/bash
# Instala o APK assinado mais recente em um dispositivo/emulador conectado.
# Uso: scripts/install.sh [--launch]
# Variáveis: ADB (caminho do adb; senão PATH/SDK); ANDROID_SERIAL escolhe o aparelho.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

resolve_adb || exit 1

if [ ! -f "$SIGNED_APK" ]; then
  echo "Nenhum build encontrado. Rode scripts/build.sh primeiro." >&2
  exit 1
fi

"$ADB" install -r "$SIGNED_APK"

if [ "${1:-}" = "--launch" ]; then
  "$ADB" shell am start -n "$PACKAGE_NAME/$LAUNCHER_ACTIVITY"
fi

cat <<EOF

Lembrete: o jogo só passa da tela de verificação de arquivos se existir

  $OBB_DEVICE_DIR/$OBB_FILE_NAME

no dispositivo/emulador (scripts/push-obb.sh envia). Veja docs/REVERSE_ENGINEERING_NOTES.md.
EOF
