#!/bin/bash
# fluxo sem toques na cinematica; uso: flow2.sh PREFIXO
X=/var/tmp/fft-emu/artifacts/xiaomi/x.sh
ADB="/var/tmp/fft-emu/Sdk/platform-tools/adb -s AIBUR4JBNBLNQKKZ"
O=/var/tmp/fft-emu/artifacts/xiaomi
P=$1
$ADB shell am force-stop com.square_enix.android_googleplay.FFT_en2
$ADB logcat -G 16M
$ADB logcat -c
$ADB logcat -v threadtime > $O/logcat_$P.txt &
LP=$!
$ADB shell monkey -p com.square_enix.android_googleplay.FFT_en2 -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1
echo "launch $(date +%T)"
sleep 90
$X shot ${P}_title
$X tap 270 120; sleep 4; $X tap 265 152; sleep 5; $X shot ${P}_tut; $X tap 227 155; sleep 8
$X shot ${P}_abertura
$X tap 42 231; sleep 4; $X tap 303 147; sleep 6
$X shot ${P}_form
$X tap 482 228; sleep 4; $X shot ${P}_conf; $X tap 303 192; sleep 8
echo "yes $(date +%T)"; $X shot ${P}_scene
for i in $(seq 1 14); do sleep 15; done
$X shot ${P}_end
$X pid
kill $LP
echo done
