#!/bin/bash
# uso: run_obs.sh <tag> [duracao_s] ; observacao SEM tracer: logcat, m_iMode (leitura leve), screencap, sobrevivencia
TAG=$1; DUR=${2:-300}
OUT=/var/tmp/fft-emu/artifacts/r01e/$TAG; mkdir -p $OUT
A="/var/tmp/fft-emu/Sdk/platform-tools/adb -s emulator-5554"
P=com.square_enix.android_googleplay.FFT_en2
$A shell setenforce 0
$A shell am force-stop $P; sleep 3
$A logcat -c
T0=$(date +%s.%N)
$A shell monkey -p $P -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1
echo "t0=$T0" > $OUT/timeline.txt
PID=""; LAST=0; SHOT=0
while :; do
  NOW=$(date +%s.%N); EL=$(echo "$NOW - $T0" | bc)
  if (( $(echo "$EL > $DUR" | bc) )); then echo "fim_por_duracao el=$EL" >> $OUT/timeline.txt; break; fi
  CUR=$($A shell "ps" 2>/dev/null | tr -d "\r" | awk -v p="$P" "\$NF==p{print \$2; exit}")
  if [ -n "$CUR" ] && [ -z "$PID" ]; then PID=$CUR; echo "pid=$PID visto_em=$EL" >> $OUT/timeline.txt; fi
  if [ -n "$PID" ] && [ "$CUR" != "$PID" ]; then echo "processo_morreu pid=$PID atual='$CUR' detectado_em=$EL" >> $OUT/timeline.txt; break; fi
  if [ -n "$PID" ] && [ "${MODE_EVERY:-30}" != 0 ] && (( $(echo "$EL - $LAST > ${MODE_EVERY:-30}" | bc) )); then
    LAST=$EL
    B=$($A shell "su 0 cat /proc/$PID/maps" 2>/dev/null | tr -d '\r' | grep -m1 libgl2jni.so | cut -d- -f1)
    if [ -n "$B" ]; then SK=$(( (0x$B + 0x19db20c) / 4 )); MODE=$($A shell "su 0 dd if=/proc/$PID/mem bs=4 skip=$SK count=1 2>/dev/null | od -An -tu4" 2>&1 | tr -d '\r' | head -1); else MODE=nobase; fi
    FAT=$($A logcat -d 2>/dev/null | grep -c -E "FATAL EXCEPTION|Fatal signal|System.exit")
    echo "el=$EL m_iMode_u32=$MODE base=$B fatal_lines=$FAT" >> $OUT/timeline.txt
  fi
  if [ "${SHOTS:-1}" = 1 ] && [ $SHOT = 0 ] && (( $(echo "$EL > 120" | bc) )); then SHOT=1; $A exec-out screencap -p > $OUT/t120.png 2>/dev/null; echo "screencap_t120 el=$EL" >> $OUT/timeline.txt; fi
  sleep ${SLEEP:-5}
done
$A logcat -d -v threadtime > $OUT/logcat.txt 2>&1
$A exec-out screencap -p > $OUT/final.png 2>/dev/null
$A logcat -d -b events 2>/dev/null | grep -i -E "anr|am_crash|am_proc_died|am_kill" > $OUT/events_anr.txt; $A logcat -d 2>/dev/null | grep -i -E "ANR in|not responding|WATCHDOG" > $OUT/anr_lines.txt
echo done $TAG
