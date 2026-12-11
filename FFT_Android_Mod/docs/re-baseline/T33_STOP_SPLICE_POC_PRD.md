# T33 (segundo passo) — PRD: splice de uma função com chamadas externas reais

Continuação de [`T33_GETSLFORMAT_SPLICE_POC.md`](T33_GETSLFORMAT_SPLICE_POC.md) (primeiro passo, função pura,
zero chamadas). Pendência que esse relatório deixou em aberto: "resolver o caso de função com chamadas
externas" — este PRD fecha essa lacuna pro caso mais simples tratável (chamadas `bl` diretas a endereço
fixo, sem vtable).

## 1. Alvo escolhido e por quê

`CSOUND_IF::Stop(int)`, `0xba684`-`0xba700` (124 B). Escolhida (via subagente `inventario`, não
reinvestigada à mão) por: nenhuma fatia reconstruída ainda existe pra ela; faz exatamente 2 chamadas
`bl` a endereço fixo (sem vtable — a indireção por vtable fica dentro de `CSOUND_IF_SL::Stop`, um nível
abaixo, fora de escopo aqui); e tem um call site real já confirmado em uma função bem distante no
binário (`musicPlayer_Stop`, cluster de áudio de alto nível, não o cluster `CSOUND_IF`), o que também
prova que o splice funciona a qualquer distância dentro do alcance de 24 bits do `bl` (aqui, ~526 KB).

## 2. Desmontagem real (Capstone, confirmada nesta tarefa, não suposta)

```
0xba684: ldr r3, [r0, #0x124]      ; r3 = this->entries (ponteiro para array de ponteiros)
0xba688: push {r4, r5, r6, lr}
0xba68c: mov r5, r0                ; r5 = this
0xba690: mov r6, r1                ; r6 = channel
0xba694: ldr r4, [r3, r1, lsl #2]  ; r4 = entries[channel]
0xba698: bl #0xba308               ; r0 = GetEnable(this)
0xba69c: cmp r0, #0
0xba6a0: beq #0xba6ec              ; !enabled -> early return (r0 = 0)
0xba6a4: cmp r4, #0
0xba6a8: beq #0xba6ec              ; !entry -> early return (r0 = enabled, não-zero)
0xba6ac: ldrb r3, [r4, #0x4a]
0xba6b0: cmp r3, #1
0xba6b4: bls #0xba6ec              ; entry->0x4a <= 1 (unsigned) -> early return (r0 = enabled)
0xba6b8: ldr r3, [r5]              ; r3 = this->mode (offset 0)
0xba6bc: cmp r3, #4
0xba6c0: beq #0xba6f0              ; mode == 4 -> ramo que chama CSOUND_IF_SL::Stop
0xba6c4: ldrb r3, [r4, #0x49]
0xba6c8: mov r2, #1
0xba6cc: strb r2, [r4, #0x4a]      ; entry->0x4a = 1
0xba6d0: bic r3, r3, #1
0xba6d4: strb r3, [r4, #0x49]      ; entry->0x49 &= ~1
0xba6d8: add r0, r4, #0x54
0xba6dc: mov r1, #0
0xba6e0: mov r2, #0x1c
0xba6e4: pop {r4, r5, r6, lr}
0xba6e8: b #0x714c4                ; tail call memset(entry+0x54, 0, 0x1c); memset@plt (confirmado PLT thunk)
0xba6ec: pop {r4, r5, r6, pc}      ; early return
0xba6f0: ldr r0, [r5, #4]          ; r0 = this->sl  (CSOUND_IF_SL* this)
0xba6f4: mov r1, r6                ; r1 = channel
0xba6f8: bl #0xbb838               ; CSOUND_IF_SL::Stop(this->sl, channel) -- já testada em T25
0xba6fc: b #0xba6c4                ; cai no mesmo rabo (marca stopped + memset)
```

Retorno: `0` se desabilitado; o valor de `GetEnable` (não-zero) se não houver entry ou já estiver
parado; senão, o valor de retorno do próprio `memset` (que por convenção devolve seu 1º argumento,
`entry+0x54`), via tail call -- não um valor "bonito", é o que o `b` real produz.

`0x714c4` é confirmado thunk PLT real (`add ip,pc,#0x200000` / `add ip,ip,#0xd6000` / `ldr pc,[ip,...]!`
repetido), não executável sob Unicorn sem simular o linker dinâmico -- **precisa ser stubado**, e já
existe convenção pronta pra isso em `test_t08_makeheader.py:117-120` (escreve os bytes reais via
`uc.mem_write`, devolve `dest`). `0xba308` (`GetEnable`) e `0xbb838` (`CSOUND_IF_SL::Stop`) também serão
stubados (não deixados rodar de verdade): o primeiro por uniformidade com o padrão já usado em
`test_t25_csoundif_suspend_resume.py:77-91`; o segundo porque rodar de verdade puxaria a complexidade de
vtable que o PoC anterior já deixou documentada como pendência, fora de escopo aqui.

## 3. Call site real usado (confirmado por desmontagem, não suposto)

```
0x2b2f7c: musicPlayer_Stop()  (confirmado pelo inventario + semantic-evidence/002b2f7c.md)
  ...
  0x2b2fb8: ldr r0, [r6]        ; r0 = this (CSOUND_IF global)
  0x2b2fbc: bl #0xba684         <- call site patchado nesta fatia
  0x2b2fc0: ldr r0, [r6]
  0x2b2fc4: mov r1, #8
  0x2b2fc8: bl #0xba5ac         ; CSOUND_IF::Unload -- NUNCA executado neste teste: LR é forçado pra
                                 sentinela logo depois do bl patchado, igual ao PoC anterior.
```

Distância `0xba684 - 0x2b2fbc = 0x807c8` (~526 KB) -- dentro do alcance de 24 bits (`imm24<<2`,
±32 MB) de um `bl` incondicional.

## 4. Por que não extender `differential_harness.run_original`

Seu modelo de controle (um único intervalo `[start, end)`, fuga = stub ou falha) não cobre executar a
partir de um call site REAL fora desse intervalo (o próprio ponto da fatia anterior). Como a fatia
anterior já tinha feito essa escolha e documentado o motivo, mantenho o mesmo padrão (harness dedicado
e pequeno no próprio arquivo de teste) em vez de generalizar o módulo compartilhado usado por ~30
testes — risco desproporcional ao ganho para um 2º PoC isolado. **O que É reaproveitado, byte a byte,
do módulo compartilhado:** a assinatura de `stub_calls` (endereço -> callable(uc) -> r0) e os próprios
callables de `memset`/`GetEnable`, copiados das convenções já testadas em T08/T25, não reinventados.

## 5. O que este incremento prova além do PoC anterior

O PoC anterior (`GetSLFormat`) prova splice de uma função SEM nenhuma chamada. Este prova que o
código splicado, rodando de um endereço de scratch arbitrário, consegue ele mesmo emitir chamadas
reais (`bl`/`blx` via ponteiro de função pra endereço fixo) de volta pro binário original -- incluindo
uma chamada CONDICIONAL (só quando `mode == 4`), que é o caso que mais importa pra migração de
verdade: a maioria das funções do motor não são puras, chamam outras.
