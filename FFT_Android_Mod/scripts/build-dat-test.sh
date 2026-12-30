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
# Since #738, build.sh itself compiles libfftdat.so/libfftloader.so with its
# own hardcoded flags (no diag) and injects the smali loadLibrary calls, both
# already done below with this script's own diag flags; strip that block so
# the staged build.sh only packages (apktool/zipalign/apksigner) what is
# already built here, instead of silently overwriting it without FFT_DIAG*.
sed -i '/== compila libfftdat.so/,/^grep -q/d' "$stage/scripts/build.sh"
# Its own stage only copies libgl2jni.so (the block above compiled the other
# two there); make it also carry over this script's already-built pair.
sed -i '/cp src\/lib\/armeabi\/libgl2jni.so/a\  cp src/lib/armeabi/libfftdat.so src/lib/armeabi/libfftloader.so "$stage/src/lib/armeabi/"' "$stage/scripts/build.sh"
ln -s "$PROJECT_ROOT/keystore" "$stage/keystore"
cp -r src/{AndroidManifest.xml,apktool.yml,original,res,smali} "$stage/src/"
# Recursive NDK linker reservations are available from Android 10.
sed -i 's/minSdkVersion: 14$/minSdkVersion: 29/' "$stage/src/apktool.yml"
# apktool 2.x/aapt2 otherwise raises targetSdk to minSdk (29), changing
# permissions and preventing install -r over the existing targetSdk 21 build.
sed -i '/<manifest /a\    <uses-sdk android:minSdkVersion="29" android:targetSdkVersion="21"/>' "$stage/src/AndroidManifest.xml"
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
# FFT_DIAG=1 adds the sound hooks (dat_diag.c). FFT_RAW_BOUNDED=1 is a separate
# experiment using the bounded decoder at those two sites, with no index map.
# The RAW sites are logged by the default build since the #725 battle logs.
diag=()
if [[ ${FFT_DIAG:-0} == 1 ]]; then
    diag=(-DFFT_DIAG native/jni/dat_diag.c)
fi
if [[ ${FFT_RAW_BOUNDED:-0} == 1 ]]; then
    if [[ ${FFT_DIAG:-0} != 1 ]]; then
        echo 'FFT_RAW_BOUNDED=1 requires FFT_DIAG=1' >&2
        exit 1
    fi
    diag+=(-DFFT_RAW_BOUNDED)
fi
# FFT_DIAG_ALLOC=1 is a separate experiment (#570 item 3): calls the real
# _ZdlPv/_Znaj wrappers directly with edge-case inputs at JNI_OnLoad time.
if [[ ${FFT_DIAG_ALLOC:-0} == 1 ]]; then
    if [[ ${FFT_DIAG:-0} != 1 ]]; then
        echo 'FFT_DIAG_ALLOC=1 requires FFT_DIAG=1' >&2
        exit 1
    fi
    diag+=(-DFFT_DIAG_ALLOC native/jni/dat_diag_alloc.c)
fi
# FFT_DIAG_ICONDRAW=1 is a separate experiment (#882): logs the (x,y,id) seen
# at each call site of the low-level icon/sprite draw primitive.
if [[ ${FFT_DIAG_ICONDRAW:-0} == 1 ]]; then
    if [[ ${FFT_DIAG:-0} != 1 ]]; then
        echo 'FFT_DIAG_ICONDRAW=1 requires FFT_DIAG=1' >&2
        exit 1
    fi
    diag+=(-DFFT_DIAG_ICONDRAW native/jni/dat_diag_icondraw.c)
fi
# FFT_DIAG_FBOWRAP=1 is a separate experiment (#882): forces CLAMP_TO_EDGE on
# the FBO render-target texture's wrap mode, candidate fix for a GL_REPEAT
# wraparound read on that non-power-of-two texture. Needs -lGLESv2 (added
# unconditionally below; harmless when the flag is off).
if [[ ${FFT_DIAG_FBOWRAP:-0} == 1 ]]; then
    if [[ ${FFT_DIAG:-0} != 1 ]]; then
        echo 'FFT_DIAG_FBOWRAP=1 requires FFT_DIAG=1' >&2
        exit 1
    fi
    diag+=(-DFFT_DIAG_FBOWRAP native/jni/dat_diag_fbowrap.c)
fi
# FFT_DIAG_SQEXBANNER=1 is a separate experiment (#882): logs the (x,y,id)
# and icon-0x2a state at the SQEX Bridge banner's three draw calls.
if [[ ${FFT_DIAG_SQEXBANNER:-0} == 1 ]]; then
    if [[ ${FFT_DIAG:-0} != 1 ]]; then
        echo 'FFT_DIAG_SQEXBANNER=1 requires FFT_DIAG=1' >&2
        exit 1
    fi
    diag+=(-DFFT_DIAG_SQEXBANNER native/jni/dat_diag_sqexbanner.c)
fi
# FFT_DIAG_SETTINGSICON=1 is a separate experiment (#882): logs
# iOS_getV2Icon(0x2e) and SettingsBundle_IsLeftHand() at their call sites in
# Main_FrameMove -- the real gate for the settings/link touch hotspot.
if [[ ${FFT_DIAG_SETTINGSICON:-0} == 1 ]]; then
    if [[ ${FFT_DIAG:-0} != 1 ]]; then
        echo 'FFT_DIAG_SETTINGSICON=1 requires FFT_DIAG=1' >&2
        exit 1
    fi
    diag+=(-DFFT_DIAG_SETTINGSICON native/jni/dat_diag_settingsicon.c)
fi
# FFT_DIAG_CRECTRECT=1 is a separate experiment (#882): logs the pixel
# rect Main_Init assigns to CRECT region 0x29.
if [[ ${FFT_DIAG_CRECTRECT:-0} == 1 ]]; then
    if [[ ${FFT_DIAG:-0} != 1 ]]; then
        echo 'FFT_DIAG_CRECTRECT=1 requires FFT_DIAG=1' >&2
        exit 1
    fi
    diag+=(-DFFT_DIAG_CRECTRECT native/jni/dat_diag_crectrect.c)
fi
# FFT_DIAG_RETINA4INCH=1 is a separate experiment (#882): logs
# iOS_getV2Icon(0x21), CAPP_INFO::IsDeviceiPhoneRetina4inch() and
# iOS_getV2Icon(0x22) at their call sites in Main_FrameRender -- an inline
# sprite-draw block positioned at m_iScreenW-0x58, matching the fragment.
if [[ ${FFT_DIAG_RETINA4INCH:-0} == 1 ]]; then
    if [[ ${FFT_DIAG:-0} != 1 ]]; then
        echo 'FFT_DIAG_RETINA4INCH=1 requires FFT_DIAG=1' >&2
        exit 1
    fi
    diag+=(-DFFT_DIAG_RETINA4INCH native/jni/dat_diag_retina4inch.c)
fi
# FFT_DIAG_TGAICON=1 is a separate experiment (#882): logs geometry of
# active "iOSTgaIcon" promotional-icon slots in Main_FrameRender's 12-slot
# loop (a dynamically configured icon system, distinct from g2d.dat and
# from the settings/link CRECT button).
if [[ ${FFT_DIAG_TGAICON:-0} == 1 ]]; then
    if [[ ${FFT_DIAG:-0} != 1 ]]; then
        echo 'FFT_DIAG_TGAICON=1 requires FFT_DIAG=1' >&2
        exit 1
    fi
    diag+=(-DFFT_DIAG_TGAICON native/jni/dat_diag_tgaicon.c)
fi
# FFT_DIAG_TEXBIND=1 is a separate experiment (#882): logs each distinct GL
# texture id bound at CEGL2_IF::DrawPacket's glBindTexture call site while
# flushing queued 2D UI sprites, to catch a stale/misassigned texture
# handle directly rather than guessing which code path uses it.
if [[ ${FFT_DIAG_TEXBIND:-0} == 1 ]]; then
    if [[ ${FFT_DIAG:-0} != 1 ]]; then
        echo 'FFT_DIAG_TEXBIND=1 requires FFT_DIAG=1' >&2
        exit 1
    fi
    diag+=(-DFFT_DIAG_TEXBIND native/jni/dat_diag_texturebind.c)
fi
# FFT_DIAG_SETTINGSICON2=1 is a separate experiment (#882): logs the
# sprite-array slot index, resulting sprite pointer and x,y position at the
# single AddSprite call inside FUN_002d0b28, the function that actually
# draws CRECT 0x29/0x2a's icon -- looking for the slot ever colliding with
# whatever slot Logo_FrameRender last used for the splash logo.
if [[ ${FFT_DIAG_SETTINGSICON2:-0} == 1 ]]; then
    if [[ ${FFT_DIAG:-0} != 1 ]]; then
        echo 'FFT_DIAG_SETTINGSICON2=1 requires FFT_DIAG=1' >&2
        exit 1
    fi
    diag+=(-DFFT_DIAG_SETTINGSICON2 native/jni/dat_diag_settingsicon2.c)
fi
# #917: same PT-BR help blocks as the production build.
mkdir -p "$stage/help"
python3 -B translation/tools/build_help_blocks.py "$stage/help"
python3 -B translation/tools/build_system_messages.py "$stage/help"
python3 -B translation/tools/build_battle_lessons.py "$stage/help"
"$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/armv7a-linux-androideabi21-clang" \
  -std=gnu11 -marm -fPIC -shared -O2 -Wall -Wextra -Werror -I"$decoder" \
  "${diag[@]}" native/jni/{dat_android,dat_music,splice_runtime}.c "$decoder/decode_record.c" \
  -DFFT_HELP_PTBR native/jni/dat_{help,messages,lessons,places,banners}.c \
  -Inative/jni native/jni/places/{places_ptbr.c,places_sheet.S} "$stage"/help/{help_ptbr.S,messages_ptbr.c,lessons_ptbr.c} \
  -Lsrc/lib/armeabi -lgl2jni -lz -llog -ldl -lGLESv2 -Wl,--no-undefined,-soname,libfftdat.so \
  -o "$stage/src/lib/armeabi/libfftdat.so"
"$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/armv7a-linux-androideabi29-clang" -std=gnu11 -fPIC -shared -O2 -Wall -Werror native/jni/dat_loader.c -ldl -llog -Wl,--no-undefined,-soname,libfftloader.so -o "$stage/src/lib/armeabi/libfftloader.so"
lib="$stage/src/smali/com/square_enix/FFT_Android/GL2JNILib.smali"
sed -i '/const-string v0, "gl2jni"/i\    const-string v0, "fftloader"\n    invoke-static {v0}, Ljava/lang/System;->loadLibrary(Ljava/lang/String;)V\n    const-string v0, "fftdat"\n    invoke-static {v0}, Ljava/lang/System;->loadLibrary(Ljava/lang/String;)V\n' "$lib"
grep -q '"fftdat"' "$lib"
bash "$stage/scripts/build.sh"
sha256sum "$stage/build/FFT_Android_Mod-signed.apk"
