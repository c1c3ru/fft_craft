#!/system/bin/sh
# diagnostico: dump de contexto + FREEZE na falha de inflate (0xb62fc); aguarda /data/local/tmp/go
rm -f /data/local/tmp/go /data/local/tmp/dmp_*
while true; do
  F=$(grep -l "FFT_en[2]" /proc/[0-9]*/cmdline 2>/dev/null | head -1)
  if [ -n "$F" ]; then
    PID=${F#/proc/}; PID=${PID%/cmdline}
    L=$(grep libgl2jni /proc/$PID/maps 2>/dev/null | head -1)
    NT=$(grep -l GLThread /proc/$PID/task/*/comm 2>/dev/null | wc -l)
    if [ -n "$L" ] && [ "$NT" -ge 0 ]; then
      BASE=$(echo $L | cut -d- -f1)
      echo "$PID $L" > /data/local/tmp/base.txt
      exec /data/local/tmp/bptrace2 $PID $BASE "thr_entry:2b5598" "img_b6e70:b6e70,#0.180,p0.8.100" "inf_init:b624c,#8.206" "inf_err:b62fc,!,#4.40" "thr_fail:2b5668" > /data/local/tmp/bpt.log 2>&1
    fi
  fi
done
