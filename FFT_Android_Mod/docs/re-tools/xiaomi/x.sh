#!/bin/bash
# uso: x.sh shot NOME | tap X Y (coords em imagem 540px) | logs N | wait S
ADB="/var/tmp/fft-emu/Sdk/platform-tools/adb -s AIBUR4JBNBLNQKKZ"
D=/var/tmp/fft-emu/artifacts/xiaomi/shots
case $1 in
shot) $ADB exec-out screencap -p | convert png:- -resize 540x -quality 70 $D/$2.jpg; echo "$2 $(date +%T)";;
tap) X=$(awk "BEGIN{print int($2*4.444)}"); Y=$(awk "BEGIN{print int($3*4.444)}"); $ADB shell input swipe $X $Y $X $Y 150; echo "tap $2 $3 $(date +%T)";;
logs) $ADB logcat -d | grep -E "FFT_DAT|FFT_DIAG|Fatal signal|FATAL EXCEPTION|am_proc_died" | tail -${2:-40};;
pid) $ADB shell pidof com.square_enix.android_googleplay.FFT_en2;;
esac
