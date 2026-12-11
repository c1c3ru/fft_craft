# T25 (fatia vertical) — Áudio: reconstrução C diferencialmente testada de `CSOUND_IF_SL::StopAll`/`CSOUND_IF::Stop`/`CSOUND_IF::StopAll`/`GetSLFormat`

Depende de T13–T14 (ambas `ready_for_review`). Executado em 2026-12-11, trigésima fatia vertical de P2.

**Estado: `ready_for_review` (pequena fatia, não `done`).** Continua fechando o cluster `CSOUND_IF`/`CSOUND_IF_SL` (`Stop` e `Suspend`/`Resume`/`SetEnable` já fechadas em fatias anteriores). `Pause`, `GetPlaySample`, `ClearSavedata`, `Static_Load`, `Unload`, `IsPlaying`, `Static_DeletePlayer`, o construtor e ~125 funções `Stream_*`/`Static_Delete*`/`EngineUninit`/`CSOUND_LOADER_*` seguem no cluster.

## 1. Por que este grupo

As 4 funções foram achadas por busca no cluster `CSOUND_IF`/`CSOUND_IF_SL` ainda aberto. `CSOUND_IF::Stop` é o mesmo alvo usado no 2º passo da prova de splicing binário de T33 (executada antes desta fatia, nesta mesma sessão) — fechá-la aqui também, por um método totalmente independente (host/ctypes contra modelo C, em vez de execução real via Unicorn a partir de um call site), dá uma confirmação cruzada por método que não existiria fechando-a uma única vez.

## 2. Reconstrução

```c
void CSOUND_IF_SL::StopAll(CsoundIfSl* this) {
    for (int ch = 0; ch < this->max_channels; ch++)      // +0xc, já confirmado (seção 17.1)
        CSOUND_IF_SL::Stop(this, ch);                     // já read_full (seção 667)
}

void CSOUND_IF::Stop(CsoundIf* this, int channel) {
    StopEntry* entry = this->entries[channel];             // +0x124
    if (!this->enabled) return;                            // +0x8
    if (entry == NULL) return;
    if (entry->field_0x4a <= 1) return;
    if (this->type == 4) {                                 // +0x0
        CSOUND_IF_SL::Stop(this->sl, channel);              // +0x4
    }
    entry->field_0x49 &= ~1;
    entry->field_0x4a = 1;
    memset(entry->reserved_0x54, 0, 0x1c);                 // b, tail call real pro memset
}

void CSOUND_IF::StopAll(CsoundIf* this, uint8_t categoryMask) {
    if (!this->enabled) return;
    if (this->channel_count <= 0) return;                  // +0x120
    for (int i = 0; i < this->channel_count; i++) {
        StopEntry* entry = this->entries[i];
        if (entry && (categoryMask & entry->category_flags))  // +0x48
            CSOUND_IF::Stop(this, i);
    }
}

int32_t GetSLFormat(int32_t numChannels) {
    return ((uint32_t)(numChannels - 1) > 1u) ? -1 : 0;     // só 1 ou 2 (mono/estéreo) são válidos
}
```

## 3. Achado estrutural: `CSOUND_IF::Stop` termina numa chamada de cauda real pro `memset`

Depois de marcar os dois campos da entrada (`+0x49`/`+0x4a`), a
função salta direto (`b`, não `bl`) pro `memset@plt` real
(`0x714c4`) sem retornar antes — o retorno observável de `Stop` é o
próprio retorno do `memset` (o ponteiro de destino), nunca lido
pelos chamadores confirmados nesta fatia (`StopAll` de ambas as
classes descartam o retorno).

## 4. Achado secundário: confirmação cruzada por método independente com T33

`CSOUND_IF::Stop` é o mesmo alvo do 2º passo de T33
(`T33_STOP_SPLICE_POC.md`) — ali verificado por execução real do ELF
original dentro de Unicorn a partir de um call site genuíno
(`musicPlayer_Stop`); aqui verificado por um modelo C compilado
nativamente e comparado via ctypes (técnica de T08/T16 em diante).
Os dois métodos, feitos de forma independente, convergem exatamente
nos mesmos offsets de campo (`+0x0` type, `+0x4` sl, `+0x8` enabled,
`+0x48`/`+0x49`/`+0x4a` da entrada, `+0x54`/`0x1c` da cauda zerada).

## 5. Teste diferencial

`docs/re-tools/c-models/t25_csoundif_stopall.c` +
`test_t25_csoundif_stopall.py`: `CSOUND_IF_SL::Stop` (`0xbb838`, já
`read_full`, seção 667) e `GetEnable` (`0xba308`, já `read_full`,
seção 689) stubadas reproduzindo seu comportamento já confirmado; o
`memset@plt` real (`0x714c4`, confirmado thunk PLT genuíno em T33)
stubado via `callable` que executa o zeramento de verdade na memória
do Unicorn, mesma técnica de `test_t08_makeheader.py`. 4 testes: `StopAll`
(SL) em 3 cenários de contagem de canais, `Stop` em 4 cenários
(desabilitado, já parado, `type!=4`, `type==4`), `GetSLFormat` em 7
valores, mais 1 injeção de falha isolando a janela exata
(`+0x54`..`+0x70`) que `Stop` zera. 4/4 testes passando, confirmado
executando só este arquivo (1,164 s); suíte completa de
`docs/re-tools` não reexecutada nesta fatia (impraticável de uma vez,
ver `CLAUDE.md`), mas nenhum arquivo preexistente da suíte foi
alterado por esta fatia além da correção de contagem descrita no
item 7.

## 6. Achado de metodologia: contador fixo de "N módulos de teste reais" precisa acompanhar cada fatia nova

Este arquivo de teste casa com o glob `test_t25_*.py` usado por
`re_four_track_automation.py` (lane `t14_t26`) e seu próprio teste
(`test_re_four_track_automation.py`), que verificam uma contagem
EXATA de módulos (travada em 3 lugares no módulo real e 2 no teste
dele). Cada fatia nova de T14-T26 que acrescenta um arquivo de teste
precisa bumpar essa contagem nos 5 lugares — bug já visto 2× nesta
mesma sessão (29→30 em dois pontos distintos, ao corrigir o CI de
T32/T33); desta vez bumpada de 30 pra 31 junto com esta fatia, não
depois.

## 7. Arquivos produzidos por esta tarefa

- `docs/REVERSE_ENGINEERING_NOTES.md` — seção 690.
- `docs/RE_FUNCTION_INVENTORY.csv` — as 4 funções promovidas a `read_full`.
- `docs/re-tools/c-models/t25_csoundif_stopall.c`, `test_t25_csoundif_stopall.py`.
- `docs/re-tools/re_four_track_automation.py`, `test_re_four_track_automation.py` — contagem de módulos reais bumpada de 30 pra 31.
- Este relatório.

## 8. Pendências que bloqueiam `done` de T25 completo

`Pause`, `GetPlaySample`, `ClearSavedata`, `Static_Load`, `Unload`,
`IsPlaying`, `Static_DeletePlayer`, construtor e ~125 funções
`Stream_*`/`Static_Delete*`/`EngineUninit`/`CSOUND_LOADER_*` ainda
não tocadas; nomes semânticos de `entry->field_0x49`/`field_0x4a`
(bits de estado "ativo"/"playing" exatos) não confirmados além do
comportamento observado.
