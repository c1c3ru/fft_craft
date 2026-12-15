#!/bin/bash
# uso: run_dbg5.sh <tag> ; attach rapido via att3.sh ; sem wrap
TAG=$1; OUT=/var/tmp/fft-emu/artifacts/r01b/$TAG; mkdir -p $OUT
A="/var/tmp/fft-emu/Sdk/platform-tools/adb -s emulator-5554"
P=com.square_enix.android_googleplay.FFT_en2
S=/var/tmp/fft-emu/artifacts/r01b/scripts
$A shell "setenforce 0; setprop wrap.com.square_enix.android_go ''"
for f in bptrace att3.sh; do $A push $S/$f /data/local/tmp/$f >/dev/null; done
$A shell "chmod 755 /data/local/tmp/bptrace"
$A shell am force-stop $P; sleep 2
$A shell "rm -f /data/local/tmp/base.txt /data/local/tmp/bpt.log"
$A logcat -c
$A shell "sh /data/local/tmp/att3.sh" > $OUT/att.out 2>&1 &
sleep 2
$A shell monkey -p $P -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1
for i in $(seq 1 300); do
  sleep 3
  $A shell "cat /data/local/tmp/bpt.log" 2>/dev/null | tr -d '\r' > $OUT/bpt.log
  if grep -qE "total hits chkSeDouble|MORTO|waitpid fim" $OUT/bpt.log; then break; fi
done
$A shell cat /data/local/tmp/base.txt > $OUT/base.txt 2>&1
$A logcat -d > $OUT/logcat.txt 2>&1
echo finished
