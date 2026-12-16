# #731 — Análise interprocedural das tabelas de ponteiros (B01)

- **Issue:** #731 (frente B01, repo `c1c3ru/fft_craft`)
- **Data:** 2026-12-15
- **ELF:** `FFT_Android_Mod/src/lib/armeabi/libgl2jni.so`
- **SHA-256:** `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`
- **Main:** `b0059547b116eed4eb91a9333dd45ec1756eb936`
- **Spec:** `specs/B01-730-731.md` (v1.0)
- **Ferramenta:** `FFT_Android_Mod/docs/re-tools/b01_pointer_table_edges_731.py`
- **Artefato:** `FFT_Android_Mod/docs/re-results/B01_POINTER_TABLE_EDGES_731.json`

## Resumo executivo

**32 de 32 arestas provadas. 0 refutadas. 0 unresolved.**

As 32 fontes `unreached_unresolved` da #489 que pertencem a esta issue
vivem em três funções libvorbis alcançáveis só por despacho indireto
através dos structs `exportbundle` (`registry.c`):

| Função | Fontes | Aresta que a prova |
|---|---|---|
| `0008e634` | 20 | direta: `vorbis_synthesis` 0x9ce64, `_mapping_P[0]` campo `+0x10` |
| `00088d70` | 4 | transitiva: dentro de `0008e634`, 0x8e744, `_floor_P[tipo]` campo `+0x14` |
| `000890ec` | 8 | transitiva: dentro de `0008e634`, 0x8ea78, `_floor_P[tipo]` campo `+0x18` |

A fonte restante (33ª), `0x2ca89c`, pertence à #730 e está fora deste
escopo — não aparece nos vereditos.

A cadeia de prova é transitiva e cada elo foi confirmado duas vezes:
análise estática (resolvedor GOT + slots de quadro) **e** microexecução
delimitada no Unicorn (8/8 casos, 4 variantes NZCV cada, BLX nunca
executado).

**Nada foi reclassificado por esta PR.** A ferramenta não toca em
`B01_SOURCE_CLASSIFICATION.json`/`.md`, nem em
`semantic-certificates.json` (303 certificados), nem em A04/T06/T12. A
reclassificação das 32 fontes (mover de `unreached_unresolved` para um
nível alcançado) é um passo posterior, dependente da revisão
independente B01.732 e da decisão do Cícero — ver §9.

## 1. O despacho: idioma PIC com slot GOT, não literal absoluto

A varredura de literais do `b01_vtable_group_731.py` encontra zero
ocorrências porque o despacho libvorbis não usa literal absoluto. O
padrão real, confirmado por desmontagem e por microexecução, é:

```text
ldr rX, [pc, #off]      ; rX = DESLOCAMENTO ate o slot GOT
ldr rX, [pc, rX]        ; rX = *(slot GOT) = base do array
ldr rY, [rX, rT, lsl #2] ; rY = array[tipo] (struct exportbundle)
ldr rY, [rY, #campo]    ; rY = struct+campo (ponteiro de funcao)
blx rY
```

Arrays (`.dynsym` STT_OBJECT, todos com relocação `R_ARM_RELATIVE`):

| Símbolo | Endereço | Elementos | Slot GOT |
|---|---|---|---|
| `_mapping_P` | `0x344920` | 1 | `0x345f18` |
| `_floor_P` | `0x344930` | 2 | `0x345f1c` |
| `_residue_P` | `0x344924` | 3 | `0x345f20` |

Structs (`floor0/floor1/mapping0_exportbundle`, `.dynsym`, cobertura
byte a byte já provada em `B01_VTABLE_GROUP_731.json`):

| Struct | Endereço | Campos relevantes |
|---|---|---|
| `floor0_exportbundle` | `0x343148` | `+0x14` → `0x88d70`, `+0x18` → `0x890ec` |
| `floor1_exportbundle` | `0x343164` | `+0x14` → `0x898c8`, `+0x18` → `0x8946c` |
| `mapping0_exportbundle` | `0x343180` | `+0x10` → `0x8e634` |

Unicidade (reverificada pela ferramenta): exatamente **um** slot
`R_ARM_RELATIVE` aponta para cada alvo (`0x34315c→0x88d70`,
`0x343160→0x890ec`, `0x343190→0x8e634`); exatamente os 3 slots
conhecidos apontam para dentro da tabela (`0x344920→0x343180`,
`0x344930→0x343148`, `0x344934→0x343164`). Dos 18 alvos da tabela, só
os 3 conhecidos (mais a entrada oculta `0x8eb34`, dentro do intervalo
de `0x8e634`) contêm fontes; os outros 15 intervalos têm zero fontes —
nenhum vizinho não classificado.

O índice (`tipo`) é dado de runtime, validado no parse em
`vorbis_synthesis_headerin` (`cmp r2,#1; bhi erro` para chão,
`cmp r2,#2; bhi erro` para resíduo, `cmp r8,#0; bne erro` para
mapeamento) e armazenado só depois (`str r2,[r7,#4]!`,
`str r8,[sl,#4]!`). A prova enumera **todos** os índices válidos do
array (0..len-1); o tipo 0 é o que atinge os 3 alvos.

## 2. As três arestas provadas

### 2.1 Direta — `0009ce64` (`vorbis_synthesis`) → `0008e634`

- Site `0x9ce64`, `blx r3`, em `vorbis_synthesis` (entrada declarada
  do inventário, alcançada `strict` pela descida do classificador).
- Cadeia estática: `ldr r3,[pc,#0x78]` (literal `0x2a90c4`) →
  `ldr r3,[pc,r3]` (slot GOT `0x345f18` = `0x344920` = `_mapping_P`) →
  `ldr r3,[r3,r2,lsl #2]` (índice = tipo de mapeamento, de
  `[r8,#0x120]`) → `ldr r3,[r3,#0x10]` → `blx r3`.
- `_mapping_P` tem 1 elemento: índice 0 → struct `0x343180` →
  campo `+0x10` → **`0x8e634`**.
- Microexecução `9ce64-mapping-type0` (trecho `0x9ce3c→0x9ce64`,
  tipo=0): `r3 = 0x8e634` nas 4 variantes NZCV.
- Caso de controle `9ce64-mapping-type1` (tipo=1): `r3 = 0x960f0` —
  leitura fora do array de 1 elemento (struct `residue0`, campo
  `+0x10`), **não** é o alvo; documenta o limite do índice.

### 2.2 Transitiva — `0008e744` (dentro de `0008e634`) → `00088d70`

- `0008e634` está provada por 2.1, logo seu corpo é alcançável. A
  descida local **estrita** a partir de `0x8e634` (sem assumir retorno
  de chamada) alcança `0x8e744` e `0x8ea78`.
- Site `0x8e744`, `blx r2`. Cadeia estática: base GOT em
  `[fp,#-0x50]` (escrita no prólogo: `ldr r4,[pc,#0x4d8]` literal
  `0x2b9700` + `add r4,pc,r4` = `0x347d58`, `str r4,[fp,#-0x50]`) →
  `ldr r4,[ip,r2]` (r2 = literal `0xffffe1c4`, slot `0x345f1c` =
  `0x344930` = `_floor_P`) → `mov sb,r4` → `ldr r2,[sb,lr,lsl #2]`
  (lr = tipo de chão) → `ldr r2,[r2,#0x14]` → `blx r2`.
- `_floor_P` tem 2 elementos: índice 0 → struct `0x343148` →
  campo `+0x14` → **`0x88d70`**; índice 1 → `0x898c8`.
- Microexecução: `8e744-floor-array` (`sb = 0x344930`),
  `8e744-floor-type0` (`r2 = 0x88d70`), `8e744-floor-type1`
  (`r2 = 0x898c8`).

### 2.3 Transitiva — `0008ea78` (dentro de `0008e634`) → `000890ec`

- Site `0x8ea78`, `blx ip`. Cadeia estática: mesma base GOT
  `[fp,#-0x50]` → `ldr r4,[ip,r3]` (r3 = literal `0xffffe1c4`,
  slot `0x345f1c` = `_floor_P`) → `ldr ip,[r4,ip,lsl #2]`
  (ip = tipo de chão) → `ldr ip,[ip,#0x18]` → `blx ip`.
- Índice 0 → struct `0x343148` → campo `+0x18` → **`0x890ec`**;
  índice 1 → `0x8946c`.
- Microexecução: `8ea78-floor-array` (`r4 = 0x344930`),
  `8ea78-floor-type0` (`ip = 0x890ec`), `8ea78-floor-type1`
  (`ip = 0x8946c`).

## 3. Vereditos (32/32 provados)

| Função | Fontes provadas |
|---|---|
| `0008e634` | 20 — `0008e9a8 0008e9f0 0008eafc 0008eb14 0008ec74 0008ed2c 0008ed3c 0008ed4c 0008edc8 0008edd8 0008ede4 0008edf4 0008ee60 0008ee68 0008ee78 0008ee88 0008ee98 0008eff0 0008f000 0008f010` |
| `00088d70` | 4 — `00088e68 00088e80 00088e94 00088eac` |
| `000890ec` | 8 — `00089150 000891bc 00089254 00089278 000892c0 00089314 000893a0 000893cc` |

`verdict_counts: {"proven": 32}`. Nenhum veredito `unresolved`,
nenhum `refuted`. Os alvos dos BLs internos dessas funções são libgcc
(`002cb2f4 002cb48c 002ca8a4 002cb2f0 002cb484`), fora do escopo.

## 4. Números da ferramenta (artefato regenerado)

```text
B01_731_ARM_SITES=464
B01_731_THUMB_SITES=5
B01_731_GOT_LOADS=7983
B01_731_FORWARD_MATCHES=2
B01_731_DISPATCH_RESOLVED=61
B01_731_MICRO_RAN=8
B01_731_MICRO_MATCHED=8
B01_731_PROVEN_FUNCTIONS=['00088d70', '000890ec', '0008e634']
B01_731_VERDICTS={"proven": 32}
```

- **Sweep indireto:** 464 sites ARM (`bx lr` = retorno,
  excluídos; 445 `blx`, 11 `ldr pc,[..]`) + 5 sites Thumb nas 9
  funções declaradas (em `_Znwj`, `__cxa_type_match`,
  `__cxa_call_unexpected` — runtime C++, não despacho vorbis).
- **Despachos resolvidos:** 61 de 445 `blx` — 11 via arrays GOT
  (os 3-chave + 8 outros: `_floor_P` +0x0c/+0x10,
  `_residue_P` +0x00/+0x08/+0x0c/+0x10, `_mapping_P` +0x00/+0x08)
  e 50 com alvo concreto (ex.: `0x845b0 → 0x8eb34`, a entrada oculta).
  384 ficam sem resolução (`365 × "no GOT load resolved in chain"`,
  `19 ×` base GOT desconhecida) — conservador, por AC3 ficam
  `unresolved`, não são promovidos.
- **Forward check GOT:** 7983 cargas de deslocamento GOT; 2 matches
  (`0x181b00`, `0x1f75b8`, ambos `pc_indexed` — outros despachos GOT,
  não vorbis; registrados, não usados nos vereditos).
- **Microexecução:** 8 casos, 8 com o valor esperado, cada um em 4
  variantes NZCV com o mesmo valor final e o mesmo caminho estático;
  o BLX e qualquer chamada nunca executam; escritas só na página de
  pilha; páginas mapeadas do ELF (resto zero).
- **Alcance:** `vorbis_synthesis` (0x9cd08), `vorbis_dsp_clear`,
  `vorbis_info_clear`, `vorbis_synthesis_headerin` e
  `vorbis_analysis_headerout` — todas alcançadas `strict` pela descida
  do próprio classificador (`sc.descend`, mesmas entradas do
  inventário). Os 3 alvos eram `strict=False, assumed=False` antes
  desta análise — confirma o gap que a #731 fecha.
- **Classificação intacta:** `total_sources 2126`,
  `unreached_unresolved 33`, `gap_owners_total 33` — lidos, não
  alterados.

## 5. Método (o que a ferramenta faz)

1. **Reverificação:** tabela de 18 slots (`matches_committed_artifact:
   true`), unicidade dos slots, vizinhos por intervalo exidx.
2. **Sweep:** todos os sites indiretos ARM (janelas de 4 bytes, sem
   parar em pools) e Thumb (9 funções declaradas).
3. **Fatiamento regressivo** (`trace_register`, seção 4): cadeia
   estática por site, atravessando desvios condicionais para frente
   sem salto de entrada no trecho.
4. **Resolvedor GOT** (seção 5b): rastreia o registrador do BLX
   (`_resolve_reg`) com três modelos novos:
   - **slots de quadro** (`_resolve_frame_slot`): `[fp,#off]` resolve
     pelo STR mais recente do prólogo (o STR tem de estar no prefixo
     retilíneo de entrada — sem controle entre a entrada e ele — o
     que prova dominância; sem STM no trecho verificado);
   - **array simbólico**: carga indexada sobre base concreta com
     índice de runtime vira `array[base]<<shift`; a carga do campo
     vira `array_field(base, campo)` — o índice nunca precisa ser
     concreto;
   - **deslocamento de índice** lido de `operand.shift`
     (ver §6, bug 3).
5. **Microexecução** (seção 6): emulador genérico de trecho com
   sementes explícitas, 4 variantes NZCV, verificação de caminho,
   parada no BLX.
6. **Vereditos** (seção 7): aresta direta (site em código alcançado
   pela descida do classificador) ou transitiva (site dentro de
   função já provada, alcançável da entrada dela por descida local
   estrita, até 3 rodadas de ponto fixo).

## 6. Bugs encontrados e corrigidos durante o trabalho (Reflexion)

1. **Capstone `ins.cc` é 1-based** (EQ=1 … LE=14, AL=15, NV=16), não
   o código ARM de 4 bits (EQ=0 … AL=14). Com `(14, 15)` o `ble`
   de 0x8e6d8 era tratado como incondicional e bloqueava o rastreio.
   Corrigido para `(15, 16)`; medido: `beq→1, bne→2, ble→14, b→15,
   cmp→15`. Teste de regressão `test_ble_is_conditional`.
2. **`mem.scale` é sempre 1 e `mem.lshift` sempre 0 no ARM** — o
   deslocamento do índice está em `operand.shift` (`(tipo, valor)`).
   Usar `scale` como shift lia o endereço errado
   (`0x8e6f0` lia `0x3440e0` em vez de `0x345f1c`). Novo helper
   `_index_shift`; testes `test_no_shift_is_zero` /
   `test_lsl_2_is_two`.
3. **Profundidade do slot:** `_resolve_frame_slot` abortava a
   profundidade > 4, mas a cadeia de `0x8e744` chama o slot a
   profundidade 5 (fonte do STR a 6–8). Limite alinhado a 8, igual a
   `_resolve_reg`. (Um `UnboundLocalError` no guarda de profundidade
   — `chain` referenciado antes de atribuído — foi corrigido no
   mesmo passo.)
4. **Página parcial em PT_LOAD:** `_map_page` exigia o segmento
   cobrir a página inteira; `0x343000` (struct `mapping0`) não
   cobria. Agora mapeia a interseção e preenche o resto com zero.
5. **Endereço de página errado:** `0x8EB000` (6 dígitos) não existe
   no ELF; o pool de literais é `0x08eb2c`, página `0x8e000`, já
   coberta pelos trechos. Entrada removida da lista de páginas.
6. **Slot de quadro vs. desvios para trás:** a primeira versão do
   slot abortava em qualquer desvio; o trecho `0x8ea2c` cruza
   laços (`bhs/bne` para trás) entre o prólogo e o LDR. A versão
   final ignora desvios no scan e exige o STR no prefixo retilíneo
   de entrada (dominância), o que vale para o prólogo de `0x8e634`.

## 7. O que NÃO foi feito / não mudou

- `B01_SOURCE_CLASSIFICATION.json` e `.md`: **não alterados** (a
  ferramenta só lê). A reclassificação é um passo posterior (§9).
- `semantic-certificates.json` e os 303 certificados: intocados.
- A04 (encerrada), T06, T12: intocados.
- Nenhuma escrita no GitHub; nenhum merge; nenhum OBB baixado; o
  jogo não foi executado.
- 4 dos 12 sites de despacho vorbis identificados manualmente
  (`0x8c950 0x8c9cc 0x8ca44 0x8d018`) não resolveram estaticamente
  (cadeias cruzam o laço de parse com checagem de limites em
  runtime). Não são necessários para os 32 vereditos e ficam
  documentados como não resolvidos, não como provados.

## 8. Limitações e riscos residuais

- **Modelo de slot de quadro:** assume que nenhum STM escreve no
  slot entre o STR do prólogo e o LDR. Verificado: nenhum STM em
  `[0x8e654, 0x8ea78)`. A microexecução confirma os valores nos 3
  sites-chave por execução real dos trechos.
- **Índice de runtime:** a prova cobre todos os índices válidos do
  array; o limite operativo é a validação em parse (não só o tamanho
  do array). Para `_mapping_P` (1 elemento), tipo=1 leria o struct
  errado (`0x960f0`, caso de controle M2) — a validação em parse é
  o que impede isso em execução normal.
- **Microexecução cobre trechos, não funções inteiras:** os 8 casos
  provam os despachos, não o comportamento completo de `0x8e634`.
- **Resolvedor conservador:** 384 de 445 sites BLX ficam sem
  resolução; qualquer aresta futura precisa do mesmo tratamento
  (prova, não proximidade).

## 9. Pendências (para o coordenador)

- **Revisão independente B01.732** do executor, do teste e deste
  relatório, conforme AC6.
- **Reclassificação das 32 fontes** em
  `B01_SOURCE_CLASSIFICATION.json`/`.md` (e, por consequência,
  `B01_GAP_EXIDX_OWNERS.json` / `B01_done` na #489): só após a
  revisão e com decisão do Cícero. O que a prova sustenta: as 32
  fontes passam de `unreached_unresolved` para alcançadas via as 3
  arestas acima (20 via `0x9ce64→0x8e634`, 4 via `0x8e744→0x88d70`,
  8 via `0x8ea78→0x890ec`), mantendo `total_sources 2126` e
  `thumb_edges_modeled false` (AC4). O teste
  `test_b01_source_classification.py` deve rodar após qualquer
  alteração (AC5).
- **Envio da PR B01.733** (coordenador): arquivos em `731-files/`.

## 10. Testes e regressão

- Teste focado: `test_b01_pointer_table_edges_731.py` — **33 testes,
  33 passados** (20 sintéticos + 13 no ELF real, incluindo a
  regeneração do artefato). A primeira corrida do arquivo tinha 2
  falhas, ambas em dados sintéticos do próprio teste (bytes de
  instruções escritos à mão e formato dos intervalos exidx), não na
  ferramenta — corrigidas; o arquivo passa integral na regressão
  completa.
- Regressão completa local (clone `repo-731`, venv da A04.2,
  2026-12-15 ~22:40 -03, 6m03s):
  `python3 -m unittest discover -s FFT_Android_Mod/docs/re-tools
  -p 'test_*.py'` → **Ran 1089 tests in 360.996s — OK (skipped=13),
  EXIT=0**. Zero falhas. Os 13 skips são pré-existentes (o `semantic_pilot.py`
  imprime 2 erros de uso de `--workers` fora do intervalo durante a
  coleta, sem falhar nenhum teste).

## 11. Arquivos da PR (em `731-files/`)

| Arquivo | Conteúdo |
|---|---|
| `b01_pointer_table_edges_731.py` | executor (seções 1–7 + `build`/`main`) |
| `test_b01_pointer_table_edges_731.py` | 33 testes (sintéticos + ELF real + regeneração) |
| `B01_POINTER_TABLE_EDGES_731.json` | artefato regenerado (813.403 bytes) |
| `B01_POINTER_TABLE_EDGES_731.md` | este relatório |

Destino no repo: `FFT_Android_Mod/docs/re-tools/` (executor + teste),
`FFT_Android_Mod/docs/re-results/` (artefato),
`FFT_Android_Mod/docs/re-baseline/` (relatório, a confirmar pelo
coordenador).

Reprodução (a partir da raiz do clone, venv da A04.2):

```bash
PYTHONPATH=FFT_Android_Mod/docs/re-tools python \
  FFT_Android_Mod/docs/re-tools/b01_pointer_table_edges_731.py \
  FFT_Android_Mod/src/lib/armeabi/libgl2jni.so --repo-root . \
  --out FFT_Android_Mod/docs/re-results/B01_POINTER_TABLE_EDGES_731.json
```

## 12. Reflexion (tentativas)

| Alvo | Tentativa | Evidência | Hipótese da falha | Mudança | Status |
|---|---|---|---|---|---|
| microexecução M1 | 1/3 | `unmapped page 00343000` | `_map_page` exigia segmento cobrir a página inteira | mapeia interseção + zero | refutada (causa corrigida) |
| microexecução M1 | 2/3 | `unmapped page 008eb000` | página `0x8EB000` não existe (pool é `0x08eb2c`) | removida da lista | refutada (causa corrigida) |
| resolução 0x8e744 | 1/3 | `site 0008e744 not resolved` | resolvedor sem modelo de slot de quadro | `_resolve_frame_slot` + `array`/`array_field` | confirmado (após bugs 1–3, 6) |
| resolução 0x8e744 | 2/3 | `array base 0x2de130` | `mem.scale`=1 usado como shift | `_index_shift` via `operand.shift` | confirmado |
| resolução 0x8ea78 | 1/3 | `no GOT load resolved in chain` | slot abortava em desvios para trás | scan ignora desvios + STR no prefixo de entrada | confirmado |

Evidência objetiva (números da ferramenta, §4) valida a entrega.
Nenhum teste ou CI declarado verde sem confirmação da ferramenta.
