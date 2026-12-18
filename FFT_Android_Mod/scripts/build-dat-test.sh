#!/bin/bash
# Build an isolated ARM-only test APK. Never rebuild or sign over the reference.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$PROJECT_ROOT"
test -f "$KEYSTORE"
echo 'bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc  src/lib/armeabi/libgl2jni.so' | sha256sum -c -
NDK=${ANDROID_NDK_HOME:-$HOME/Android/Sdk/ndk/28.2.13676358}
mkdir -p build
stage=$(mktemp -d "$BUILD_DIR/dat.XXXXXXXX")
echo "Stage $stage"
mkdir -p "$stage"/{scripts,src/lib/armeabi}
cp scripts/{build,env}.sh "$stage/scripts/"
ln -s "$PROJECT_ROOT/keystore" "$stage/keystore"
cp -r src/{AndroidManifest.xml,apktool.yml,original,res,smali} "$stage/src/"
# Recursive NDK linker reservations are available from Android 10.
sed -i 's/minSdkVersion: 14$/minSdkVersion: 29/' "$stage/src/apktool.yml"
cp src/lib/armeabi/libgl2jni.so "$stage/src/lib/armeabi/"
decoder=native/decoder
if [[ ! -f "$decoder/decode_record.c" ]]; then
    # Branches predating PR 719 can use its exact, locally fetched sources.
    decoder="$stage/decoder"
    mkdir "$decoder"
    for name in decode_record.c decode_record.h; do
        git show "65da8b4b442a665d6348d71257fc8f5112e89ca9:FFT_Android_Mod/native/decoder/$name" > "$decoder/$name"
    done
fi
# FFT_DIAG=1 adds log-only hooks (#702, #720, #743). Game behavior is unchanged.
diag=()
if [[ ${FFT_DIAG:-0} == 1 ]]; then
    diag=(-DFFT_DIAG native/jni/dat_diag.c)
fi
"$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/armv7a-linux-androideabi21-clang" \
  -std=gnu11 -marm -fPIC -shared -O2 -Wall -Wextra -Werror -I"$decoder" \
  "${diag[@]}" native/jni/{dat_android,splice_runtime}.c "$decoder/decode_record.c" \
  -Lsrc/lib/armeabi -lgl2jni -lz -llog -ldl -Wl,--no-undefined,-soname,libfftdat.so \
  -o "$stage/src/lib/armeabi/libfftdat.so"
"$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/armv7a-linux-androideabi29-clang" -std=gnu11 -fPIC -shared -O2 -Wall -Werror native/jni/dat_loader.c -ldl -llog -Wl,--no-undefined,-soname,libfftloader.so -o "$stage/src/lib/armeabi/libfftloader.so"
lib="$stage/src/smali/com/square_enix/FFT_Android/GL2JNILib.smali"
sed -i '/const-string v0, "gl2jni"/i\    const-string v0, "fftloader"\n    invoke-static {v0}, Ljava/lang/System;->loadLibrary(Ljava/lang/String;)V\n    const-string v0, "fftdat"\n    invoke-static {v0}, Ljava/lang/System;->loadLibrary(Ljava/lang/String;)V\n' "$lib"
grep -q '"fftdat"' "$lib"
bash "$stage/scripts/build.sh"
sha256sum "$stage/build/FFT_Android_Mod-signed.apk"
