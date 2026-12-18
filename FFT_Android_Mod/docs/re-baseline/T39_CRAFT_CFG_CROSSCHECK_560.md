# #560 — Relatório cruzado de CFG do piloto Craft Anything × Capstone/Unicorn

Este relatório conclui **o piloto comparativo**: estabelece quais resultados do
Craft Anything são aproveitáveis, quais arestas divergem e o que segue em aberto.
Não certifica as funções nem fecha T04, T05, T06, T12 ou T39.

## Proveniência e custo

- ELF ARM original: `libgl2jni.so`, SHA-256
  `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`.
- Craft Anything: binário Linux x86_64 v0.3.0 com checksum
  `674ec59ffbdaefbd577917e07c9d464562043b275a3889ba4f60239a12f03d53`.
  [PR #567](https://github.com/c1c3ru/fft_craft/pull/567) e
  [run 41827882872](https://github.com/c1c3ru/fft_craft/actions/runs/41827882872)
  registram a execução real e o gate no ELF original. Os números do upstream
  foram preservados em [T39_CRAFT_ACTUAL_CROSSCHECK.md](T39_CRAFT_ACTUAL_CROSSCHECK.md);
  o artefato histórico não está mais listado no run. A CLI não foi reexecutada nesta revisão.
- A [tag v0.3.0](https://github.com/storytold/craft-anything/tree/e6280b5dc518b9f3266c82d794a4e2f0367d9a53)
  aponta para `e6280b5dc518b9f3266c82d794a4e2f0367d9a53`. O commit
  `b9ca099903aeef5d4b33a7e83e8e7062ab94c65a` citado em
  [T39_CRAFT_PILOT.md](T39_CRAFT_PILOT.md) é uma **referência de fonte distinta**;
  não é o identificador da tag nem a identidade do binário executado.
  O projeto upstream declara licença dupla MIT ou Apache-2.0 e status *early alpha*.
- Só endereços, mnemônicos, hashes e resultados de testes são publicados.
  Nenhum APK, OBB, ELF, bundle de evidências ou pseudocódigo foi adicionado.

## Resultado por alvo

| Alvo | Craft Anything v0.3.0 no ELF original | Referência e decisão |
|---|---|---|
| T04, janela em `0x00071c50` | 6/6 instruções A32 coincidem com Capstone | Concordância local. Não identifica proprietário, chamadores nem prova o caminho de inicialização via `.init_array/.fini_array`. |
| B01, controle em `0x000b9f7c` | 3/3 instruções A32 coincidem com Capstone | Controle positivo de 12 bytes; o padrão MOV/STR/BX LR é consistente com o retorno indireto local. Nenhuma prova nova de chamadores ou de semântica integral. |
| T06, `delete` (`0x002c9115`) | Sem lista Thumb equivalente; retornou uma instrução A32 em `0x002c9114` | CFG externo não aceito. Capstone lê instruções Thumb no endereço par; Unicorn valida as arestas abaixo. |
| T06, `new[]` (`0x002c9a25`) | Sem lista Thumb equivalente | CFG externo não aceito. O caminho normal e a região excepcional são separados na referência T06. |

## Arestas Thumb comparadas

O modo global Thumb foi forçado **somente em cópias diagnósticas** por meio
do campo `e_entry`, com hash distinto e sem alterar os bytes executáveis.
O experimento histórico encontrou oito correspondências locais nesses
prefixos, mas exibiu três destinos divergentes. Não se trata de um CFG
produzido no ELF original: a coluna Craft registra os destinos individuais
informados pelo upstream e a última coluna explicita seu efeito se usados
como arestas.

| Instrução/cenário | Capstone + Unicorn no ELF original | Craft na cópia Thumb | Impacto no grafo |
|---|---|---|---|
| `delete`, BEQ em `0x002c9118`, tomado | `0x002c911e` | `0x002c911c` (−2) | O caminho nulo vai ao POP; o alvo externo cairia no segundo halfword do BL, não num início de instrução desse CFG. |
| Mesmo BEQ, não tomado | Segue para a próxima instrução em `0x002c911a` | Não comparado como execução | O caminho não nulo chega ao BL, não ao POP direto. |
| `delete`, BL em `0x002c911a` | `0x002ce07c`, LR `0x002c911f` | `0x002ce078` (−4) | Alvo externo diferente da entrada demonstrada; a continuação normal é `0x002c911e`, se o callee retornar. |
| `new[]`, BL em `0x002c9a26` | `0x002c99b4`, LR `0x002c9a2b` | `0x002c99b0` (−4) | Alvo externo diferente da entrada demonstrada; a continuação normal é o POP em `0x002c9a2a`, se o callee retornar. |

A referência de fluxo dos wrappers está em
[T06_THUMB_WRAPPER_CFG_CONTRACTS.md](T06_THUMB_WRAPPER_CFG_CONTRACTS.md):
sete cenários Unicorn × C++ no [PR #569](https://github.com/c1c3ru/fft_craft/pull/569),
com retorno de callees controlado. O [PR #696](https://github.com/c1c3ru/fft_craft/pull/696)
estendeu os ensaios até a fronteira de `malloc/free`, não até os efeitos
da libc. Para `new[]`, EHABI classifica `0x002c9a2c..0x002c9a37` como região
excepcional; não é uma continuação do POP, nem foi executada por este gate.
Alcance por chamadores reais, heap e exceções em runtime seguem na #570.

## Diagnóstico e decisão

1. **Seleção da ISA, confirmada na fonte.**
   [`image.rs` na tag v0.3.0](https://github.com/storytold/craft-anything/blob/e6280b5dc518b9f3266c82d794a4e2f0367d9a53/crates/disasm/src/image.rs)
   escolhe um modo para toda a imagem ARM a partir do bit 0 de `bin.entry`.
   Isso explica por que o upstream não alterna para Thumb nas duas entradas
   do ELF misto; forçar Thumb numa cópia apenas isola essa limitação.
2. **Cálculo de destino, problema separado.**
   [`decode.rs` na mesma tag](https://github.com/storytold/craft-anything/blob/e6280b5dc518b9f3266c82d794a4e2f0367d9a53/crates/disasm/src/decode.rs)
   usa `addr + pc_bias - 4 + 2*off` no tratamento de `BranchThumbOffset`.
   A diferença de −2 para o BEQ curto e de −4 para ambos os BL é consistente
   com essa base e com o tratamento distinto dos offsets curtos no
   [commit de referência](https://github.com/storytold/craft-anything/blob/b9ca099903aeef5d4b33a7e83e8e7062ab94c65a/crates/disasm/src/decode.rs).
   A revisão não valida uma versão corrigida do executável nem generaliza
   o ajuste a todo desvio Thumb.
3. **Decisão:** aproveitar a coincidência de instruções A32 nos dois controles.
   Não promover os CFGs Thumb externos nem preencher arestas ausentes
   com heurísticas. Aceitar apenas os três destinos locais comprovados
   e o caminho não tomado, sem extrapolar para fluxo em jogo.

## Reprodução leve da referência

Em um checkout autorizado que contenha o ELF original e com os requisitos
de `.github/ci/requirements-arm-re.txt` instalados:

```sh
python3 -m unittest discover -s FFT_Android_Mod/docs/re-tools -p 'test_t39*.py'
python3 FFT_Android_Mod/docs/re-tools/t39_thumb_branch_gate.py
```

Nesta revisão, 43 testes focados passaram (Capstone 5.0.9, Unicorn 2.1.4,
pyelftools 0.33). O gate verifica o SHA, executa uma instrução por cenário e compara PC/LR
e o estado Thumb. Esperado: quatro cenários, zero certificados. Isso
não executa o jogo, não compila APK e não usa o OBB.
