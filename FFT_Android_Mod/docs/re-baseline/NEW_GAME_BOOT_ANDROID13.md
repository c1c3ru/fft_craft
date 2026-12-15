# Android 13 — diagnóstico do início de New Game

## Resultado observado

No Xiaomi M2101K7BI, Android 13, 2400 × 1080, a build anterior exibia o menu com **New Game**. Ao escolher New Game, recusar o tutorial e seguir pela abertura, a área de jogo ficava azul sólida enquanto o processo permanecia ativo. Esse quadro foi registrado em #725.

A análise do ELF encontrou uma chamada direta adicional a `CFILE_DAT::Decode` em `0x2af6c4`, fora da lista de chamadas interceptadas pelo adaptador. O fluxo de New Game usa esse ponto com índice 160. A build mínima que adiciona somente essa chamada à lista progrediu pela mesma sequência e exibiu a confirmação do nome “Ramza”, sem tela azul até esse ponto.

## Evidência do aparelho

- Dispositivo: Xiaomi M2101K7BI, Android 13, paisagem.
- APK mínimo com o novo call site: SHA-256 `992061fff5af8aca9fb7f7db82ef56d4d997feedd9ab454546d525b99e02a8af`.
- Fluxo exercitado: inicialização → menu principal → New Game → recusar tutorial → pular abertura → confirmação do nome Ramza.
- Build diagnóstica com os quatro call sites adicionais registrou `caller=2af6c8 index=160 record=160 capacity=4195328 result=4194348`. A versão mínima manteve apenas `0x2af6c4`; ela também chegou à confirmação do nome.
- O APK e o OBB não são incluídos no repositório. A build isolada pode ser refeita com NDK r28c e `scripts/build-dat-test.sh`.

O resultado confirma a correção da transição que antes ficava azul até a confirmação do nome. Ainda não valida a primeira batalha nem toda a abertura.

## Falha separada ainda pendente

O buffer de crash do aparelho também contém uma execução distinta, PID 9931, SIGSEGV em `0xdeadcab1`, com pilha em `CFILE_DAT::CacheLoad → CFILE_DAT::CacheReplace`, originada de `GuEmu_libgu_to_gl`. Essa falha não ocorreu no fluxo mínimo até a confirmação de Ramza e sua causa ainda não foi isolada. Não a atribuir ao call site `0x2af6c4` sem nova evidência.

A issue [#725](https://github.com/c1c3ru/fft_craft/issues/725) permanece aberta até a primeira batalha e a primeira interação. A validação não gravou manualmente um save.


## Continuação da validação — regressão visual após Ramza

Em 14/12/2026, o build diagnóstico com os quatro call sites adicionais foi instalado no mesmo Xiaomi e o fluxo foi repetido. A tela azul não voltou antes da confirmação do nome, mas confirmar “Ramza” leva a um formulário de criação visivelmente ilegível: o texto “Digite sua data de nas…” fica sobreposto/cortado, o campo superior aparece vazio e os símbolos do campo inferior não são legíveis. A tela de prólogo também ficou preta sem legenda numa captura após recusar o tutorial; ao usar SKIP, a confirmação de Ramza voltou a exibir texto legível.

- O OBB instalado no Xiaomi tem SHA-256 `ca56bc16ab20f0f395bf1bdb7651b0073698090d395ac76687dc1aabcca370e3`, igual ao OBB local `obb-data/main.202000...obb`. Isso identifica a imagem usada nesta reprodução, mas não resolve a divergência já documentada com o OBB embutido no ZIP.
- Extraímos `base/g2d.dat` das duas imagens FAT32 para comparar diretamente: ambos têm 22.024.016 bytes e SHA-256 `1a084eaa42df9ce457bcd859009ad57be9d79983aedd0b0b4dc3c2c6dfb55c78`. A divergência global entre os OBBs não altera este arquivo; a hipótese de que o formulário lê um `g2d.dat` diferente foi refutada.
- APK diagnóstico (inclui hooks de observação em CacheReplace e nos quatro call sites ausentes): SHA-256 `7d8b1c7dc6ee2e34856e8dc4f2ecf91bc6c01fe6274d1f5ff9d7b6dc269d9b3c`.
- Execução: PID 21081; registros observados para `caller=2bc240 index=148 record=133`, `caller=2b6a28 index=147 record=132` e `caller=2af6c8 index=160 record=160`, todos com `capacity=4195328 result=4194348`.
- A execução confirma que a tela azul anterior não aparece até o formulário, mas **refuta** que a transição até a confirmação de Ramza seja suficiente para considerar o início visualmente validado. O formulário permanece pendente e a primeira batalha não foi alcançada.
- Capturas de trabalho: `/tmp/fft-newgame-all4/screen5.png` (prólogo sem texto) e `/tmp/fft-newgame-all4/screen7.png` (formulário ilegível). A captura do título mostra ainda um bloco branco/vermelho deformado no canto superior direito; sua função/origem não foi identificada.

A causa do formulário não está confirmada. Os registros acima não mostram qual recurso/índice alimenta cada elemento da tela, portanto não atribuir a falha a um call site específico ainda. Próxima validação: rastrear os loads acionados ao abrir o formulário e correlacionar os índices/records com os consumidores gráficos e de texto; não alterar o mapeamento sem essa evidência. #725 deve permanecer aberta.

```text
Alvo: #725 — telas de abertura e criação de New Game no Xiaomi
Tentativa: 3/3 para a hipótese de que os call sites faltantes corrigiriam toda a falha visual
Evidência: APK diagnóstico SHA-256 7d8b1c7d…269d9b3c; fluxo chega à confirmação de Ramza, mas a captura seguinte mostra texto/campos corrompidos; prólogo capturado sem legenda
Hipótese da falha: há um defeito visual adicional em outro carregamento/consumidor, ainda sem índice correlacionado
Mudança proposta: nenhuma até mapear o carregamento do formulário e identificar qual recurso alimenta texto, campos e bloco do canto superior direito
Validação seguinte: instrumentar a entrada do formulário, identificar índice/record e comparar com a referência original
Status: tela azul ausente até o formulário; falha visual posterior confirmada; causa pendente
```

## Reflexão verificável

```text
Alvo: #725 — iniciar New Game no Xiaomi
Tentativa: 2/3
Evidência: com apenas o call site 0x2af6c4 incluído, APK SHA-256 992061ff…e02a8af chegou à confirmação do nome Ramza; sem esse call site, a execução diagnóstica permanecia em tela azul após recusar o tutorial
Hipótese da falha: o fluxo usava o decodificador legado num consumidor de g2d.dat que não estava integrado
Mudança proposta: incluir 0x2af6c4 na lista restrita do adaptador e manter todos os demais fallbacks
Validação seguinte: alcançar a primeira batalha, verificar toque e monitorar separadamente CacheReplace
Status: confirmado até confirmação do nome; batalha e SIGSEGV separado pendentes
```
