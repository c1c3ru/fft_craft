#!/usr/bin/env bash
# Host tests of the actual Java controller; optionally regenerate/check packaged Smali.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
pkg=com/square_enix/FFT_Android
source=android-src/$pkg/ObbMountController.java
smali=src/smali/$pkg/ObbMountController.smali

compile() {
    if [[ -n ${ECJ_JAR:-} ]]; then
        java -jar "$ECJ_JAR" -sourcepath "" -source 1.8 -target 1.8 -proc:none "$@"
    else
        javac --release 8 -proc:none "$@"
    fi
}

case ${1:---host} in
    --host)
        mapfile -d '' tests < <(find android-tests/obb-mount -type f -name '*.java' -print0 | sort -z)
        compile -d "$tmp/classes" "$source" "${tests[@]}"
        java -cp "$tmp/classes" com.square_enix.FFT_Android.ObbMountControllerTest
        ;;
    --check-smali|--write-smali)
        : "${ANDROID_JAR:?set ANDROID_JAR to an Android SDK API jar}"
        : "${R8_JAR:?set R8_JAR to the R8/D8 jar}"
        : "${APKTOOL_JAR:?set APKTOOL_JAR to a jar containing baksmali}"
        mkdir -p "$tmp"/{classes,dex,out}
        compile -classpath "$ANDROID_JAR" -d "$tmp/classes" "$source"
        java -cp "$R8_JAR" com.android.tools.r8.D8 --release --no-desugaring \
            --min-api 14 --lib "$ANDROID_JAR" --output "$tmp/dex" \
            "$tmp/classes/$pkg/ObbMountController.class"
        compile -classpath "$APKTOOL_JAR" -d "$tmp/tool" android-tests/obb-mount-tool/ObbSmaliTool.java
        java -cp "$tmp/tool:$APKTOOL_JAR" ObbSmaliTool disassemble "$tmp/dex/classes.dex" "$tmp/out"
        if [[ $1 == --write-smali ]]; then
            cp "$tmp/out/$pkg/ObbMountController.smali" "$smali"
        else
            cmp "$tmp/out/$pkg/ObbMountController.smali" "$smali"
        fi
        ;;
    --assemble)
        : "${APKTOOL_JAR:?set APKTOOL_JAR to Apktool 2.11.1}"
        compile -classpath "$APKTOOL_JAR" -d "$tmp/tool" android-tests/obb-mount-tool/ObbSmaliTool.java
        java -cp "$tmp/tool:$APKTOOL_JAR" ObbSmaliTool assemble src/smali "$tmp/classes.dex"
        test -s "$tmp/classes.dex"
        echo "OBB_MOUNT_DEX_ASSEMBLED=1"
        ;;
    *) echo "Usage: $0 [--host|--check-smali|--write-smali|--assemble]" >&2; exit 2 ;;
esac
