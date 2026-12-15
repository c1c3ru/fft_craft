#!/system/bin/sh
# NO dispositivo (root, SELinux permissive): poll rapido via grep em /proc/*/cmdline; anexa bptrace assim que libgl2jni for mapeada
M="19db20c,19dd1a8,19dcca4,34615c"
while true; do
  F=$(grep -l "FFT_en[2]" /proc/[0-9]*/cmdline 2>/dev/null | head -1)
  if [ -n "$F" ]; then
    PID=${F#/proc/}; PID=${PID%/cmdline}
    L=$(grep libgl2jni /proc/$PID/maps 2>/dev/null | head -1)
    if [ -n "$L" ]; then
      BASE=$(echo $L | cut -d- -f1)
      echo "$PID $L" > /data/local/tmp/base.txt
      exec /data/local/tmp/bptrace $PID $BASE "*sw1824:2b1824,$M" "dflt182c:2b182c,$M" "*h3ret1868:2b1868,$M" "h3entry:2b5988,$M" "*h3res59d0:2b59d0,$M" "exitcall:2b19a0,$M" "fn2b2b7c:2b2b7c,$M" "blsite:2b2bac,$M" "afterbl:2b2bb0,$M" "chkSeDouble:2bf008,$M" > /data/local/tmp/bpt.log 2>&1
    fi
  fi
done
