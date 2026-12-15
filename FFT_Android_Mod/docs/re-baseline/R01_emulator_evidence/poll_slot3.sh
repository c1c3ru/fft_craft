# AVD (root). 1) acha imagem libgl2jni (mapeamento >=0x340000, offset 0); 2) espera o slot 0x34615c deixar de ser o valor
# pre-relocacao 0x019dd0d0; 3) SIGSTOP e snapshot; 4) SIGCONT e linha do tempo das mudancas ate o processo morrer.
P=com.square_enix.android_googleplay.FFT_en2
OUT=/data/local/tmp/r01
rd() { pg=$(( 0x$2 + (0x$3 >> 12) )); o=$(( 0x$3 & 0xfff )); dd if=/proc/$1/mem bs=4096 count=1 skip=$pg 2>/dev/null | od -An -tx4 -j $o -N 4 | tr -d ' '; }
snap() { echo "slot=$(rd $1 $2 34615c) gfs_d8=$(rd $1 $2 19dd1a8) v2icon200=$(rd $1 $2 19dcca4) mimode=$(rd $1 $2 19db20c)"; }
i=0; bp=""
while [ $i -lt 40000 ]; do
  p=$(pidof $P)
  if [ -n "$p" ]; then
    grep libgl2jni /proc/$p/maps 2>/dev/null > $OUT.cur
    while read rng perm off rest; do
      s=$((0x${rng%%-*})); e=$((0x${rng##*-}))
      if [ $(( (e>>12) - (s>>12) )) -ge 832 ] && [ "$off" = 00000000 ]; then bp=${rng%%-*}; bp=${bp%???}; fi
    done < $OUT.cur
    if [ -n "$bp" ]; then
      s=$(rd $p $bp 34615c)
      if [ -n "$s" ] && [ "$s" != "019dd0d0" ]; then
        kill -STOP $p
        echo "STOP pid=$p iter=$i $(date +%T.%N) basepage=$bp" > $OUT.log
        cat /proc/$p/maps > $OUT.maps
        echo "snapshot: $(snap $p $bp)" >> $OUT.log
        kill -CONT $p
        last=""
        while [ -e /proc/$p ]; do
          c=$(snap $p $bp)
          if [ "$c" != "$last" ]; then echo "$(date +%T.%N) $c" >> $OUT.log; last=$c; fi
        done
        echo "$(date +%T.%N) processo encerrado" >> $OUT.log
        exit 0
      fi
    fi
  fi
  i=$((i+1))
done
echo timeout > $OUT.log
