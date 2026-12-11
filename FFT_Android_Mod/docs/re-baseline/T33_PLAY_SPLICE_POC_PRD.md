# T33 (3º passo) — PRD: splicing de uma chamada VIRTUAL real (vtable lida em tempo de execução)

## 1. Objetivo

Os dois primeiros passos de T33 provaram que o mecanismo de
splicing funciona para (1) uma função pura, sem chamadas, e (2) uma
função com chamadas externas via ENDEREÇO FIXO conhecido em tempo de
compilação. Falta o terceiro caso, documentado como pendência de
ambos os passos anteriores: uma chamada C++ VIRTUAL de verdade — o
endereço de destino não está embutido no código compilado, é lido de
uma vtable em tempo de execução a partir de `this`.

## 2. Nota de metodologia: Ghidra (REA) deu limites de função errados neste binário

Antes de escolher o alvo, uma tentativa de usar `mcp__rea__procedure_assembly`
(Ghidra, via REA) pra confirmar candidatos deu resultados incorretos:
pedindo o disassembly de `0xba684` (`CSOUND_IF::Stop`, já confirmado
por execução real em T33 2º passo e T25, 124 B) o Ghidra devolveu um
bloco de ~1.900 B começando em `0xba190` que nem contém `0xba684`
como entrada de função — a instrução ali é um `beq` no MEIO de outra
função. O mesmo aconteceu com os 3 candidatos de vtable sugeridos
pelo subagente `inventario` (`LoadPCM`, `Play`, `Stream_Load`):
Ghidra devolveu blobs enormes e sem relação com o pseudo-C já
documentado. **Causa:** detecção de limites de função do Ghidra,
nesta sessão REA, não está confiável para este `.so` stripped/PIC —
não é um problema da documentação (NOTES.md estava certa). **Correção:**
voltado ao método que o resto deste projeto já usa — Capstone direto
sobre a seção `.text` do ELF via `pyelftools`, com endereço e tamanho
exatos do CSV (que vêm de `nm -D`/símbolos reais, não de heurística).
Com Capstone, os 3 candidatos de vtable bateram exatamente com o
pseudo-C já documentado (achado positivo: a documentação estava
certa, o Ghidra estava errado).

## 3. Candidatos confirmados por disassembly real (Capstone)

- `CSOUND_IF_SL::LoadPCM` (`0xbbe7c`, 448 B): 4 chamadas virtuais
  reais (`GetNumChannels`@vtbl+0x2c, `GetBitDepth`@vtbl+0x34,
  `FillBuffer`@vtbl+0x10, destrutor/`Release`@vtbl+0x4), todas em
  `ldr r3,[obj]; ldr r3,[r3,#N]; blx r3`.
- `CSOUND_IF_SL::Play` (`0xbc0a4`, 452 B): 1 chamada virtual real,
  dupla indireção (`ldr r3,[playItf]; ldr r3,[r3]; blx r3`) —
  convenção OpenSL ES (`(*playItf)->SetPlayState(playItf, 3)`).
- `CSOUND_IF_SL::Stream_Load` (`0xbc5a4`, 216 B): 3 chamadas
  virtuais em 2 objetos diferentes.

**Escolhido: `CSOUND_IF_SL::Play`.** Mais simples (1 chamada virtual,
não 3-4), mesmo esqueleto estrutural já confirmado em `Stop`/`StopAll`
(array de canais stride `0x88` a partir de `this+0x10`, campo de
"habilitado"/estado por canal), e call site real já existente e
`read_structural` (`musicPlayer_Play`/`CSOUND_IF::Play`, paralelo
exato de `musicPlayer_Stop`/`CSOUND_IF::Stop` usado no 2º passo).

## 4. Cadeia de chamada real confirmada

`musicPlayer_Play(int,int,int,int)` (`0x2b2fe8`, já `read_structural`)
→ `bl 0xbad78` (3 call sites: `0x2b30c4`, `0x2b31fc`, `0x2b3228`) →
`CSOUND_IF::Play(int,int,int,int,uchar)` (`0xbad78`, 400 B) → `bl
0xbc0a4` (2 call sites: `0xbae40`, `0xbaefc`, ambos sob `this->type==4`)
→ `CSOUND_IF_SL::Play` (`0xbc0a4`).

O harness usa os dois call sites de `CSOUND_IF::Play`: `0xbae40`
para a reprodução adiada (`1` em `[sp,#4]`) e `0xbaefc` para
a imediata (`0` em `[sp,#4]`). Ambos gravam `r5` em `[sp]`.

## 5. Disassembly dos caminhos modelados (Capstone)

```
0xbc0a4: ldr ip,[r0,#0x10]          ; canal = this+0x10 + channel*0x88
0xbc0a8: push {r3-r8,sb,lr}
0xbc0ac: mov r6,#0x88
0xbc0b0: mla r6,r1,r6,ip
0xbc0b4: ldr ip,[r6,#4]             ; field_0x4
0xbc0b8: mov r8,r0                   ; r8 = this
0xbc0bc: mov r7,r1                   ; r7 = channel
0xbc0c0: cmp ip,#0
0xbc0c4: mov sb,r2                   ; sb = vol
0xbc0c8: mov r4,r3                   ; r4 = pan (não usado no caminho modelado)
0xbc0cc: bne #0xbc170                ; *** retrigger, NÃO MODELADO ***
0xbc0d0: ldr r3,[r6,#0x3c]           ; field_0x3c
0xbc0d4: cmp r3,#0
0xbc0d8: beq #0xbc1f4                ; retorno r0 = this (quirk já visto em CSOUND_IF_SL::Stop)
0xbc0dc: bl #0xbb9b4                 ; guard(this, channel) -- nome real desconhecido
0xbc0e0: cmp r0,#0
0xbc0e4: bne #0xbc1f8                ; *** guard!=0, NÃO MODELADO (chama Stop + retry) ***
0xbc0e8: ldr r3,[sp,#0x24]           ; loopFlag (6º argumento ABI, contando this)
0xbc0ec: mvn r4,#0 ; mvn r5,#0       ; -1,-1
0xbc0f4: cmp r3,#0
0xbc0f8: movne r3,#3
0xbc0fc: str sb,[r6,#0x4c]           ; field_0x4c = vol
0xbc100: strd r4,r5,[r6,#0x28]       ; loop start pair = -1,-1
0xbc104: strd r4,r5,[r6,#0x30]       ; loop end pair = -1,-1
0xbc108: strne r3,[r6,#0x48]         ; *** só se loopFlag!=0: field_0x48=3 ***
0xbc10c: bne #0xbc164                ; *** loopFlag!=0: retorna SEM chamar a vtable! ***
0xbc110: cmp sb,#0
0xbc114: movne r3,#1
0xbc118: strne r3,[r6,#0x58]
0xbc11c: streq sb,[r6,#0x58]         ; field_0x58 = (vol!=0)?1:vol(==0)
0xbc120: mov r0,r8 ; mov r1,r7
0xbc128: bl #0xbc03c                 ; helper(this,channel) -- nome real desconhecido
0xbc12c: ldr r3,[r6,#0x74]           ; field_0x74
0xbc130: cmp r3,#0
0xbc134: beq #0xbc1f4                ; retorno r0 = resultado do helper 0xbc03c
0xbc138: ldr r0,[r6,#0x78]           ; playItf  <- EXATO MATCH com NOTES §17.3 ("+0x78")
0xbc13c: mov r3,#2 ; str r3,[r6,#0x48]
0xbc144: ldr r3,[r0]                 ; *playItf
0xbc148: mov r1,#3                   ; SL_PLAYSTATE_PLAYING
0xbc14c: ldr r3,[r3]                 ; (*playItf)[0]  -- *** CHAMADA VIRTUAL REAL ***
0xbc150: blx r3                      ; (*playItf)->SetPlayState(playItf, 3)
0xbc154: cmp r0,#0
0xbc158: bne #0xbc1f4                ; falhou: retorna resultado, NÃO marca estado
0xbc15c: mov r3,#3 ; str r3,[r6,#0x50]  ; estado = tocando
0xbc164: mov r3,#0
0xbc168: str r3,[r6,#0x58]
0xbc16c: pop {r3-r8,sb,pc}
```

## 6. Escopo desta prova (explicitamente parcial, como T33 steps 1-2)

Modelados: os 2 pontos de retorno antecipado (field_0x3c==0;
field_0x74==0), o desvio "loopFlag!=0 pula a chamada virtual", a
chamada virtual com sucesso e com falha. **Não modelados** (fora do
escopo — provar o mecanismo, não RE completo de `Play`): ramo
`field_0x4!=0` (retrigger, `0xbc170`); ramo `guard!=0` (chama
`CSOUND_IF_SL::Stop` real e repete); semântica exata dos helpers
`0xbb9b4`/`0xbc03c` (estubados, não lidos).

## 7. Decisão de metodologia reaproveitada

`differential_harness.run_original` continua não usado, pela mesma
razão documentada nos 2 passos anteriores (não suporta iniciar a
execução de um call site real fora do range da própria função
patchada). A chamada virtual é provada escrevendo um endereço
ESCOLHIDO PELO TESTE na vtable montada em memória e registrando esse MESMO endereço em
`stub_calls` — verificando que o código redirecionado chama o destino da tabela mesmo
quando o destino só existe como dado em memória, não como constante
no código compilado.
