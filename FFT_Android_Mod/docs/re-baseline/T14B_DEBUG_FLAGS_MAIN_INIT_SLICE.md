# T14b (fatia vertical, continuação de T14/#704/R03): `Debug_SetDebugDirectBtn`/`Debug_SetMapPolyCheck`

Depende de T08–T10 (todas `ready_for_review`). Executado em 2026-12-20,
continuação de T14 dentro do escopo de #704 (R03 do `RE_COMPLETION_TRACKER.json`).

**Estado: incremento pequeno, não fecha T14/#704 por completo.** T14
exige fechar `Boot_Init` (já `read_full`), `Main_Init`, `Main_FrameMove`,
`Main_FrameRender` — os três últimos (5.8–16 KB cada) seguem
`read_structural`, não tocados aqui. Esta fatia fecha dois setters de
flag de debug pequenos (56 B e 132 B) que `Main_Init` chama, já citados
por nome na seção 64 das notas ("achado bônus") mas nunca lidos byte a
byte.

## 1. Por que esta função

Os três alvos nominais restantes de T14 (`Main_Init` e os dois
`Main_Frame*`) continuam grandes demais pra uma fatia só. `Debug_
SetDebugDirectBtn`/`Debug_SetMapPolyCheck` são as duas únicas chamadas
de `Main_Init` ainda sem leitura completa pequenas o bastante (56 B e
132 B) pra reconstrução total nesta fatia, seguindo o mesmo critério já
usado em T14 (`Boot_FrameMove`, par pequeno de `Boot_Init`) e T16/T22/T26.

## 2. Reconstrução

```c
void Debug_SetDebugDirectBtn(int32_t val) {
    for (int32_t idx = 0xf; idx != 0x13; idx++)
        SetField(g_debugFlagsTable, idx, val);   // idx = 15..18
}

void Debug_SetMapPolyCheck(int32_t val) {
    SetFixedDebugValue(0xa4, val);
    for (int32_t idx = 0x13; idx <= 0x18; idx++)
        SetField(g_debugFlagsTable, idx, val);   // idx = 19..24
}
```

`SetField`/`SetFixedDebugValue` são os nomes de conveniência desta
fatia para `0xb546c` e `0x2b9cac` — tratados como caixa-preta nos dois
lados do teste (mesma convenção de T14 para `CTHREAD::Sync` etc.).

## 3. Achado: as duas funções compartilham a mesma tabela

As duas funções resolvem a MESMA cadeia GOT (literal pool → offset →
`ldr r,[pc,r]`) até o MESMO slot, `0x346738` — calculado byte a byte a
partir dos imediatos reais de cada `ldr` em cada função, não inferido
por posição ou nome (ver NOTES §691 pro cálculo completo). Os índices
que cada função escreve são faixas vizinhas (15-18 e 19-24) da mesma
tabela, não tabelas separadas.

`0xb546c(base, idx, val)`, lido por completo: `ldr r3,[r0]` (desreferencia
o ponteiro recebido — um nível de indireção, não o ponteiro bruto),
`mla r1,#0x84,idx,r3` (elemento = `array_interno + idx*132`), `str
r2,[r1,#0x10]` (escreve `val` no offset 0x10 do elemento) — array de
structs de 132 B, sem checagem de limite. `0x2b9cac(id, val)`: `cmp
r0,#0x25` só decide uma chamada condicional extra quando `id==0x25`
(não usado neste caso: `id` fixo é `0xa4`=164); a escrita em si (`str
r1,[r0,#0xd04]`, tabela PC-relative + `id*4`) acontece sempre, sem
checagem de limite.

## 4. Teste diferencial

`docs/re-tools/c-models/t14b_debug_flags_main_init.c` +
`test_t14b_debug_flags_main_init.py`: os setters reais (`0xb546c`,
`0x2b9cac`) são stubados nos dois lados via callables que registram os
argumentos exatos recebidos — confirmando índices, valor e ponteiro-base
exatos, não só que alguma chamada ocorreu. O ponteiro-base é um slot GOT
real (`0x346738`) resolvido por cálculo, apontando para um valor
sentinela nunca desreferenciado pelos stubs (mesmo padrão de
`THREAD_THIS`/`GL_THIS` em T14).

4 cenários de valor (`0`, `1`, `0x7fffffff`, `-1`) batem exatamente nas
duas funções, mais 1 teste cruzado confirmando que as duas resolvem o
mesmo ponteiro-base, mais 1 injeção de falha confirmando que os índices
lidos dos bytes reais (15-18 / 19-24) não são intercambiáveis com uma
faixa ingênua (0-3). Suíte de `docs/re-tools`: 4 testes novos, 8
subtestes, todos passando (ver execução registrada no PR).

## 5. Arquivos produzidos por esta tarefa

- `docs/REVERSE_ENGINEERING_NOTES.md` — seção 691.
- `docs/RE_FUNCTION_INVENTORY.csv` — `Debug_SetDebugDirectBtn` e
  `Debug_SetMapPolyCheck` promovidas a `read_full`.
- `docs/re-results/RE_COMPLETION_TRACKER.json` — R03 movida de
  `planned` para `in_progress`, evidência registrada.
- `docs/re-tools/c-models/t14b_debug_flags_main_init.c`,
  `test_t14b_debug_flags_main_init.py`.
- Este relatório.

## 6. Pendências que bloqueiam `done` de T14/#704 completo

`Main_Init` (5.832 B, ~98% estrutural, quase linear, 230 chamadas a
`iOS_setV2Icon`), `Main_FrameMove` (13.272 B) e `Main_FrameRender`
(16.164 B) seguem `read_structural`, não lidas por inteiro. `0xb546c`
e `0x2b9cac` tratados como caixa-preta — identidade semântica exata da
"tabela de flags de debug" (nome real, layout completo do struct de
132 B) não confirmada além do que os bytes desta fatia mostram.
Transições externas/internas de boot completo e os demais subsistemas
citados na seção 64 (CRECT, CTHREAD::Register, initSaveFFT, CFFT_STATE)
não revisitados nesta fatia.
