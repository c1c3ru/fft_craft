#!/bin/bash
# Variáveis compartilhadas por todos os scripts deste projeto.
# Dá "source" neste arquivo; não execute diretamente.
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

APKTOOL_JAR="${APKTOOL_JAR:-/home/c1c3ru/.local/share/apktool/apktool_3.0.3.jar}"
BUILD_TOOLS="${BUILD_TOOLS:-/home/c1c3ru/Android/Sdk/build-tools/36.0.0}"
# zipalign/apksigner: usa BUILD_TOOLS se estiverem lá; senão o que houver no PATH.
ZIPALIGN="$BUILD_TOOLS/zipalign"
[ -x "$ZIPALIGN" ] || ZIPALIGN="$(command -v zipalign || echo "$ZIPALIGN")"
APKSIGNER="$BUILD_TOOLS/apksigner"
[ -x "$APKSIGNER" ] || APKSIGNER="$(command -v apksigner || echo "$APKSIGNER")"

ORIGINAL_APK="$PROJECT_ROOT/original/FFT_By_MortalGx.apk"
SRC_DIR="$PROJECT_ROOT/src"
BUILD_DIR="$PROJECT_ROOT/build"
KEYSTORE="$PROJECT_ROOT/keystore/debug.keystore"
KEYSTORE_PASS="android"
KEY_ALIAS="androiddebugkey"

PACKAGE_NAME="com.square_enix.android_googleplay.FFT_en2"
LAUNCHER_ACTIVITY="com.square_enix.FFT_Android.LicenseCheckerActivity"

OBB_DIR="$PROJECT_ROOT/obb-data"
OBB_FILE_NAME="main.202000.$PACKAGE_NAME.obb"
OBB_LOCAL_PATH="$OBB_DIR/$OBB_FILE_NAME"
OBB_DEVICE_DIR="/sdcard/Android/obb/$PACKAGE_NAME"

UNSIGNED_APK="$BUILD_DIR/FFT_Android_Mod-unsigned.apk"
ALIGNED_APK="$BUILD_DIR/FFT_Android_Mod-aligned.apk"
SIGNED_APK="$BUILD_DIR/FFT_Android_Mod-signed.apk"

# Define ADB: variável ADB, senão o adb do PATH, senão o SDK (ANDROID_HOME,
# ANDROID_SDK_ROOT ou ~/Android/Sdk). Retorna 1 se não achar.
resolve_adb() {
  if [ -z "${ADB:-}" ]; then
    ADB="$(command -v adb || true)"
    local sdk
    for sdk in "${ANDROID_HOME:-}" "${ANDROID_SDK_ROOT:-}" "$HOME/Android/Sdk"; do
      [ -n "$ADB" ] && break
      [ -n "$sdk" ] && [ -x "$sdk/platform-tools/adb" ] && ADB="$sdk/platform-tools/adb"
    done
  fi
  if [ -z "$ADB" ] || [ ! -x "$ADB" ]; then
    echo "adb não encontrado. Instale o platform-tools ou defina ADB=/caminho/do/adb." >&2
    return 1
  fi
}

apktool() {
  if [[ -f $APKTOOL_JAR ]]; then
    java -jar "$APKTOOL_JAR" "$@"
  else
    # Distro apktool 2.x needs aapt2 to be selected explicitly.
    command apktool "$@" --use-aapt2 --aapt "${AAPT2:-$(command -v aapt2)}"
  fi
}
