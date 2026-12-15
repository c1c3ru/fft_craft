#!/bin/bash
# uso: run_dbg7.sh <tag>  -- att5.sh (freeze em inf_err), coleta /proc do processo congelado, libera
TAG=$1; OUT=/var/tmp/fft-emu/artifacts/r01c/$TAG; mkdir -p $OUT
A="/var/tmp/fft-emu/Sdk/platform-tools/adb -s emulator-5554"
P=com.square_enix.android_googleplay.FFT_en2
S=/var/tmp/fft-emu/artifacts/r01c/scripts
$A shell "setenforce 0"
for f in bptrace2 att5.sh; do $A push $S/$f /data/local/tmp/$f >/dev/null; done
$A shell "chmod 755 /data/local/tmp/bptrace2"
$A shell am force-stop $P; sleep 3
$A shell "rm -f /data/local/tmp/base.txt /data/local/tmp/bpt.log /data/local/tmp/go /data/local/tmp/dmp_*"
$A logcat -c
$A shell "sh /data/local/tmp/att5.sh" > $OUT/att.out 2>&1 &
ATTPID=$!
sleep 3
$A shell monkey -p $P -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1
for i in $(seq 1 200); do
  sleep 2
  $A shell "cat /data/local/tmp/bpt.log" 2>/dev/null | tr -d '\r' > $OUT/bpt.log
  if grep -q "FREEZE" $OUT/bpt.log; then
    PID=$(cut -d' ' -f1 <($A shell cat /data/local/tmp/base.txt | tr -d '\r'))
    $A shell "ls -l /proc/$PID/fd; echo ---; cat /proc/$PID/maps; echo ---; for t in /proc/$PID/task/*; do echo \$t \$(cat \$t/comm); done" > $OUT/proc_freeze.txt 2>&1
    $A shell "cd /data/local/tmp; ls dmp_*" | tr -d '\r' > $OUT/dmp_list.txt
    for f in $(cat $OUT/dmp_list.txt); do $A pull /data/local/tmp/$f $OUT/$f >/dev/null 2>&1; done
    $A shell "touch /data/local/tmp/go"
    sleep 5
    break
  fi
  if grep -qE "waitpid fim|MORTO" $OUT/bpt.log; then break; fi
done
sleep 5
$A shell "cat /data/local/tmp/bpt.log" 2>/dev/null | tr -d '\r' > $OUT/bpt.log
$A shell cat /data/local/tmp/base.txt > $OUT/base.txt 2>&1
$A logcat -d > $OUT/logcat.txt 2>&1
kill $ATTPID 2>/dev/null
echo finished
