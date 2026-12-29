# Formulário de aniversário no Android 13

## Estado observado

- Dispositivo: Xiaomi M2101K7BI, Android 13.
- APK: build diagnóstica de quatro hooks já instalada; este ensaio não instalou APK novo.
- OBB original: SHA-256 `ca56bc16ab20f0f395bf1bdb7651b0073698090d395ac76687dc1aabcca370e3`. O hash do aparelho foi conferido após restaurar o arquivo local.
- Tela reproduzida pelo fluxo Novo Jogo, recusar tutorial, pular abertura e confirmar Ramza.
- Capturas do OBB original: `original-obb-birthday.png` e `original-obb-after-month-up.png` em `/tmp/fft-newgame-all4/`.

Na tela de entrada, a instrução PT-BR original é cortada horizontalmente dentro da caixa pequena (`Digite sua data de na...`). A caixa superior aparece sem texto. Tocar a seta para cima do mês muda o símbolo/valor no campo inferior; o formulário responde ao toque. A data não foi confirmada.

## Tela azul após a animação

Na mesma sessão de validação, depois da animação/vídeo relatada pelo usuário, a captura `/tmp/fft-blue-after-video.png` mostrou o viewport do jogo preenchido de azul sólido. O foco continuava em `GL2JNIActivity`; o PID 28719 permaneceu vivo e o `SurfaceView` reportou aproximadamente 29–30 fps por mais de um minuto. Não apareceu encerramento do processo. No log `FFT_DAT`, a chamada com retorno `0x2af6c8` (instrução BL em `0x2af6c4`) para o registro 161 terminou com `result=4194348`, dentro da capacidade observada de `4195328`.

O registro 161 do OBB original foi extraído e descomprimido offline: é uma TGA RGBA de 512×2048, uma folha de nomes dos créditos com canais RGB brancos e alpha variável. Seu conteúdo não prova relação causal com a tela azul; o carregamento bem-sucedido mostra apenas que esse recurso específico não falhou na decodificação observada. A chamada não é um crash e a taxa de quadros sugere que a surface continuava sendo apresentada, mas ainda falta identificar qual estado de vídeo/transição produziu o azul e qual recurso deveria aparecer nesse estado.

Evidência adicional coletada na sessão atual:

- O disassembly ARM de `ctlopenmov_init` (`0x245ec4`) mostra `set_gEventMovieNo(1)`, seguido por `iOS_InitMovie(1)` e `iOS_StartMovie()`. Isso confirma que o fluxo de abertura solicita o vídeo de evento 1; não identifica por si só o nome final nem prova que a decodificação começou.
- O código Java constrói o caminho do vídeo como `<OBB>/base/` + `MoviePlayer.GetMovieFileName()`, prepara o `MediaPlayer` com uma `SurfaceView` dedicada e só volta a mostrar a view GL no callback de conclusão.
- No logcat lido enquanto a tela azul persistia, a `SurfaceView` GL continuava em aproximadamente 29–30 fps. Repetiu-se `gralloc4: Empty SMPTE 2094-40 data`, mas o recorte não trouxe eventos úteis de `MediaPlayer`/`MediaCodec`. Esses avisos não demonstram falha de vídeo nem explicam a cor azul.
- O inventário verificável do OBB confirma 12 arquivos `base/movie/00.mp4` a `11.mp4`; a política do inventário B01 deste repositório proíbe ler payloads depois da verificação do hash, então nenhum MP4 foi extraído ou inspecionado nesta etapa.
- O histórico `dumpsys media.metrics` contém um ciclo de `c2.mtk.avc.decoder` para vídeo AVC 636×360, 30 fps, `playback-duration-sec=173`, reportado às 21:48:26.540 de 14/12. A primeira captura azul é das 21:49:25.742. A atribuição da métrica aparece como processo `media` (UID 1013), portanto o horário e a duração se correlacionam com a reprodução observada, mas não identificam o arquivo nem provam sozinhos que esse ciclo pertence ao jogo.
- Na captura atual às 22:09:43, `SurfaceFlinger --list` mostra uma única camada `SurfaceView` do jogo. O callback Java `onCompletion` esconde a `SurfaceView` de vídeo e o layout de vídeo, torna a view GL visível, zera os flags Java de reprodução e reseta o `MediaPlayer`. Isso é compatível com retorno ao renderizador GL após o vídeo, mas o callback não foi observado diretamente: `LOG.m_isOutput` é inicializado como `false` e suprime as mensagens Java `MoviePlayer`/`GL2JNIActivity`.
- `ctlopenmov_main` consulta `iOS_getTouchTap()` e tem um caminho de saída via `movie_exit(1)`. O toque central já tentado não mudou a captura; ainda não se sabe se a entrada chegou ao estado nativo.
- A fronteira JNI `GL2JNILib_onTouchEvent` já está disassemblada no inventário (§566): despacha ações Android para `CINPUT_IF_TOUCH`/`CSTR_UTIL`. O getter/setter nativo `iOS_getTouchTap`/`iOS_setTouchTap` acessa o estado global de toque. A sequência estática, portanto, chega do evento Android ao polling do controlador, mas não há leitura em runtime para confirmar que o toque enviado no azul foi aceito.
- Em `Main_FrameMove`, o engine chama `CINPUT_IF_TOUCH::GetGestureTap(0, 128, 128, 400)` e define `iOS_setTouchTap(1)` quando o helper aceita o gesto. O disassembly confirma limites de deslocamento de 128 em X/Y e duração máxima de 400 ms. Isso descreve a condição do toque nativo; não prova que a tentativa anterior chegou ao handler.
- Refinamento do fluxo de `ctlopenmov_main`: com o bit 2 ativo, consulta `iOS_getTouchTap()`; um toque define o evento `0x800`, e esse evento leva a um tail-call de `movie_exit(1)`. Sem o evento, o handler retorna aguardando input. `movie_exit` fecha recursos do filme (`DrawSync`, CD-XA/decoder e ring), não escolhe nem renderiza a tela seguinte. O modo efetivamente ativo no aparelho e a camada que gera o azul continuam desconhecidos.
- **Fluxo de modo e limite da evidência:** o enum confirmado em `REVERSE_ENGINEERING_NOTES.md` §640 é `1=Main`, `2=Movie`, `0=Boot`, `3=Logo` (`7` reservado). Em `Main_FrameMove` (`0x2bbb74`), quando há solicitação pendente, o engine chama `Android_Movie_Play`, passa `(0,0,0)` a `CEGL2_IF::ClearBackdrop` e chama `onGotoNextMode(2)`, entrando em Movie. `Movie_FrameMove` (`0x2c5400`) consulta `Android_Movie_IsPlaying()` e, quando retorna falso, chama `onGotoNextMode` com um valor lido por indireção. `Movie_Init` (`0x2c53e8`) grava zero em um global via slot GOT em `0x347cb4`; o código de `Movie_FrameMove` lê outro endereço (`0x349c8c`). **Não foi provado que esses dois locais representam o mesmo estado**, portanto ainda não se pode concluir que o destino da saída seja Boot. `Boot_FrameMove` (`0x2b3590`) chama `CTHREAD::Sync` e, no caminho de conclusão observado, limpa o backdrop e pede `onGotoNextMode(3)` (Logo); isso só se aplica se runtime confirmar que Boot foi alcançado. `Main_Init` (`0x2bf3e8`) consome a solicitação e grava `-1` em `SetMoviePlaying`. O módulo/frame que gera o azul continua sem identificação.
- A tentativa de reconectar para leitura passiva durante esta investigação retornou `adb: no devices/emulators found`. Nenhum comando de toque, navegação, reinício ou alteração de estado foi enviado ao aparelho.

Conclusão da análise estática inicial (antes da reprodução diferenciadora): as métricas temporais tornavam provável que o vídeo tivesse sido decodificado até o fim, mas não permitiam localizar a causa do azul. Essa hipótese de estado/renderização pós-vídeo foi posteriormente superada pela evidência de execução abaixo.

## Atualização remota — call site faltante corrigiu o azul até Ramza

Os resultados publicados depois deste levantamento isolam a causa do quadro azul na rota de New Game até a confirmação do nome. O PR [#742](https://github.com/c1c3ru/fft_craft/pull/742) adicionou à integração do decoder a chamada direta `CFILE_DAT::Decode` em `0x2af6c4`, usada pelo fluxo com índice 160. Antes da inclusão, a mesma sequência azulava após recusar o tutorial; com apenas esse call site incluído, o APK de SHA-256 `992061fff5af8aca9fb7f7db82ef56d4d997feedd9ab454546d525b99e02a8af` chegou à confirmação de “Ramza” sem a tela azul. A build diagnóstica registrou `caller=0x2af6c8`, `index=160`, `record=160`, capacidade 4.195.328 e saída 4.194.348 bytes.

Isso confirma a correção do azul **até a confirmação de Ramza nessa rota**. Não atribui causa ao registro 161 (TGA dos créditos, carregado com sucesso), não valida o formulário posterior nem a primeira batalha. O formulário ilegível tem acompanhamento separado em [#743](https://github.com/c1c3ru/fft_craft/issues/743) e continua sem causa identificada. O SIGSEGV histórico em `CFILE_DAT::CacheLoad → CFILE_DAT::CacheReplace`, vindo de `GuEmu_libgu_to_gl`, também é uma falha separada e não foi reproduzido no teste mínimo do call site.

O relatório reproduzível atualizado está em [`NEW_GAME_BOOT_ANDROID13.md`](https://github.com/c1c3ru/fft_craft/blob/main/FFT_Android_Mod/docs/re-baseline/NEW_GAME_BOOT_ANDROID13.md); a alteração de código está no PR #742 já incorporado ao remoto. A issue [#725](https://github.com/c1c3ru/fft_craft/issues/725) segue aberta para alcançar e validar a primeira batalha e a primeira interação.

Próxima validação para este fluxo: confirmar no Xiaomi que a build integrada mantém a tela azul ausente além de Ramza e registrar o resultado até a primeira batalha. Se o azul reaparecer, correlacionar primeiro o APK e os call sites efetivamente instalados; não retomar a hipótese do modo Movie/Boot sem uma nova reprodução.

## Experimentos de texto

Foram testadas, em OBBs temporários e sem alterar o APK, três versões da string 1046 em `entry42_help.json`:

1. `Informe seu aniversário.` com instruções curtas: ainda transbordou.
2. `Seu aniversário.` com duas linhas de instrução: a primeira coube, mas a instrução seguinte vazou da caixa.
3. `Seu aniversário.` em uma linha: coube na caixa pequena, mas removeu as instruções de seleção.

As reconstruções focadas do `entry42` foram verificadas sem divergências de strings. Nenhuma versão foi mantida no arquivo de tradução; o texto original foi restaurado. Portanto, encurtar o texto corrige apenas o corte horizontal, com perda de instruções, e não resolve a tela: a caixa superior permanece vazia.

## Hipóteses descartadas e limitações

- A tela preta após recusar o tutorial era uma transição; a abertura exibe legendas quando avança.
- O símbolo vermelho/branco no título existe no atlas original, não indica por si só corrupção do OBB.
- `g2d.dat` do OBB externo e do OBB embutido no ZIP são idênticos (SHA-256 `1a084eaa42df9ce457bcd859009ad57be9d79983aedd0b0b4dc3c2c6dfb55c78`). Isso não identifica a causa do layout.
- A análise existente descreve `ctlbirthday_main` (`0x247eb4`), `ctlbirthday_init` (`0x247a30`) e `birthday_change` (`0x247884`) apenas estruturalmente. O `birthday.bin` ligado ao ELF tem 128 bytes; não foi interpretado como contrato de layout.
- Consultas REA/Hopper para `ctlbirthday_main` e `list_documents` não concluíram. Não há evidência suficiente para afirmar se o defeito está na geometria do painel, no mapeamento de coordenadas ou na renderização do texto.

## Próximo experimento

Obter disassembly reproduzível de `ctlbirthday_init` e `birthday_change`; rastrear os argumentos/retângulos e IDs de recurso passados a `vOpn_add_winpac` e `vOpnwin_noropen`; relacioná-los ao painel mostrado no aparelho. Comparar essas dimensões com a largura/altura efetivamente usada pela string 1046. Critério: explicar por que o texto original ultrapassa a caixa e por que a caixa superior fica vazia, mantendo os controles de mês/dia operáveis. Até essa evidência existir, o problema visual continua aberto na issue #743.

## #743 — endereços das mensagens de abertura (18/12/2026)

Os dois ELFs usam o mesmo retângulo 248×64 e ID 0xb800 para a caixa
superior (1002 em 0x247b18–0x247b58 e 202000 em 0x2d8244–0x2d8278).
No 1002, birthday_change cria o campo de 92×32. Os 128 bytes do recurso
birthday.bin são idênticos nas duas versões.

Wmakemessagepacket (0x100500) lê 32 deslocamentos de 32 bits relativos ao
fim do cabeçalho de 128 bytes. Wserchmessagepointer (0xffa64) seleciona o
grupo pelos bits 11–15 e a mensagem pelos 11 bits inferiores. O laço em
0x16204c conta os terminadores FE e FF. Assim 0xb800 é o grupo 23, item 0.
A tradução mudou o comprimento das mensagens e manteve os deslocamentos
originais. A comparação local das consultas no fftpack.bin mostra:

| Entrada e grupo | Antes | Depois |
|---|---|---|
| 42, grupo 23, posição 0 | 8670, vazio | 8671, instruções completas |
| 42, grupo 23, posição 1 | instruções | expressão de mês/dia |
| 41, grupo 8, posição 1 | base 5243, Manto do Mago | base 6244, Ramza |

Na entrada 41 o descompressor também interpretou F3 00 00 dentro do
cabeçalho como referência, duplicando 25 bytes. O reparo remove a cópia,
repõe o espaço no fim da entrada e recalcula os 32 endereços de cada
grupo de mensagens. Os tamanhos das entradas são preservados. A revisão seguinte também
ajusta os diálogos com retrato da entrada 41. Os testes comparam os 64 ordinais com a imagem original no
ZIP e rejeitam estrutura ou contagem inesperada.

A partir de FFT_Android_Mod, com um caminho de saída ainda inexistente:

```bash
mkdir -p build
python3 -B docs/re-tools/fix_opening_messages.py build/opening-743.obb
python3 -B -m unittest docs/re-tools/test_fix_opening_messages.py
```

O script aceita apenas o OBB PT-BR de referência e cria uma cópia. A imagem
do repositório continua intacta. A comparação byte a byte da segunda revisão
com o original verificou que todas as diferenças ficam nas entradas 41 e 42.

### Evidência no Xiaomi

- **Somente endereços corrigidos**, PID 13710, SHA-256
  `f851d4cd56b052ceec895557422b2b1e13cfaf789a975402156beb52bc11b19f`.
  O formulário exibiu as três linhas no painel superior, February 6 no campo
  central e Aquarius no inferior. O jogo avançou à batalha de Orbonne, onde
  Gaffgarion chamou Ramza pelo nome. O usuário conduziu os toques. O tutorial
  ainda mostrava parte da primeira fala de Darlavon fora do painel.
- **Endereços e diálogos**, PID 14956, SHA-256
  `cf53f32b576ee0e3fa33899ccb28b72b2438705c9aa989d0150a410d01c59207`.
  Esta é a saída do comando acima. A revisão ajusta 141 falas. Os testes
  verificam as 235 mensagens com retrato do grupo selecionado, incluindo as
  duas de Darlavon, e preservam as demais mensagens byte a byte. O limite
  de duas linhas com até 40 caracteres por linha é uma estimativa, com
  reserva para substituições. Não mede a largura de cada glifo.

O menu de lições do tutorial no PID 14956 mostrou a fala inicial do Mestre
Darlavon inteira, em duas linhas abaixo do nome. Das 141 alterações, 107
só reposicionam as quebras de linha e 34 também revisam a redação.
A validação visual cobre essa fala. Na tela de formação ainda apareceu
“Manto do Mago”. A origem desse nome nessa tela não foi isolada. O teste
não alterou arquivos de salvamento. O defeito de desenho ao lado do chocobo
é tratado separadamente no adaptador de texturas.

## #917 — endereços dos textos de ajuda, entrada 38 (27/12/2026)

A entrada 38 do `fftpack.bin` tinha o mesmo defeito das entradas 41 e 42: 1280 mensagens
traduzidas com os 32 deslocamentos do texto original. Os grupos 12–31 caíam no meio de outras
mensagens. `fix_opening_messages.py` agora recalcula também esse cabeçalho; o texto não muda.

| Consulta | Antes | Depois |
|---|---|---|
| grupo 13, posição 1 | descrição de um demônio do zodíaco | "Faca — Usada para autodefesa…" |

O OBB gerado tem SHA-256 `c03ad6409893735f2bb7cdc21cfa44e34dba6de22c6e056b39dd52c17cae8b62`.
Ele difere da segunda revisão da #743 (`cf53f32b…`) somente nos 128 bytes desse cabeçalho.

Desde 29/12/2026 a mesma ferramenta também acentua "no mês ou" nessa ajuda (a frase cresce 1 byte, dentro da sobra
da entrada 42), e o SHA-256 passou a `3c27e902f02511bb91feec89407fb85be5bc2930506ec3dee2298de424effe86`.

No mesmo dia os signos e os meses dessa tela passaram a vir de `translation/ptbr/entry42_help.json`
(`birthday_texts()`), centralizados como em inglês, e o SHA-256 passou a
`6c782e688d266364a2adbded1b333555a56cbe5465a76b64be9b39a956312400`.

**Correção do diagnóstico (27/12/2026, Xiaomi M2101K7BI, com esse OBB ativo).** A ajuda do Cetro da
Serpente, na ficha do personagem, apareceu em inglês ("A staff with a giant serpent scale…"),
embora a entrada 38 tenha esse texto em português. Essa tela não lê a entrada 38. A ajuda da Faca
não chegou a ser aberta. No `libgl2jni.so` ARM do APK, por análise estática:

| Fonte do texto | Endereço virtual | Usada por |
|---|---|---|
| `worldhelpbuf` | `0x38de10` | `ctlhelp_init`, `ctlhelp2_init`, `ctlopenhelp_init` |
| bloco sem símbolo | `0x3f0624` | `pspMsgLzwBaseGet`, que ignora o argumento; chamada por `disp_helpmenu`, `disp_helpmenu2`, `Wdisp_helpmenu`, `bHelpMessage`, `eHelpMessage`, `jHelpMessage` |

Não foi encontrada leitura da entrada 38 com índice constante; índice calculado não foi descartado.
Portanto, o reparo do cabeçalho é correto nos dados, mas sem efeito observado no jogo.
Os dois blocos têm 2430 e 1552 mensagens. Em cada um, 846 são idênticas às da entrada 38 original
e já têm tradução. Trocá-las aumenta o bloco em cerca de 10 KB, então não cabem no lugar.
Não corrige o nome ilegível da missão na taverna, também registrado na #917.
