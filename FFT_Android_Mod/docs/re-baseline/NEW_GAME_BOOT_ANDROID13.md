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
