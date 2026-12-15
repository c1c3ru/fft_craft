# uso: rd.sh pid base_page_hex(ex e8b88) off_hex ; imprime palavra LE de 32 bits em base+off
p=$1; bp=$((0x$2)); off=$((0x$3))
pg=$(( bp + (off >> 12) )); o=$(( off & 0xfff ))
dd if=/proc/$p/mem bs=4096 count=1 skip=$pg 2>/dev/null | od -An -tx4 -j $o -N 4 | tr -d ' '
