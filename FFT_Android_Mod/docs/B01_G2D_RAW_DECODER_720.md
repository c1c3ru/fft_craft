# B01/DAT #720 — RAW_GetBuf decoder: capacidade, roteamento e consumidores de 149

Consolida, para as 4 caixas de aceite do #720, evidência já produzida por
trabalho anterior (#736, #738, #725, PRs #719/#805/#836/#842/#850/#851) e
pela leitura direta do código em `native/jni/dat_android.c` e
`native/decoder/decode_record.c`. Nenhum teste ou ferramenta novo foi
necessário para fechar as caixas restantes; este documento amarra o que já
existia, espalhado entre issues, PRs e comentários, a cada caixa específica.

ELF pinado: `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`
(`docs/re-tools/b01_overlap_elf_evidence.py::PINNED_ELF_SHA`).
OBB pinado: `main.202000.com.square_enix.android_googleplay.FFT_en2.obb`,
sha `ca56bc16ab20f0f395bf1bdb7651b0073698090d395ac76687dc1aabcca370e3`
(`docs/re-tools/b01_obb_metadata.py`). Todo o projeto está pinado a
exatamente um ELF e um OBB; não há uma segunda versão em escopo.

## Caixa 1 — consumidores de 149, separados por versão (já marcada no #720)

Resolvida por delimitação, registrada no próprio #720 citando o PR #842: a
sessão real de 8min12s no Xiaomi não exercitou o índice 149; consumidor não
demonstrado, sem inferir inalcançabilidade universal. Base estática
independente (issue #736, fechada, PR #749): varredura exaustiva de `.text`
achou os 14 chamadores diretos (`BL`) do dispatcher de decode (`0xb6e70`);
nenhum passa 149 como imediato no site da chamada; o único que resolve um
salto atrás até um par literal (`0x2bc23c`) resulta em 148/144, nunca 149.
Reexecutado agora (`docs/re-tools/b01_g2d_index149_736.py` contra
`src/lib/armeabi/libgl2jni.so`) para confirmar que a evidência ainda vale no
HEAD atual:

```
caller_count: 14
literal_149_at_a_caller_site: []
consumer_demonstrated_for_149: False
```

"Separar por versão" não se aplica: há exatamente um ELF e um OBB pinados em
todo o repositório (seção acima).

## Caixa 2 — origem, extensão, alocação, offset e capacidade por família

`native/jni/dat_android.c` define exatamente duas famílias de destino do
decode patch:

| Família | Origem/alocação | Offset | Capacidade | Como é obtida |
|---|---|---|---|---|
| `m_WorkMem` (`decode()`, 12 sites) | `struct work_memory m_WorkMem` (`allocation`, `aligned`, `kib`) | `work.aligned - work.allocation`, checado `<= 63` (alinhamento) | `work.kib * 1024` | Lida do estado do jogo em tempo de execução, nunca do tamanho descomprimido do registro |
| `RAW_GetBuf` (`fft_dat_decode_raw`, 2 sites: `0x2afee8`/`0x2aff78`) | Alocador do próprio `RAW_GetBuf` (`0xaf5b0`), getter em `0xaf118` | 0 (comentário nas linhas 109-110 do arquivo) | `0x20000` (131072) fixo no código | Constante hardcoded, derivada da RE do alocador real, nunca do tamanho descomprimido |

Confirmação com execução real, não apenas leitura de código:

- `RAW_GetBuf`: confirmado em dispositivo real (Xiaomi, Android 13) —
  comentário de 2026-12-19 no #720: 40 chamadas reais, todas com
  `result=131072,over=0`.
- `m_WorkMem`: confirmado em emulador x86 com tradução ARM — comentário de
  2026-12-15: capacidade observada 4.195.328 B = 4097 KiB, batendo com o
  modelo `work.kib*1024`; reconfirmado em hardware real no próprio #743
  (logs `caller=2bc240 index=148 ... capacidade=4195328`,
  `caller=2b6a28 index=147 ... capacidade=4195328`).
- `test_decode_record.py::test_capacity_preflight_does_not_write` (PR #850)
  exercita exatamente essas duas capacidades reais (131072 e 4195328) no
  decoder host, confirmando o preflight sem escrita em ambas.

## Caixa 3 — caminho de tamanho exato e insuficiente, retorno de erro preservado

Lendo `native/decoder/decode_record.c` (`fft_decode_record`, linhas 41-43):

```c
const size_t declared = le32(record + 8);
if (declared > destination_available)
    return FFT_DECODE_SHORT_OUTPUT;
```

O tamanho declarado no cabeçalho do registro (dado não confiável, vindo do
arquivo) é comparado contra `destination_available` — a capacidade real do
buffer de destino, recebida como parâmetro pelo chamador — **antes** de
qualquer descompressão. A capacidade nunca é inferida do tamanho
descomprimido; é o inverso: o tamanho declarado é validado contra a
capacidade real já conhecida.

Cobertura de teste já existente:

- `test_dat_raw_adapter.py::test_exact_capacity_both_sites_translated_and_identity_indices`
  — tamanho exato, nos dois sites RAW_GetBuf, resultado = `CAPACITY` e bytes
  idênticos ao esperado.
- `test_dat_raw_adapter.py::test_one_byte_short_preserves_error_and_destination`
  — um byte a mais que a capacidade: retorna -1, destino (com guard bytes)
  inalterado.
- `audit_dat_raw_adapter.py::audit()` (`oversized_record_149`, contra o OBB
  real): índice 149 real (8.388.652 B declarados) nos dois sites RAW_GetBuf,
  resultado -1, destino inalterado — contra o maior registro real do
  catálogo, não um caso sintético.
- `native/decoder/tests/test_decode_record.py` (PR #850, host-only, CI
  dedicado `decoder-host.yml`): `test_capacity_preflight_does_not_write`
  (131072 e 4195328, `capacidade-1` e `capacidade+17`) e
  `test_forged_maximum_length_is_rejected_without_write` (tamanho declarado
  forjado `0xffffffff`) confirmam que o preflight nunca escreve além da
  capacidade real, inclusive sob tamanho declarado adversarial.
- PR #851 corrigiu uma falha real reproduzida no host: `read_record()`
  (`dat_android.c`) comparava `st.st_size` já truncado para `uint32_t`;
  um arquivo esparso sintético de `tamanho_esperado + 2^32` passava pela
  checagem por coincidência dos bits baixos, resultando em 131072 quando o
  correto era -1. Corrigido comparando o tamanho de 64 bits antes da
  truncagem. Isso alcança a família `RAW_GetBuf`/`m_WorkMem` acima da
  camada do decoder (`fft_decode_record`), na leitura do próprio arquivo.

## Caixa 4 — rotas no decoder limitado vs. legado; contrato do autosave

Tabela de patch em `JNI_OnLoad` (`native/jni/dat_android.c`):

- `sites[]` (12 endereços, `0x2af4ec`...`0x2c75c0`) → `decode()` → família
  `m_WorkMem`, sempre ativa (não depende de nenhuma flag de build).
- `raw_sites[]` (2 endereços, `0x2afee8`/`0x2aff78`) → `raw_decode()` →
  usa `fft_dat_decode_raw` (família `RAW_GetBuf`, limitada) **somente**
  quando `FFT_RAW_BOUNDED` está definido na build **e** o caller resolvido
  é exatamente `0x2afeec`/`0x2aff7c` **e** `mode <= 9` **e** `is_g2d(dat)`;
  caso contrário cai no `original_decode` (legado). Na build padrão (sem
  `FFT_RAW_BOUNDED`), esses 2 sites ficam sempre no legado, só com log
  adicional (comentário #725).

12 + 2 = 14, batendo com a contagem independente da Caixa 1 (14 chamadores
diretos do dispatcher) — os dois levantamentos, por métodos diferentes
(varredura estática de `.text` vs. leitura das tabelas de patch do próprio
hook), se confirmam mutuamente.

`is_g2d()` restringe as duas famílias a caminhos terminados em
`/base/g2d.dat`; qualquer outro destino (inclusive `autosave.dat`) cai
sempre em `original_decode`, preservando seu contrato separado — confirmado
por `test_dat_raw_adapter.py::test_other_path_uses_legacy`.

## Conclusão

As 4 caixas de aceite do #720 têm evidência reproduzível, em sua maioria já
confirmada por execução real (dispositivo ou emulador), não apenas por
leitura estática de código, e incluem uma falha real corrigida (PR #851).
Nenhuma lacuna nova foi encontrada e nenhum teste ou ferramenta novo foi
necessário para as caixas 2 e 4; este documento consolida o que já existia
espalhado entre #736, #738, #725, #743 e os comentários do próprio #720.

## Revalidação host-only — 2026-12-21

- A leitura do adaptador próprio usa descritor independente, verifica a extensão integral do arquivo e a tabela antes de alocar o buffer privado de entrada; o comprimento de leitura vem da entrada de tabela validada contra a extensão do arquivo, não do tamanho descomprimido. Rejeita sobreposição ao índice, limites inválidos e leitura incompleta. Essas verificações são compartilhadas pelas duas rotas limitadas.
- Duas novas regressões sintéticas no adaptador cobrem nove metadados inválidos (arquivo com extensão total correta), recuperação após rejeição, registro terminando exatamente no EOF e caso de um byte além. O teste de destino insuficiente agora verifica também o segundo caller no harness. Resultado local: 8/8 adaptador, 16/16 decoder, tanto normal como UBSan, sem APK/OBB real ou execução Android.
- Qualificação da tabela de rotas: a rota de trabalho também delega ao legado quando não corresponde ao destino alinhado esperado ou ao modo/caminho permitido; valores inválidos restantes são rejeitados. O teste sintético com caminho de autosave confirma a delegação no adaptador RAW, sem executar o decoder de saves do aplicativo. A caixa 4 está documentada sem afirmar equivalência desse decoder legado.
- Os registros históricos mostram capacidade **reportada pelo adaptador** e sucesso nos chamadores observados; não são uma inspeção independente da extensão efetivamente alocada em todos os destinos. A sessão real não exercitou o segundo caller RAW nem o caminho insuficiente; oito dos doze sites de trabalho tinham identidade ainda pendente na evidência anterior (#759). Os casos sintéticos fortalecem a caixa 3, mas não substituem essa validação no runtime. A caixa 2 ainda requer a comprovação de alocação/capacidade remanescente nos destinos não observados; não concluir universalidade ou fechar a issue somente pela consolidação documental.
- As evidências de versões dizem respeito à tupla de referência identificada acima. Builds/OBBs de diagnóstico distintos relatados nas issues não são indistintamente equivalentes a essa tupla.
