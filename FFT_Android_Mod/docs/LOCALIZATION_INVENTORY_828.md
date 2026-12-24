# Inventário de localização PT-BR — #828

**Issue:** [#828](https://github.com/c1c3ru/fft_craft/issues/828) — "[Localização] Revisar e ampliar a tradução PT-BR do FFT Craft"
**Escopo desta fatia:** itens "Inventário" e "Validação automatizada" do checklist da issue. Os demais itens (Guia PT-BR, Piloto, Expansão por lotes, Verificação em aparelho) ficam para incrementos posteriores, conforme a disciplina de menor mudança testável do `AGENTS.md`.
**Fora de escopo (por definição da própria issue):** tradução da ficha da Google Play (#795, já fechada); ilegibilidade do formulário de nascimento (#743); janela de configurações em batalha (#726).

## 1. O que já existe (não duplicado aqui)

A maior parte do trabalho de tradução de texto de jogo já existe e é anterior a esta issue (~2 meses): ver `docs/TRANSLATION_PTBR_PROGRESS.md` (728 linhas, 2026-10-13/14) para a narrativa completa. Resumo, sem duplicar o conteúdo lá documentado:

- **Fonte dos textos de jogo:** `fftpack.bin`, dentro do `.obb` do jogo. Não está neste repositório (ativo protegido por direitos autorais, uso pessoal/fã) e **não está acessível a partir deste ambiente de nuvem** — todas as ferramentas de extração bruta (`extract_strings.py`, `extract_and_decode.py`, `dump_source.py`, `roundtrip_test.py`) apontam para `/run/media/c1c3ru/18DB-73EA/base/fftpack.bin`, um ponto de montagem da máquina física do usuário. Só os JSONs já extraídos (`translation/source/*.json`, `translation/ptbr/*.json`) são utilizáveis aqui.
- **8 entries de texto processadas** (`entry36` a `entry43`): `entry38`, `entry41`, `entry42` genuinamente traduzidas; `entry36`, `entry37`, `entry39`, `entry40`, `entry43` são passthrough deliberado (conteúdo em japonês ou bloqueado por outro formato de compressão, já duplicado em outro lugar).
- **Hack de fonte:** 7 novos glifos acentuados PT-BR (ã, õ, ç, â, ê, ô, ó) adicionados a `libgl2jni.so` (ARM e x86), reaproveitando slots de kanji não usados, com backups `.orig_backup` preservados.
- **Pipeline de empacotamento:** `repack_fftpack.py` reconstrói `fftpack.bin` e o grava de volta no `.obb`; build assinado via `scripts/build.sh`.
- **Lacuna confirmada e não resolvida:** diálogos de história/eventos (bytecode em `event_test_evt.bin`, entries 21–26, que referenciam IDs de mensagem em vez de conter texto inline) **não estão decodificados**. É um bloqueio real, específico da versão PSP/WotL, documentado como tal — não é "ainda não procurado".
- **Teste em dispositivo:** `TRANSLATION_PTBR_PROGRESS.md` registra o teste do APK reempacotado como "pendente (aguardando reconexão USB)" na sua própria data; não há evidência posterior conhecida de que tenha sido concluído.

Nenhum PR ou workflow de CI existente toca `translation/` (confirmado via busca na API do GitHub e `grep -l "translation/" .github/workflows/*.yml`, sem resultados) — ou seja, até esta fatia, não havia nenhuma validação automatizada do conteúdo dessas 8 entries.

`git log --oneline -- translation/` mostra apenas 2 commits tocando a pasta: `ccf05ceb` (do mantenedor, corrigindo #743 ao recalcular os limites de abertura de mensagem em `entry41_join.json`) e `dda258ca` (relacionado a #731, não é conteúdo de tradução).

## 2. Achado novo — texto de interface do app (fora do `fftpack.bin`)

`src/res/values/strings.xml` tem **47 strings** (diálogos de download/licença/erro de montagem do OBB, nome do app "FFT WotL"), **100% em inglês**. Não existe pasta `values-pt/` nem `values-pt-rBR/` em nenhum lugar do projeto (`find src/res -maxdepth 1 -type d`).

Diferença importante em relação ao texto do `fftpack.bin`: este é um recurso Android padrão, totalmente editável a partir deste próprio ambiente (sem precisar do `.obb` do usuário), sem a restrição de glifo customizado — as fontes do sistema Android já cobrem PT-BR integralmente. É uma fonte de texto pequena, nova e independente, nunca mencionada em `TRANSLATION_PTBR_PROGRESS.md`. **Ainda não traduzida nesta fatia** — fica registrada aqui como candidata a um incremento futuro e pequeno (provável próxima fatia de "Expansão por lotes" ou uma fatia dedicada).

**Atualização (24/12/2026):** traduzida em `src/res/values-pt-rBR/strings.xml` (44 das 47 chaves; `app_name`, `app_btn_ok` e `kilobytes_per_second` ficam no valor original por serem iguais em PT-BR). O Android escolhe esse arquivo sozinho quando o aparelho está em português do Brasil; em qualquer outro idioma o app continua com `values/strings.xml`. `translation/tools/test_android_strings_ptbr.py` confere chaves, placeholders `%1$s`, quebras de linha e apóstrofos. **Não verificado:** compilação com `apktool`/`aapt2` neste ambiente (ferramenta ausente) e leitura dos diálogos no aparelho.

## 3. Validação automatizada — `translation/tools/validate_ptbr.py`

Novo validador, somente leitura, que opera sobre os JSONs já commitados (`translation/source/*.json` + `translation/ptbr/*.json`) — não depende do `.obb`/`fftpack.bin` ao vivo, logo é executável integralmente neste ambiente de nuvem. Para cada string de cada uma das 8 entries, verifica:

1. **Terminador inalterado** — o byte terminador da string PT-BR é o mesmo da string fonte.
2. **Round-trip codec** — `encode_string(texto_ptbr) → decode_bytes(...)` reproduz exatamente o texto PT-BR, usando o codec real de `fft_text.py` (tabela de caracteres PSP/PSX, controle `{br}`/`{font:XX}`/`{unitname}`/`{0xNN}`).
3. **Drift de contagem de tags** — quando o texto mudou, compara o multiset de tags `{...}` (ex.: `{br}`) entre fonte e PT-BR; sinaliza se a contagem difere.

### Resultado sobre os dados commitados hoje

| Verificação | Resultado |
|---|---|
| Erros de round-trip | **0** em todas as 8 entries |
| Erros de terminador | **0** em todas as 8 entries |
| Divergência de tamanho de lista | **0** em todas as 8 entries |
| Drift de contagem de `{br}` | `entry38_sample.json`: 2 · `entry41_join.json`: 49 · demais 6 arquivos: 0 |

O round-trip e o terminador em 0 erros confirmam, sobre os dados atualmente commitados, as alegações centrais de integridade do pipeline descritas em `TRANSLATION_PTBR_PROGRESS.md`.

**Drift de `{br}` (51 casos, inspecionados manualmente por amostragem):** o padrão é consistente e direcional — PT-BR com **menos** `{br}` que o inglês quando o texto foi consolidado em menos linhas (ex.: `entry38` item #23), ou **mais** `{br}` quando o texto PT-BR mais longo foi dividido em uma linha extra (ex.: `entry38` item #54 e as 49 linhas de diálogo do "Tavernmaster" em `entry41`, todas com o mesmo padrão: inglês com 1 `{br}`, português com 2). Avaliação: **provavelmente reajuste editorial intencional de quebra de linha**, não corrupção acidental — mas **não confirmado como seguro**. Confirmar isso exigiria ler o código de renderização da caixa de diálogo (quantas linhas visíveis ela suporta por vez), o que **não foi feito nesta fatia** — fica registrado como lacuna explícita, não como risco descartado.

`translation/tools/test_validate_ptbr.py` fixa esses números como baseline conhecido (mesmo padrão do pino sha256 de `b01_inventory_audit.py`): as contagens atuais de drift não podem regredir (aumentar) sem revisão manual explícita do pino, mas podem diminuir livremente. Também confirma que as 5 entries passthrough conhecidas (`entry36`, `entry37`, `entry39`, `entry40`, `entry43`) continuam byte-idênticas à fonte.

Execução local: `python3 -m pytest translation/tools/test_validate_ptbr.py -v` → **6 passed, 37 subtests passed**.

## 4. Relação com o rastreador de tarefas (`RE_COMPLETUDE_TASKS.md`)

Não há T-task mapeada diretamente a #828 (diferente de #704↔T14). A tarefa mais próxima é **T30 — "Validar patches e pipeline de tradução existentes"** (depende de T21 e T29, nenhuma delas concluída), cujo critério de aceite inclui "round-trip integral, comparação de todas as entries não editadas, nenhuma alteração opaca não explicada e verificação visual dos glifos/textos modificados em aparelho". O validador desta fatia cobre uma parte do critério de round-trip de T30 (apenas o round-trip textual das 8 entries já commitadas, não os patches de glifo ARM/x86 nem a verificação visual em aparelho) — **não substitui nem conclui T30**, que continua bloqueada por T21/T29 e pela verificação em dispositivo.

## 5. O que foi e o que não foi verificado nesta fatia

**Executado e verificado neste ambiente de nuvem:**
- Busca por PR/CI existente tocando `translation/` (nenhum encontrado).
- Leitura de `src/res/values/strings.xml` e confirmação de ausência de `values-pt*`.
- Construção e execução do validador (`validate_ptbr.py` + `test_validate_ptbr.py`) sobre os 8 pares de JSON commitados — 6 testes, 37 subtestes, todos passando.
- Inspeção manual de amostras do drift de `{br}` (entry38 #23/#54, ~10 linhas de entry41).

**Não executado / não verificável a partir deste ambiente:**
- Qualquer leitura ou alteração do `fftpack.bin`/`.obb` ao vivo (requer a máquina física do usuário).
- Leitura do código de renderização da caixa de diálogo, para confirmar se o drift de `{br}` é seguro em todos os casos.
- Teste em dispositivo físico (build reempacotado, visual dos glifos, in-game).
- Tradução de `strings.xml` (apenas identificada, não traduzida).

**Risco residual:** os 51 casos de drift de `{br}` podem, em teoria, causar corte/sobreposição de texto se o renderizador tiver limite fixo de linhas visíveis — isto é uma hipótese não confirmada, não um defeito comprovado.
