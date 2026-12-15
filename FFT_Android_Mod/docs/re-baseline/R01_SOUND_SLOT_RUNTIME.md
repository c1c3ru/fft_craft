# R01 (#702) — slot de som `0x34615c` e `BL 0x2bf008` em execução

Dependência declarada na issue: **#489 (B01)** (bloqueio registrado; não reavaliado aqui).
ELF: `libgl2jni.so` armeabi, SHA-256 `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`
(idêntico em `src/lib/armeabi/` e em `build/FFT_Android_Mod-signed.apk`).
Ferramenta: `docs/re-tools/r01_sound_slot_runtime.py`; testes: `test_r01_sound_slot_runtime.py` (6 testes).
Ambiente: Unicorn 2.1.4 / Capstone 5.0.7 / pyelftools 0.33 em venv; **nenhum emulador Android/adb/dispositivo usado**.

Classes de evidência (não misturar): **LOADER-REAL** (relocações do ELF aplicadas pela ferramenta), **CÓDIGO-REAL** (bytes ARM originais executados no Unicorn), **SINTÉTICO** (estado de jogo injetado), **ESTÁTICO** (xrefs por literal pool).

## 1. Valor do ponteiro `0x34615c` — CONFIRMADO (como função da base de carga)

- `0x34615c` está em `.got`, dentro de `PT_GNU_RELRO` (0x3430a8..0x348000): somente leitura depois da relocação; nenhum código (incl. `.init_array`) altera o slot depois do linker.
- `.rel.dyn` tem exatamente uma entrada no slot: `R_ARM_RELATIVE` (tipo 23, sem símbolo). Palavra in-place no arquivo: `0x019dd0d0`.
- `0x019dd0d0` = símbolo dinâmico `g_FFTState` (OBJECT, 1660 B, `.bss`).
- LOADER-REAL (2 bases: `0x40000000`, `0x5a3c4000`, 6653 RELATIVE aplicadas): `*(base+0x34615c) = base + 0x19dd0d0` em ambas.
- **Conclusão:** em runtime `*(0x34615c) = load_base + 0x19dd0d0 = &g_FFTState`. O valor absoluto depende da base escolhida pelo linker do processo (ASLR) — não medido; o deslocamento é determinístico. Isto corrige/precisa a nota anterior (T22 test comenta "endereço da variável CFFT_STATE*"): para `0x2b2b7c` o slot é usado como **o próprio objeto** `g_FFTState` (R0 de `0x28c320`), não como ponteiro para ponteiro — hipótese de nomenclatura a revisar, não alterada aqui.
- Relocações não aplicadas (imports/sem libc carregada): 3× ABS32, 9× GLOB_DAT, 167× JUMP_SLOT para símbolos não definidos.

## 2. Cadeia e efeitos de `0x2b2b7c` -> `0x2bf008`

CÓDIGO-REAL (original ARM executado sobre a imagem relocada; 0 escritas de dados em todos os cenários):

1. `0x2b2b90: ldr r0,[pc,r3]` lê `0x34615c` (R0 = `&g_FFTState`); `r1=0x28`; `bl 0x28c320` (folha: `r0[(r1+0xe)]`) lê `g_FFTState+0xd8` (`base+0x19dd1a8`).
2. Se essa palavra = 0 -> retorno em `0x2b2bc4`. Se != 0 e `r5>=1` -> `bl 0x2bf008` (`chkSeDouble`) -> `iOS_getV2Icon(0xc8)` (`0x2b7ccc`): lê `base+0x19dcca4` (= `0x19dbc80 + 0xd04 + 4*0xc8`, sem símbolo, `.bss`); retorna `v!=0`.
3. `chkSeDouble != 0` -> retorna; senão, se `r5-1 < 0x29c`, segue até `bl 0xb6cd8` (execução parada antes dele — fora do escopo).

Resultados:
| Cenário | Classe | Resultado |
|---|---|---|
| `.bss` pós-relocação (zero), `r1=0` e `1` | CÓDIGO-REAL, estado de loader | `g_FFTState+0xd8=0` -> retorno antecipado; **`0x2bf008` NÃO executado**; 15 instruções |
| `g_FFTState+0xd8=1`, V2Icon[200]=1 | SINTÉTICO | `0x2bf008` executado, retorna 1, saída em `0x2b2bc4` |
| idem, V2Icon[200]=0, `r1=1` | SINTÉTICO | `0x2bf008` retorna 0; cai em `0x2b2bd8` e para em `0xb6cd8` (BL não executado) |
| idem, V2Icon[200]=0, `r1=0x2a0` | SINTÉTICO | `0x2bf008` retorna 0; `r4>=0x29c` -> retorno |

Os cenários SINTÉTICOS validam a estrutura de ramos e o contrato do harness; **não** provam valores de runtime.

## 3. XREFs ESTÁTICOS (literal pool, varredura linear A32, dono = último início EXIDX anterior — impreciso para folhas sem EXIDX)

- 63 funções acessam o slot `0x34615c` (inclui `0x2b2b7c`); 17 funções referenciam a base V2Icon `0x19dbc80`.
- 0 funções de `.init_array` (13 entradas) referenciam diretamente slot, `g_FFTState` ou a base V2Icon. Isso **não** cobre escritas indiretas via callees.

## 4. LIMITAÇÃO explícita (pendente)

- Os valores de `g_FFTState+0xd8` e de `V2Icon[200]` **após o jogo iniciar** dependem de código de jogo/JNI/libc/libstdc++ que não é carregado nesta emulação: **não determináveis só por emulação estática** e **não** inventados. Os `.init_array` não foram executados (precisam de libc); só a ausência de referência direta foi verificada.
- Base de carga real e valor absoluto do ponteiro: exigem processo real (dispositivo/AVD) — outro agente detém o emulador; não executado.
- Próximo experimento: em AVD, ler `/proc/<pid>/maps` + `*(base+0x34615c)` (esperado `base+0x19dd0d0`) e observar `g_FFTState+0xd8` / `base+0x19dcca4` antes/depois de um efeito sonoro; refutaria a hipótese se `delta != 0x19dd0d0`.
- Status: slot (§1) `confirmado` por loader+ELF; estado de jogo (§4) `pendente`.
