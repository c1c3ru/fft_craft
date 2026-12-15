#!/bin/bash
# uso: run_dbg6.sh <tag> [att-script]; attach rapido via att script (default att6.sh); OBB ja montado ou nao conforme estado do guest
TAG=$1; ATT=${2:-att6.sh}; OUT=/var/tmp/fft-emu/artifacts/r01c/$TAG; mkdir -p $OUT
A="/var/tmp/fft-emu/Sdk/platform-tools/adb -s emulator-5554"
P=com.square_enix.android_googleplay.FFT_en2
S=/var/tmp/fft-emu/artifacts/r01c/scripts
$A shell "setenforce 0"
for f in bptrace2 $ATT; do $A push $S/$f /data/local/tmp/$f >/dev/null; done
$A shell "chmod 755 /data/local/tmp/bptrace2"
$A shell am force-stop $P; sleep 2
$A shell "rm -f /data/local/tmp/base.txt /data/local/tmp/bpt.log"
$A logcat -c
$A shell "sh /data/local/tmp/$ATT" > $OUT/att.out 2>&1 &
ATTPID=$!
sleep 2
$A shell monkey -p $P -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1
for i in $(seq 1 200); do
  sleep 3
  $A shell "cat /data/local/tmp/bpt.log" 2>/dev/null | tr -d '\r' > $OUT/bpt.log
  if grep -qE "waitpid fim|total hits" $OUT/bpt.log; then break; fi
done
$A shell cat /data/local/tmp/base.txt > $OUT/base.txt 2>&1
$A logcat -d > $OUT/logcat.txt 2>&1
kill $ATTPID 2>/dev/null
echo finished
