# T06 — chamadas originais até a fronteira da libc (#570)

O teste `test_t06_allocator_boundaries.py` verifica o SHA-256 do ELF
`bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`
e executa as fatias originais no Unicorn sem substituir os callees.
O ensaio usa registradores e pilha sintéticos. Os endereços Thumb da
tabela são PCs de instrução com o bit de estado separado.

| Entrada e condição | Caminho observado | Parada e estado |
|---|---|---|
| delete em 0x002c9114 com R0 nulo | BEQ para o POP em 0x002c911e | Retorno Thumb pelo endereço salvo, SP restaurado |
| delete com R0 não nulo | BL para 0x002ce07c, BX PC para A32, PLT em 0x000714dc | PC 0x000714e4, slot 0x00347d84 de free, LR 0x002c911f, SP inicial − 8 |
| new[] em 0x002c9a24 | BL para 0x002c99b4, BL para 0x002ce06c, BX PC para A32, PLT em 0x000714e8 | PC 0x000714f0, slot 0x00347d88 de malloc, LR 0x002c99cb, SP inicial − 16 |

São 17 cenários. Um cobre delete nulo. Dois ponteiros não nulos e seis
tamanhos de alocação (0, 1, 268, 2³¹−1, 2³¹ e 2³²−1) são testados com dois
estados iniciais de NZCV. O teste confere a sequência de PCs, ISA, flags,
R0–R11, SP, LR, acessos de memória e os 4 KiB de pilha. Na parada anterior
a LDR PC, o teste soma R12 ao deslocamento da instrução e compara o slot
com a relocação R_ARM_JUMP_SLOT em .rel.plt. R0 conserva o argumento.

A GOT não é mapeada. O teste não lê ponteiros resolvidos em runtime nem
executa a libc. O caso de tamanho zero chega à fronteira de malloc com
zero. Seguem em aberto os efeitos de heap, retornos, o caminho de falha,
o tratamento de exceções e a identificação de chamadores no jogo.
Nenhum certificado semântico decorre desse resultado.

Para reproduzir na raiz com as dependências de `.github/ci/requirements-arm-re.txt`,

```sh
python3 -m unittest discover -s FFT_Android_Mod/docs/re-tools -p test_t06_allocator_boundaries.py -v
```
