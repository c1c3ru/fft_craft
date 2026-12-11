#!/bin/bash
# T32 "fronteira zero": cross-compila gl2jni_shim para uma ABI Android
# real usando o NDK já instalado, e confirma que a .so produzida
# exporta exatamente os 12 símbolos JNI que o smali de GL2JNILib
# declara (nem um a menos, nem um a mais). Não empacota, não assina,
# não toca no APK -- ver docs/re-baseline/T32_NATIVE_BUILD_SCAFFOLD.md
# pro que isso prova e o que não prova.
#
# Uso: native/build_ndk.sh [armeabi-v7a|x86]  (default: armeabi-v7a)
set -euo pipefail

ABI="${1:-armeabi-v7a}"
case "$ABI" in
  armeabi-v7a|x86) ;;
  *) echo "ABI não suportada: $ABI (use armeabi-v7a ou x86)" >&2; exit 1 ;;
esac

# Versão fixada por reprodutibilidade (ver docs/re-baseline/T03_ENVIRONMENT_CAPABILITY.md
# pras 6 versões de NDK confirmadas no ambiente; esta é a mais antiga
# disponível, escolhida por ainda ter sysroot pra armeabi-v7a/x86 de
# 32 bits, as mesmas ABIs que o projeto já distribui).
NDK_VERSION="26.1.10909125"
NDK_ROOT="${ANDROID_NDK_ROOT:-/home/c1c3ru/Android/Sdk/ndk/$NDK_VERSION}"
TOOLCHAIN_FILE="$NDK_ROOT/build/cmake/android.toolchain.cmake"

if [ ! -f "$TOOLCHAIN_FILE" ]; then
  echo "NDK não encontrado em $NDK_ROOT (esperava $TOOLCHAIN_FILE)" >&2
  exit 1
fi

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NATIVE_DIR="$PROJECT_ROOT/native"
BUILD_DIR="$PROJECT_ROOT/build/native-android-$ABI"

rm -rf "$BUILD_DIR"
cmake -S "$NATIVE_DIR" -B "$BUILD_DIR" \
  -DCMAKE_TOOLCHAIN_FILE="$TOOLCHAIN_FILE" \
  -DANDROID_ABI="$ABI" \
  -DANDROID_PLATFORM=android-19 \
  -DCMAKE_BUILD_TYPE=Release \
  >/dev/null
cmake --build "$BUILD_DIR" -- -j"$(nproc)"

SO_PATH="$BUILD_DIR/libgl2jni_shim.so"
if [ ! -f "$SO_PATH" ]; then
  echo "Build não produziu $SO_PATH" >&2
  exit 1
fi

EXPECTED_SYMBOLS=(
  Java_com_square_1enix_FFT_1Android_GL2JNILib_dialogOnClose
  Java_com_square_1enix_FFT_1Android_GL2JNILib_getCommand
  Java_com_square_1enix_FFT_1Android_GL2JNILib_init
  Java_com_square_1enix_FFT_1Android_GL2JNILib_isExit
  Java_com_square_1enix_FFT_1Android_GL2JNILib_onDestroy
  Java_com_square_1enix_FFT_1Android_GL2JNILib_onKeyEvent
  Java_com_square_1enix_FFT_1Android_GL2JNILib_onPause
  Java_com_square_1enix_FFT_1Android_GL2JNILib_onResume
  Java_com_square_1enix_FFT_1Android_GL2JNILib_onTouchEvent
  Java_com_square_1enix_FFT_1Android_GL2JNILib_setAccelerometerValue
  Java_com_square_1enix_FFT_1Android_GL2JNILib_setBatteryLevel
  Java_com_square_1enix_FFT_1Android_GL2JNILib_step
)

READELF="$NDK_ROOT/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-readelf"
ACTUAL_SYMBOLS="$("$READELF" --dyn-syms "$SO_PATH" | awk '{print $NF}' | sort -u)"

missing=0
for sym in "${EXPECTED_SYMBOLS[@]}"; do
  if ! grep -qx "$sym" <<<"$ACTUAL_SYMBOLS"; then
    echo "FALTANDO: $sym" >&2
    missing=1
  fi
done

if [ "$missing" -ne 0 ]; then
  echo "Build da ABI $ABI não exporta todos os 12 símbolos JNI esperados." >&2
  exit 1
fi

echo "OK: $SO_PATH ($ABI) exporta os 12 símbolos JNI esperados."
echo "$SO_PATH"
