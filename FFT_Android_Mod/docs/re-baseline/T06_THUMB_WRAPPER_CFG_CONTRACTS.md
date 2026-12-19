# T06 — Reconstrução de CFG e contratos de wrappers Thumb (parcial)

## Estado e proveniência

O alvo é o ELF ARM original `libgl2jni.so` com SHA-256 fixado
`bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`.
O histórico T06 de 31/10 apontou três aprovações estruturais antigas
com modo ARM incorreto. Os checkpoints atuais de `0x002c9115`,
`0x002c9a25` e `0x002ca125` **já estão em needs_review**; isto não
é uma descoberta nova e não se deve contabilizar como nova correção.

Em 04/11, `jtable.py` e `struct_pass.py` já são Thumb-aware, mas
`structural_v3.py` continuava A32-only. Esta mudança acrescenta
triagem por instruções variáveis de 2/4 bytes em Thumb no validador;
**não** muda automaticamente status para `auto_structural`.

## Limites dos wrappers verificados

| Entrada interworking | Corpo executado | Símbolo no inventário | Alvo de chamada |
|---|---:|---:|---|
| `0x002c9115` `operator delete(void*)` | 12 B | 12 B | `0x002ce07c` |
| `0x002c9a25` `operator new[](unsigned)` | 8 B | 20 B | `0x002c99b4` |

## Caminho excepcional de new[] (#570)

A entrada de `.ARM.exidx` cobre `[0x002c9a24, 0x002c9a38)` e aponta para
`.ARM.extab` em `0x002cfed8`, com personalidade `0x002c9b11`. A tabela de
exceções protege o BL em +2 por quatro bytes e indica um landing pad em +8.
Assim, `0x002c9a2c..0x002c9a37` é código de tratamento de exceção. O CFG
normal termina no POP anterior. O campo legado `unattributed_trailing_symbol_bytes`
conta os 12 bytes fora da fatia normal. `new_array_exception_region` registra
a classificação estática. O caminho excepcional foi identificado estaticamente. A entrada no landing pad
não foi observada em execução.

| Endereço | Bytes | Thumb |
|---|---|---|
| 0x002c9a2c | 01 31 | adds r1, #1 |
| 0x002c9a2e | 01 d0 | beq 0x002c9a34 |
| 0x002c9a30 | 00 f0 70 fb | bl 0x002ca114 |
| 0x002c9a34 | 00 f0 ee fb | bl 0x002ca214 |

## Modelo de CFG (escopo estrito)

Delete: `push {r3,lr}` → `cmp r0,#0` → `beq`
(R0 == 0 → `pop {r3,pc}`; caso contrário → `bl 0x002ce07c`
→ **assumir retorno do callee** → `pop {r3,pc}`).

New[]: `push {r3,lr}` → `bl 0x002c99b4`
→ **assumir retorno do callee** → `pop {r3,pc}`.

Os dois destinos externos são conferidos no código Thumb original
por Capstone e também pela instrumentação Unicorn (PC/LR/argumentos).
O teste isolado de wrappers substitui os dois callees por dois bytes
Thumb `BX LR` em uma memória de teste controlada, com R0 de retorno
controlado para o alocador. Assim, eventuais efeitos laterais
(heap, exceções, callbacks, libstdc++ e JNI) ficam fora desse teste.

## Contrato de estado observável

- O argumento R0 é encaminhado ao callee exatamente uma vez no caminho
  não nulo de delete, e em todos os cenários de new[].
- Delete com R0 = 0 não chama o callee e retorna diretamente.
- New[] encaminha para o chamador o R0 simulado da alocação.
- Ambos preservam R3 e restauram SP e PC ao fim do wrapper.
- `push {r3,lr}` grava dois words na pilha; nenhuma gravação é
  permitida fora da faixa de salvamento da pilha durante a emulação.
- O modelo C++ host (`t06_thumb_wrapper_model.cpp`) faz apenas a
  mesma seleção de chamada e passagem/retorno de R0 via callbacks.
- Não há declaração de equivalência completa do código do alocador.

## Execução

CI: `.github/workflows/re-t06-thumb-cfg.yml`
(PR, push relevante à main ou dispatch manual), sem downloads externos
e sem necessidade de executar Android/OBB. Compila o C++ com
`-std=c++17 -O2 -Wall -Wextra -Werror -pedantic`, testa o parser
Thumb e executa sete cenários diferenciais ELF original × C++.

O relatório JSON contém CFG delimitado, estado de registradores,
quantidade de chamadas e classe de efeito; **não** contém o binário.

## Chamadores e execução Android da #570

Os relatórios em `docs/re-results/T06_570_CALLERS.json` e
`B01_THUMB_ALLOCATOR_CALLERS_570.json` confirmam pelo CFG um único BL
entre 16 candidatos. Em `_ZdaPv`, o endereço 0x002c9122 chama 0x002c9114.
Nenhuma relocação aponta para os wrappers. Para `_Znaj` não há chamador
direto comprovado no ELF. O teste entra por dlsym e não demonstra uso pelo jogo.

O relatório `T06_570_CALLEE_MICROEXEC.json` limita-se ao Unicorn.
Separadamente, `T06_570_ANDROID.json` registra o ELF carregado por dlopen
no Android 13 (API 33, ARM32). O programa C++ confere os endereços dos
quatro símbolos, sem substituir callees, GOT ou libc. Compara as mesmas
pós-condições com malloc/free em um processo de teste, fora do app.

- Modos normais 0, 1 e 2 usam respectivamente a referência C++, new[] com
  delete e new[] com delete[]. Ponteiro nulo retorna sem variação de heap.
  A ausência de chamada a free nesse caso é verificada no teste de CFG.
  Para 0, 1, 64, 65536 e 1048576 bytes o retorno foi não nulo, com capacidade
  suficiente. Houve escrita e leitura nas extremidades dos blocos não vazios.
  Para 1 MiB, mallinfo().uordblks passou de 530856 para 1579432 e voltou a
  530856 nos três modos. Isso mede contabilidade do alocador, sem inferir RSS.
- Filhos isolados recebem RLIMIT_AS igual ao espaço virtual atual mais 16 MiB.
  Nos modos de falha 0 e 1, o pedido de 64 MiB falhou, o callback restaurou
  o limite uma vez e a nova tentativa funcionou. O heap passou de 530856 para
  67639720 e voltou a 530856. No modo 1, o getter original confirmou o
  handler de teste instalado na .bss privada. O ADD Thumb em 0x2c99a6 soma
  0x2c99aa e 0x01714b1e, obtendo 0x019de4c8.
- Com 0x7fffffff, 0x80000000 e 0xffffffff o handler encerrou o filho
  na primeira falha (saída 76, waitpid 19456). Não houve tentativa de
  preencher esses blocos. O sucesso nesses tamanhos fica fora do escopo.
- Sem handler (modo 2), o processo de teste sem libc++ não retornou do
  pedido de 64 MiB. O observador de SIGSEGV aceita apenas PC relativo
  0x002c9d76 e endereço 0xdeadcab1 (saída 77, waitpid 19712). Uma execução
  exploratória sem observador registrou 0x2c9a27, 0x2c99e7 e 0x2c8f77
  na pilha. A tentativa separada com catch da libc++ do NDK falhou no
  unwinder. Nenhum desses resultados comprova captura de std::bad_alloc,
  passagem pelo landing pad ou compatibilidade entre runtimes.

### Reprodução a partir de FFT_Android_Mod

Com um único alvo ADB ARM32 e NDK Linux, execute

```sh
python3 -B docs/re-tools/t06_android_allocator.py --ndk "$HOME/Android/Sdk/ndk/27.1.12297006" --output /tmp/t06-android.json
.venv-re-tools/bin/python -B -m unittest discover -s docs/re-tools -p 'test_t06_android_allocator.py'
```

A primeira linha executa o teste no aparelho. A segunda verifica o registro
versionado, incluindo casos negativos, sem usar ADB.

### Revisão e contagem

As duas entradas do snapshot T05 ainda dizem auto_structural. Os checkpoints
atuais são needs_review. A revisão deve reconciliar 002c9115 (83,33%) e
002c9a25 (30%) sem criar entradas duplicadas. Não promover até haver revisão
humana do diferencial e validador aplicável segundo
`docs/re-results/SEMANTIC_CERTIFICATION_POLICY.md`. A classe de cópia
leaf e a classe BX LR não cobrem estes wrappers. Zero certificados e zero
aprovações novas. T05, T06 e T12 permanecem abertos.
