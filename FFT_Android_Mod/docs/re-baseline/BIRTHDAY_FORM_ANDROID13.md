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

Conclusão atual: as métricas temporais tornam provável que o vídeo tenha sido decodificado até o fim antes da captura azul, e a camada visível é compatível com a view GL após conclusão. O defeito parece estar no estado/renderização nativa após o vídeo, mas ainda não há evidência suficiente para afirmar a causa raiz ou aplicar uma correção.

## Próximo experimento para a tela azul

Preservando a sessão e o save, primeiro resolver estaticamente o alvo global indireto usado por `Movie_FrameMove` e confirmar se `Movie_Init` o inicializa. Depois, quando ADB voltar a conectar, identificar o módulo ativo e capturar o primeiro frame/log após a conclusão do vídeo sem enviar input. Se for necessária reprodução, pedir autorização antes de sair da tela atual. Não atribuir o azul ao registro 161, a Boot ou ao `ClearBackdrop(0,0,0)` sem correlação causal. A causa raiz permanece **pendente**.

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
