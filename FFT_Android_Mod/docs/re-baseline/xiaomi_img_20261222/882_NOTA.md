# Evidência — #882 (logo da Square Enix cortado/fragmentado)

**Data**: 2026-12-22. **Aparelho**: Xiaomi M2101K7BI, Android 13, 2400×1080 (USB,
serial AIBUR4JBNBLNQKKZ). **Pacote**: `com.square_enix.android_googleplay.FFT_en2`,
versionCode 1002, já instalado (nenhuma instalação/reinstalação feita nesta sessão).
Captura via `adb exec-out screencap`, sem interação por toque, sem gravação de save.

## Arquivos

- `882_square_enix_logo_frame.png` — frame da tela de logo "SQUARE ENIX®" isolada,
  capturado durante o boot. Logo completo, aparentemente bem centrado/proporcional
  neste frame específico.
- `882_title_screen_with_corner_fragment.png` — tela de título (Final Fantasy
  Tactics: The War of the Lions), capturada ~2s depois. Mostra um fragmento branco
  com barra vermelha no canto superior direito.
- `882_corner_fragment_closeup.png` — recorte ampliado (2x) do canto superior
  direito da imagem anterior.

## Observação confirmada ao vivo

O usuário relatou, olhando o aparelho em tempo real, "parte do logo da Square Enix
no canto superior direito" na tela de título — a mesma tela capturada aqui (frame
idêntico por SHA-256, não uma coincidência de timing). O fragmento tem o formato
exato de uma letra "E" do logotipo (traço branco em "C" com uma barra vermelha
central), não um recorte por aspect ratio/letterbox: a tela de título em si está
corretamente com pillarbox (barras pretas nas laterais, conteúdo central intacto).

## Hipótese revisada

Não é o mecanismo de FBO quadrada (`GX_Init`/`CGX_SCREEN_CORRECT`, ver comentários
da issue) que melhor explica ESTE sintoma especificamente — aquele mecanismo afeta
o blit da tela inteira, não explicaria um glifo isolado persistindo numa tela
seguinte. Candidato mais provável: um sprite/ícone do sistema legado "V2 icon" de
overlay (`iOS_v2menuSetScreenSize`/`iOS_setV2Icon`/`iOS_SetIconPosition`, citado em
`Main_Init()` e na seção 34.6 de `REVERSE_ENGINEERING_NOTES.md`) ocupando o canto
superior direito — posição clássica de banners do Game Center no iOS original —
reaproveitando por engano um índice do atlas de textura que hoje aponta para um
glifo do logo da Square Enix. Não confirmado; precisa rastrear qual chamada de
sprite desenha nesse canto especificamente.
