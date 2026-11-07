# T25 (fatia vertical) — Áudio: reconstrução C diferencialmente testada de `CSOUND_IF::SetEnable`/`Suspend`/`Resume`

Depende de T13–T14 (ambas `ready_for_review`). Executado em 2026-11-02, vigésima nona fatia vertical de P2.

**Estado: `ready_for_review` (pequena fatia, não `done`).** Continua fechando o cluster `CSOUND_IF`/`CSOUND_IF_SL` (começado em `Stop`, numa fatia anterior desta sessão, e no ciclo de vida completo fechado em 2026-10-16). `Pause`, `StopAll`, `GetPlaySample`, `ClearSavedata`, `Static_Load`, `Unload`, `IsPlaying` e outras ~10 funções pequenas seguem no cluster.

## 1. Por que este grupo

`SetEnable`/`Suspend`/`Resume` foram achadas por busca no cluster `CSOUND_IF` ainda aberto. Minúsculas (8–72 B), e fechá-las juntas revelou uma confirmação cruzada interna que não existiria fechando-as isoladamente.

## 2. Reconstrução

```c
void CSOUND_IF::SetEnable(CSOUND_IF* this, int flag) {
    this->enabled = flag;   // +0x8
}

void CSOUND_IF::Suspend(CSOUND_IF* this) {
    if (!this->enabled) return;
    if (this->suspendState == 1) return;      // +0x11c
    if (this->type == 4) {                    // +0x0, já confirmado (seção 16)
        CSOUND_IF_SL::EngineSuspend(this->sl);  // +0x4, já confirmado (seção 16)
    }
    this->suspendState = 1;
}

void CSOUND_IF::Resume(CSOUND_IF* this) {
    if (!this->enabled) return;
    if ((uint32_t)(this->suspendState + 1) <= 1) return;   // comparação UNSIGNED
    if (this->type == 4) {
        CSOUND_IF_SL::EngineResume(this->sl);
    }
    this->suspendState = 0;
}
```

## 3. Achado principal: confirmação interna do helper sem símbolo `0xba308`

O helper `0xba308` (`ldr r0,[r0,#8]; bx lr`) é literalmente
"GetEnable" — confirmado DENTRO desta mesma fatia (lê exatamente o
offset `+0x8` que `SetEnable` escreve, as duas funções fechadas na
mesma passada). Diferente do padrão de cruzamento-com-outra-sessão já
visto em T08/T16 — aqui a confirmação é interna entre funções
fechadas juntas.

## 4. Achado estrutural: limite de `Resume` é uma comparação unsigned

Os bytes reais fazem `add r3,r3,#1; cmp r3,#1; bls` — pula quando
`(uint32_t)(suspendState+1) <= 1`, ou seja, quando `suspendState` é
`0` OU `-1`. Um modelo testando só `suspendState==0` teria divergido
no caso `-1` — confirmado por injeção de falha dedicada.

## 5. Achado de metodologia: mesmo bug de largura de ponteiro, de novo

A primeira versão do modelo C usava `void* sl` como campo de struct,
o que em host 64 bits desloca todo campo posterior por 4 bytes e
quebrou a comparação byte a byte com o ELF real — corrigido guardando
`sl` como `uint32_t` crú, só convertido pra ponteiro no ponto de
chamada do `callable`. Mesma convenção já usada em
`DisposeObject`/`addlocalprim2`; vale repetir como lembrete mesmo
já tendo sido documentada antes.

## 6. Teste diferencial

`docs/re-tools/c-models/t25_csoundif_suspend_resume.c` + `test_t25_csoundif_suspend_resume.py`: `GetEnable` stubada reproduzindo seu comportamento já confirmado (precisa de stub porque é um endereço fora do intervalo declarado, mesma regra de qualquer `bl` nesta sessão); `EngineSuspend`/`EngineResume` (já `read_full`) stubadas via `callable`. 1 cenário pra `SetEnable`, 4 pra `Suspend`, 5 pra `Resume`, mais 1 injeção de falha isolando o limite `-1` de `Resume`.

Suíte completa de `docs/re-tools`: de 634 pra (634 + 4 desta fatia) = **638 testes** (1.978 → **1.991 subtestes**), todos passando — confirmado em 2 execuções consecutivas.

## 7. Arquivos produzidos por esta tarefa

- `docs/REVERSE_ENGINEERING_NOTES.md` — seção 689.
- `docs/RE_FUNCTION_INVENTORY.csv` — as 3 funções promovidas a `read_full`.
- `docs/re-tools/c-models/t25_csoundif_suspend_resume.c`, `test_t25_csoundif_suspend_resume.py`.
- Este relatório.

## 8. Pendências que bloqueiam `done` de T25 completo

`EngineSuspend`/`EngineResume` não relidas nesta fatia; restante do cluster `CSOUND_IF`/`CSOUND_IF_SL` (`Pause`, `StopAll`, `GetPlaySample`, `ClearSavedata`, `Static_Load`, `Unload`, `IsPlaying`, `GetSLFormat`, `Static_DeletePlayer`, construtor) não tocado.
