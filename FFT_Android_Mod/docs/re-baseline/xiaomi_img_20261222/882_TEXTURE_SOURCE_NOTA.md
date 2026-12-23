# Evidência — #882: origem exata do fragmento (textura do logo)

**Data**: 2026-12-22. Continuação de `882_NOTA.md`.

## Posição e interação confirmadas ao vivo (instrumentação em runtime)

Com sondas `FFT_DIAG_*` instaladas via `fft_splice_patch_bl` (build de teste,
nunca instalado sobre o build de produção sem autorização), confirmado:

- O retângulo da região `CRECT` id `0x29` (lido direto de `Main_Init`, raw
  vaddr `0x2c05b4`) é `x=1762 y=108 w=192 h=192` em pixels reais de tela —
  essa caixa contém inteiramente a posição do fragmento já reportada
  (x≈1808–1915, y≈140–266).
- Essa região só fica habilitada (`CRECT::SetEnable`) quando
  `iOS_getV2Icon(0x2e) != 0`; confirmado ao vivo: `iOS_getV2Icon(0x2e) = 2`,
  `SettingsBundle_IsLeftHand() = 0` → habilita o lado direito (`0x29`), não
  o esquerdo (`0x2a`).
- Tocar nessa área chama `Android_Web_Open("http://sqex-bridge.jp/", 0)` —
  confirmado pelo usuário no aparelho (o toque realmente abre o navegador).

Ou seja: a posição e o comportamento de toque são de um botão real de
configurações/link oficial (não lixo de memória nem vazamento de tela).

## Origem da imagem desenhada (achado novo desta nota)

A **imagem** desenhada nesse botão, porém, não é o ícone esperado — é um
recorte da própria textura do logo "SQUARE ENIX". Extraído diretamente de
`base/g2d.dat` (dentro do OBB `main.202000...obb`, container `YOX`/zlib já
documentado em `docs/re-tools/r01d_g2d_catalog_738.py`): entrada de catálogo
nº 4 (e duplicata nº 5), TGA 960×640 24bpp, é a imagem completa do logo
"SQUARE ENIX" em fundo preto (`882_g2d_source_logo_full.png`, anexo).

Recortando a letra "E" de "ENIX" dessa textura (aproximadamente
x=540–600, y=275–330 no espaço 960×640 da textura) e colocando lado a lado
com o fragmento real da tela de título (`882_fragment_vs_logo_sideside.png`,
anexo): **formato, proporção e a barra vermelha interna batem
exatamente**. Não é semelhança — é o mesmo recorte de pixels.

## Hipótese de mecanismo (ainda não confirmada por assembly)

O botão de configurações/link (posição e toque corretos, via `CRECT 0x29`)
está sendo desenhado com a textura/offset errado: em vez do ícone de
engrenagem/link esperado, o desenho está amostrando um canto da textura do
logo da Square Enix — sugerindo um índice de atlas ou um texture handle/slot
de OpenGL reaproveitado sem recarregar corretamente entre a tela de logo e a
tela de título. A chamada exata que faz esse bind ainda não foi localizada
(não está em `Main_FrameRender`, nem no despachante `AppEngine_FrameStep`,
nem nos lugares que leem `CRECT::GetRect`/`GetDrawRect` para essa região —
busca estática exaustiva já feita e documentada na conversa; próximo passo,
se necessário, seria instrumentar chamadas de bind de textura em vez de
coordenadas de sprite).

## Anexos desta nota

- `882_g2d_source_logo_full.png` — logo "SQUARE ENIX" completo (960×640),
  extraído de `base/g2d.dat` (catálogo nº 4).
- `882_fragment_vs_logo_sideside.png` — comparação lado a lado: recorte da
  textura do logo (esquerda) vs. fragmento real capturado no aparelho
  (direita).
