#!/bin/bash
# Compila src/ -> APK alinhado e assinado em build/.
# Uso: scripts/build.sh
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
cd "$PROJECT_ROOT"

mkdir -p "$BUILD_DIR"

if [ ! -f "$KEYSTORE" ]; then
  echo "== Nenhuma keystore encontrada; gerando uma de debug em $KEYSTORE =="
  keytool -genkeypair -v -keystore "$KEYSTORE" -storepass "$KEYSTORE_PASS" \
    -alias "$KEY_ALIAS" -keypass "$KEYSTORE_PASS" -keyalg RSA -keysize 2048 \
    -validity 10000 -dname "CN=Android Debug,O=Android,C=US"
fi

echo 'bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc  src/lib/armeabi/libgl2jni.so' | sha256sum -c -

# #738: integra o adaptador nativo (decoder limitado de g2d.dat + guarda de
# m_iMode) na build de produção. Sem ele o jogo trava de forma intermitente
# ao decodificar g2d.dat (ver docs/RE_BLUE_SCREEN_INVESTIGATION.md e a issue
# #738). Mesma técnica de scripts/build-dat-test.sh (FFT_DIAG+FFT_RAW_BOUNDED),
# validada em aparelho real em 2026-12-22 (menu -> primeira batalha sem crash).
# Builda só para armeabi: o patch faz splice de `bl` ARM em endereços fixos de
# libgl2jni.so e não tem equivalente para a lib/x86 (ver test_dat_android_apk.py,
# que espera só lib/armeabi/{fftdat,fftloader,gl2jni}.so no APK final).
NDK=${ANDROID_NDK_HOME:-$HOME/Android/Sdk/ndk/28.2.13676358}
stage=$(mktemp -d "$BUILD_DIR/prod.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage"/src/lib/armeabi
cp -r src/{AndroidManifest.xml,apktool.yml,original,res,smali} "$stage/src/"
cp src/lib/armeabi/libgl2jni.so "$stage/src/lib/armeabi/"
# Reserva de endereço recursiva do linker (ANDROID_DLEXT_RESERVED_ADDRESS_RECURSIVE,
# usada por native/jni/dat_loader.c) só existe a partir do Android 10.
sed -i 's/minSdkVersion: 14$/minSdkVersion: 29/' "$stage/src/apktool.yml"
# apktool 2.x/aapt2 senão eleva targetSdk a minSdk (29), mudando permissões.
sed -i '/<manifest /a\    <uses-sdk android:minSdkVersion="29" android:targetSdkVersion="21"/>' "$stage/src/AndroidManifest.xml"

echo "== compila libfftdat.so (adaptador + decoder limitado) =="
# #917: blocos de ajuda PT-BR, gerados a partir da biblioteca e da tradução.
mkdir -p "$stage/help"
python3 -B translation/tools/build_help_blocks.py "$stage/help"
python3 -B translation/tools/build_system_messages.py "$stage/help"
python3 -B translation/tools/build_battle_lessons.py "$stage/help"
"$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/armv7a-linux-androideabi21-clang" \
  -std=gnu11 -marm -fPIC -shared -O2 -Wall -Wextra -Werror -Inative/decoder \
  -DFFT_DIAG -DFFT_RAW_BOUNDED native/jni/{dat_android,dat_music,splice_runtime,dat_diag}.c \
  -DFFT_HELP_PTBR native/jni/dat_{help,messages,lessons,places,banners}.c \
  -Inative/jni native/jni/places/{places_ptbr.c,places_sheet.S} "$stage"/help/{help_ptbr.S,messages_ptbr.c,lessons_ptbr.c} \
  native/decoder/decode_record.c \
  -Lsrc/lib/armeabi -lgl2jni -lz -llog -ldl -Wl,--no-undefined,-soname,libfftdat.so \
  -o "$stage/src/lib/armeabi/libfftdat.so"

echo "== compila libfftloader.so (reserva de endereço + dlopen_ext) =="
"$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/armv7a-linux-androideabi29-clang" \
  -std=gnu11 -fPIC -shared -O2 -Wall -Werror native/jni/dat_loader.c -ldl -llog \
  -Wl,--no-undefined,-soname,libfftloader.so -o "$stage/src/lib/armeabi/libfftloader.so"

lib="$stage/src/smali/com/square_enix/FFT_Android/GL2JNILib.smali"
sed -i '/const-string v0, "gl2jni"/i\    const-string v0, "fftloader"\n    invoke-static {v0}, Ljava/lang/System;->loadLibrary(Ljava/lang/String;)V\n    const-string v0, "fftdat"\n    invoke-static {v0}, Ljava/lang/System;->loadLibrary(Ljava/lang/String;)V\n' "$lib"
grep -q '"fftdat"' "$lib"

echo "== apktool build =="
apktool b "$stage/src" -o "$UNSIGNED_APK"
rm -rf "$stage/src/build"   # cache interno do apktool; não é fonte editável

echo "== zipalign =="
"$ZIPALIGN" -p -f 4 "$UNSIGNED_APK" "$ALIGNED_APK"

echo "== apksigner sign =="
"$APKSIGNER" sign \
  --ks "$KEYSTORE" --ks-pass "pass:$KEYSTORE_PASS" --key-pass "pass:$KEYSTORE_PASS" \
  --ks-key-alias "$KEY_ALIAS" \
  --v1-signing-enabled true --v2-signing-enabled true --v3-signing-enabled true \
  --out "$SIGNED_APK" "$ALIGNED_APK"

echo "== apksigner verify =="
"$APKSIGNER" verify --print-certs "$SIGNED_APK"

echo
echo "APK pronto: $SIGNED_APK"
