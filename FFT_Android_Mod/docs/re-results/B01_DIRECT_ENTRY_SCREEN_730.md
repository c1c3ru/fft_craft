# #730 — Checagem de entradas diretas para o caso residual B01

## O que mudou

A triagem por instrução imediata tratava o PC de Thumb `BLX` como o de
`BL`. Para `BLX`, a base é `(site + 4) & ~3`; o bit baixo do segundo
halfword também precisa ser zero. O erro deslocava o alvo em dois bytes nos
sites que começam dois bytes depois de uma fronteira de palavra. O novo
teste verifica essa diferença, inclusive com deslocamento negativo, com
Capstone como decodificador independente.

A triagem anterior cobria chamadas diretas na seção `.text`. Este relatório
acrescenta o desvio A32 `B` (incluindo o condicional) e a seção executável
`.plt`. Foram verificadas as seções ELF simultaneamente alocadas e
executáveis, para A32 `B/BL/BLX` e Thumb `BL/BLX` imediatos:

| Seção | Bytes | Inícios A32 | Pares de halfwords Thumb |
|---|---:|---:|---:|
| `.text` | 2.475.500 | 618.875 | 1.237.749 |
| `.plt` | 2.024 | 506 | 1.011 |
| Total | 2.477.524 | 619.381 | 1.238.760 |

São posições examinadas, **não** instruções alcançáveis. Cada candidato
reportado é confirmado por ID e destino no Capstone, não automaticamente
aceito como aresta de CFG. O ELF original é fixado por SHA-256. Nenhum
APK, OBB ou binário foi alterado ou incluído.

## Resultado

- Nenhuma codificação direta das classes examinadas entra em
  `0x2ca898` (`__aeabi_drsub`) ou `0x2ca89c`. Isso inclui posições
  fora das funções Thumb exportadas.
- Não apareceu Thumb `BL/BLX` imediato para os três helpers de ponto
  flutuante monitorados. O [relatório anterior](B01_THUMB_ORIGIN_730.json)
  já confirma chamadores A32 para esses helpers; o novo inventário só
  indica candidatos de codificação, não aumenta a contagem de chamadores.
- A instrução anterior ao bloco é o retorno A32 `BX LR` em `0x2ca894`;
  não há queda sequencial desse retorno. Uma vez no bloco, o `B` local
  em `0x2ca89c` vai a `0x2ca8a4`, como já observado no ensaio isolado.
  Essa é uma **saída** conhecida, não um chamador.
- Próxima prova necessária: resolver um alvo carregado em registrador
  ou demonstrar que a entrada não é usada. A ausência de chamadas diretas
  não é prova de código morto. A #730 segue aberta, sem mudança em
  `B01_done`, `thumb_edges_modeled` ou certificados.

## Reprodução

A partir de `FFT_Android_Mod`, com dependências ARM de CI instaladas:

```sh
python3 docs/re-tools/b01_direct_entry_screen_730.py src/lib/armeabi/libgl2jni.so \
  --out /tmp/b01-direct-entry-730.json
cmp /tmp/b01-direct-entry-730.json docs/re-results/B01_DIRECT_ENTRY_SCREEN_730.json
python3 -m unittest discover -s docs/re-tools -p 'test_b01_*730.py'
```
