# Android 13 — estado reproduzível até Novo Jogo

## Resultado

No Xiaomi M2101K7BI (Android 13, 2400 × 1080, paisagem), o APK ARM32 adaptado ao OBB 202000 inicia, passa pelo logo e pela abertura, e exibe o menu principal com **New Game** visível. O menu Options também foi aberto, recebeu toque e voltou ao menu em uma validação anterior registrada em [`LOGO_BOOT_ANDROID13.md`](LOGO_BOOT_ANDROID13.md).

O fluxo ainda **não chega à primeira batalha**: ao selecionar New Game e avançar/pular a abertura da partida, o processo sofre SIGSEGV na GLThread. Portanto, a evidência confirma o boot até o menu e localiza a falha depois da seleção; não confirma uma partida jogável.

## Build e caminho de inicialização

- Código integrado do APK de teste: commit `6a9162ba` (decoder DAT, adapter ARM32 e loader isolado), mais o ajuste de Options já descrito em `LOGO_BOOT_ANDROID13.md`.
- Script reproduzível: [`scripts/build-dat-test.sh`](../../scripts/build-dat-test.sh). Ele cria uma cópia separada do projeto, confere o hash da biblioteca original e compila um APK assinado com chave de teste. Não substitui o APK de referência.
- Biblioteca original usada como base: SHA-256 `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`.
- OBB de referência: SHA-256 `ca56bc16ab20f0f395bf1bdb7651b0073698090d395ac76687dc1aabcca370e3`.
- APK observado no aparelho: SHA-256 `c8861bd6b97566151b4bd8e4421e970b90751f699cf7815e6d6b5bec8ca47be7`.

O código de teste chama o decoder C integrado para os consumidores identificados de `g2d.dat`, adaptando índices entre as variantes 1002 e 202000. O loader auxiliar reserva a biblioteca de teste perto do ELF para respeitar o alcance do adaptador ARM. A compilação isolada usa API mínima 29 para esse mecanismo do linker. Esses componentes tornam possível atravessar as telas de inicialização nessa combinação específica de APK, OBB e aparelho; não demonstram compatibilidade geral nem corrigem o crash de New Game.

## Falha após selecionar New Game

Na execução que motivou esta nota, a abertura chegou ao menu. Após selecionar New Game e avançar/pular a sequência inicial, o processo encerrou com SIGSEGV, endereço de falha `0xdeadcab1`, na GLThread. A pilha nativa apontou para `Main_FrameRender → GuEmu_libgu_to_gl → CFILE_DAT::CacheReplace → operator new[]`. Isso delimita o próximo diagnóstico ao fluxo de carregamento/substituição de cache durante a abertura da partida; ainda não identifica a causa raiz.

Issue de validação e acompanhamento: [#725](https://github.com/c1c3ru/fft_craft/issues/725). Preservar como pendente até alcançar a primeira batalha e confirmar interação real. Não tratar o boot ao menu como aceite de New Game.

## Reprodução local

Com os artefatos de referência materializados localmente, NDK r28c e o ambiente configurado por `scripts/env.sh`:

```sh
scripts/build-dat-test.sh
# Instalar o APK impresso pelo script no Xiaomi e repetir o fluxo New Game.
```

Os binários de referência, OBB, APK assinado e capturas/logs do aparelho não são incluídos nesta documentação. A execução no aparelho é evidência de runtime para esta configuração; testes unitários do decoder e de integração do pacote, documentados em `LOGO_BOOT_ANDROID13.md`, não substituem essa validação.

## Reflexão verificável

```text
Alvo: #725 — New Game, abertura e primeira batalha
Tentativa: 1/3
Evidência: APK SHA-256 c8861bd6…47be7 no Xiaomi M2101K7BI; menu New Game exibido; ao avançar/pular, SIGSEGV em 0xdeadcab1 na GLThread, com pilha em CFILE_DAT::CacheReplace/operator new[]
Hipótese da falha: a substituição do cache recebe estado, tamanho ou capacidade inválidos neste fluxo; ainda não comprovado
Mudança proposta: rastrear argumentos e limites de CacheReplace até o consumidor de New Game e comparar com o ELF/OBB de referência
Validação seguinte: repetir com logging de ponteiro/tamanho/capacidade e demonstrar a primeira batalha sem SIGSEGV
Status: pendente
```
