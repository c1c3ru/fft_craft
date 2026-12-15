# Android 13 — truncamento de g2d.dat no logo e no modo principal

## Entrega ao Dot — trabalhar sem celular

Usar a branch `re/719-android-dat-menu` baseada em `9122abea`. Não usar ADB. Prioridade para [#721](https://github.com/c1c3ru/fft_craft/issues/721), seguida de [#722](https://github.com/c1c3ru/fft_craft/issues/722) e [#720](https://github.com/c1c3ru/fft_craft/issues/720). A confirmação visual da correção de Options fica para quando o aparelho voltar.

### Resultados no Xiaomi M2101K7BI, Android 13

- A build de teste ARM32 usa o decoder C do PR #719 sem depurador. As entradas 3–5 do logo chegaram a 460.844, 1.843.244 e 1.843.244 bytes. No PID 5524, a entrada 145 descomprimiu 131.072 bytes, mas o carregador de imagem devolveu -1. Corrigir o tamanho do fluxo não resolve diferenças de catálogo entre versões.
- Na build intermediária `4dc28cc17996c69e3da14e4732b38b38fcd4681093d29e2ac083d4b24660ab92`, os PIDs 8840 e 9280 chegaram ao menu após duas partidas a frio e toque para pular a abertura. No log FFT_DAT, 145 → 130 e 148 → 133 produziram 4.194.348 bytes cada, com capacidade observada de 4.195.328. LoadBegin devolveu 0 para 130.
- No PID 8840, o primeiro toque em Options selecionou o item e o segundo abriu a tela. Havia controles fora de posição e recortes de textos sobrepostos. A build posterior inclui a hipótese +3 em Settings_Init. O último teste foi interrompido a pedido do usuário. Não há confirmação de instalação ou de resultado visual dessa revisão. Não foram validados partida, áudio, saves ou outras telas.
- Uma abertura após reinstalação (PID 8557) falhou em StorageManager.getMountedObbPath antes de Decode. Aberturas posteriores funcionaram. Não atribuir a falha ao decoder. Ver #722.
- Uma build anterior não inicializou porque a distância entre bibliotecas excedeu o alcance do adaptador ARM. A build atual usa a reserva recursiva do linker Android via `dat_loader.c`, API 29+. A amostra no Android 13 não garante funcionamento em outros aparelhos.

### Limites de integração

`scripts/build-dat-test.sh` monta uma cópia separada ARM32, confere o hash da biblioteca original e carrega o adaptador pelo mecanismo de teste T33. O APK padrão continua inalterado. Em `dat_android.c` só entram no decoder novo chamadas selecionadas com destino igual à base alinhada de m_WorkMem. A capacidade vem do campo em KiB do objeto. Uma leitura independente de g2d.dat usa tamanho do arquivo, tabela, offsets e contagem de bytes lida. Os guardas de tamanho e contagem são específicos para a referência e não autenticam o arquivo. Outras famílias de destino, arquivos e autosave continuam no código legado. Não ampliar cobertura sem provar os contratos.

### #722 — caminho do OBB no Android 13

O callback da Activity fazia `getMountedObbPath` sem proteção e publicava
o resultado em `StorageUtil`, mesmo se nulo. O setter também ativava a
flag de OBB usada pelas rotas nativas. A falha observada aconteceu antes
de Decode. O PID 8557 não demonstra a causa do estado intermitente nem
prova que reinstalar é condição suficiente.

O OBB principal passa por um controlador no looper principal. A Activity
continua pedindo a montagem uma vez em `mountObbAll`. A montagem aceita pode
aguardar até 15 s por callback. Se já estiver montado, ou o callback retornar
`MOUNTED` / `ERROR_ALREADY_MOUNTED`, o controlador resolve o caminho. São
até cinco consultas (a primeira imediatamente, as demais com intervalo de
250 ms), sem remontar, para caminho nulo/inválido ou exceção de consulta.
A recusa de permissão é terminal. OBB ausente, montagem recusada, demais
estados definitivos, timeout do callback e esgotamento da consulta seguem o
fluxo existente de erro; `FFT_OBB` registra o estado sem gravar o caminho.
Callbacks de outro arquivo e notificações duplicadas não publicam nada.
Referência: [StorageManager](https://developer.android.com/reference/android/os/storage/StorageManager)
e [OnObbStateChangeListener](https://developer.android.com/reference/android/os/storage/OnObbStateChangeListener).

Somente o callback de caminho válido atualiza `StorageUtil` uma vez.
O caminho e a flag são visíveis entre threads; o setter grava primeiro o
caminho e depois a flag. `onDestroy` cancela as tarefas; uma Activity
encerrando ignora callbacks tardios. Retomar não inicia outra montagem.
O controlador não chama `GL2JNILib.init` nem altera o renderizador, o
fluxo de patch OBB inativo, o decoder, saves ou certificados.

**Verificação local:** 11 cenários em JVM com dublês Android, comparação
do Smali regenerado e montagem do DEX completo em API 14. Os testes
cobrem sucesso único, OBB já montado, NPE/retorno nulo, arquivo ausente,
erros definitivos, timeout, cancelamento e esgotamento. Sem ADB ou
instalação. Reprodutível a partir de `FFT_Android_Mod`:

```sh
scripts/check-obb-mount.sh --host
# As variáveis e hashes da cadeia DEX estão em .github/workflows/obb-mount-host.yml.
scripts/check-obb-mount.sh --check-smali
scripts/check-obb-mount.sh --assemble
```

**Aceite no Xiaomi:** instalar sobre a versão de teste existente sem apagar
os saves, fazer duas aberturas a frio e retomar durante a montagem. Verificar
um único `FFT_OBB: OBB path ready`, menu acessível e ausência da NPE. Se o
OBB estiver indisponível, verificar erro terminal sem caminho publicado nem
ciclo de remontagem. A issue fica aberta até essa validação.

### Comparação estática dos catálogos

A biblioteca ARMv7 da versão 202000 usada para comparação local tem SHA-256 `67029c994d671c2ad573754f069c6bc8720344710eb61460b8d19a7877b30387`. Os endereços abaixo são as chamadas, enquanto `dat_menu.h` identifica o retorno ARM (chamada + 4). Não deslocar toda a tabela.

| Chamada 1002 | Chamada 202000 | Índices 1002 → 202000 | Evidência |
|---|---|---|---|
| 0x2b5f7c | 0x33e0ac | 142,145,146 → 127,130,131 | 145 → 130 no aparelho |
| 0x2bc23c | 0x33e234 | 144,148 → 129,133 | 148 → 133 no aparelho |
| 0x2b6a24 | 0x347cbc | 143,147 → 128,132 | comparação estática |
| 0x2c5958 | 0x34b0d8 | 9,29,30 → 12,32,33 | hipótese para Options |
| 0x2c5a38 | 0x34b188 | 10–28,31–49 → 13–31,34–52 | hipótese para Options |

O Dot deve comparar as regiões de textura e as coordenadas dos controles, verificar a variante de escala e separar Settings_Init das janelas adicionais. Não usar os testes da tabela como comprovação visual. Registrar divergências por chamada e versão. Para #720, distinguir o uso de 149 como fim exclusivo da existência de um consumidor que realmente decodifique 149.

### #721 — Options: seleção, coordenadas e texturas (auditoria local)

Auditados os dois ELF ARM32 pelos SHA-256 fixados no relatório e no script
`docs/re-tools/audit_options_721.py`. O ELF 202000 extraído localmente do APK
2.2.0 do repositório bateu com o SHA registrado acima. O script emula somente
a inicialização A32; as fronteiras de renderização, arquivo e tela são
simuladas. Ele registra as chamadas de seleção e os primeiros quatro campos
dos retângulos no momento do registro, não os pixels na tela.

| Caminho | Seleção 1002 | Seleção 202000 |
|---|---|---|
| Options 1×, principal | 9 + 10–28 | 12 + 13–31 |
| Options 2×, principal | 29 + 31–49 | 32 + 34–52 |
| Options 2×, variante 4″ | 30 + 31–49 | 33 + 34–52 |
| Janela secundária 1× | 70–87 | 73–90 |
| Janela secundária 2× | 88–105 | 91–108 |

O C da branch corresponde ao seletor 202000 nas duas chamadas principais:
`0x2c5958 → 0x34b0d8` e `0x2c5a38 → 0x34b188/0x34b210`.
A comparação de cada índice confirma o +3, inclusive na primeira e na última
posição das faixas. Nas janelas secundárias, o selecionador estático também
difere em +3 (`0x2c75c0 → 0x34cd4c/0x34cddc`), mas o adaptador **continua
identidade** para esse chamador. Isso é uma hipótese separada para correção,
não uma autorização para aplicar +3 globalmente.

**Controles.** Options registra 12 retângulos. Na rota comum (tipo simulado
diferente de 1), os 12 valores-base `(x,y,w,h)` e os comandos de
multiplicação coincidem nas três variantes; ambos pedem a referência 960×640.
O tipo 1 legado é diferente: por exemplo, o primeiro retângulo parte de
`(520,394,256,64)` em vez de `(240,153,128,32)`; não foi verificado se esse
tipo é usado no Xiaomi. Nas secundárias comuns, 4 de 11 retângulos-base
divergem: o slot 1 muda de x=14 para x=12 e os slots 6, 8 e 10 mudam de
x=207 para x=201 (slots base zero). O 202000 ainda percorre os 11 slots
chamando `SetDrawRect` e `SetRect` no laço que contém `0x34cc90`, em um
caminho sem equivalente nessa inicialização 1002. Não tratar a divergência
como simples mudança de textura. A emulação não valida offsets finais de
tela, visibilidade, hitboxes em execução nem retorno por toque.

**Texturas e recortes.** O OBB 202000 verificado contém uma imagem TGA
por registro nos 83 índices distintos selecionados pelas duas versões.
A mesma imagem física do OBB foi comparada por índice antes/depois, não um
OBB 1002 genuíno. Os fundos do 202000 são 480×320 (12), 960×640 (32) e
1136×640 (33). Sem tradução, por exemplo, 29 e 30 apontam a imagens de
70×24 e 93×6 no OBB 202000, não fundos. Há também evidência de recorte
dependente da textura: nos pares `0x2c6738/0x34c014` e
`0x2c67e0/0x34c098`, o render lê a dimensão do sprite do slot `+0x58`
e usa a largura da imagem no argumento do recorte proporcional ao ajuste,
com origem de recorte zero. Esse slot corresponde a 27/48 no seletor
legado e a 30/51 no 202000. No OBB atual, 27/48 medem 70×24/140×48 e
os mapeados 30/51 medem 93×6/186×12. Isso separa uma troca de textura de
um erro de coordenadas; não confirma todos os recortes, os rótulos ou as
UVs finais.

**Testes.** Os 16 traces (2 ELF × 2 telas × 4 perfis simulados)
terminaram; a tabela C conferiu contra os índices capturados. Os 83
registros selecionados tiveram saída idêntica byte a byte à do Python
zlib e rejeitaram capacidade um byte menor, com sentinelas intactas.
A auditoria do decoder também passou em 1.269/1.269 registros do OBB;
9 regressões nativas, 2 testes host de integração e a regressão real do
índice 3 passaram. O teste que exige um APK montado foi pulado. Nenhum
código de produção foi alterado nesta rodada; nenhum APK, OBB, save,
certificado ou asset faz parte do commit.

Para reproduzir localmente em `FFT_Android_Mod` (Python 3.11+, GCC/Clang,
zlib; teste executado com Unicorn 2.1.4 e pyelftools 0.33):

```sh
python3 -B docs/re-tools/audit_options_721.py src/lib/armeabi/libgl2jni.so \
  /caminho/para/libgl2jni-202000.so --obb /caminho/para/referencia.obb
```

**Aceite da #721:** no Xiaomi, testar a build já compilada com +3 no caminho
principal. Anotar escala/tipo, confirmar fundo e rótulos legíveis, ausência de
sobreposição, resposta ao toque e retorno ao menu. Abrir uma janela secundária
separadamente e registrar controles/posições antes de mudar a faixa ou layout.
Nenhum ADB nem teste visual foi rodado nesta auditoria.

### Reprodução sem aparelho

A partir de `FFT_Android_Mod`, Python 3.11+, compilador C e zlib. Para compilar o APK usar o ambiente de `scripts/env.sh` e NDK r28c via `ANDROID_NDK_HOME`. A assinatura é de teste. Nenhum binário precisa ser publicado.

```sh
python3 -B -m unittest discover -s native/decoder/tests -v
python3 -B -m unittest discover -s docs/re-tools -p test_dat_android_apk.py -v
scripts/build-dat-test.sh
# Usar o caminho impresso pelo script.
FFT_DAT_APK=/caminho/FFT_Android_Mod-signed.apk python3 -B -m unittest discover -s docs/re-tools -p test_dat_android_apk.py -v
```

Sem FFT_DAT_APK o teste do pacote é marcado como ausente. Com o OBB de referência materializado localmente, executar também:

```sh
python3 -B native/decoder/tests/audit_obb.py --obb obb-data/main.202000.com.square_enix.android_googleplay.FFT_en2.obb
python3 -B -m unittest discover -s docs/re-tools -p test_logo_g2d_decode.py -v
```

A compilação local da revisão com a hipótese de Options passou nos três testes de integração (ELF, seleção por consumidor e pacote) e nas nove regressões do decoder. Os registros históricos abaixo descrevem etapas anteriores. Os caminhos temporários são locais à sessão original.

## Histórico após o PR #719 — decoder validado isoladamente no Android

A main em `9122abea` incorpora o decoder C de `65da8b4b`. A função `fft_decode_record` recebe extensão legível, tamanho do registro e capacidade restante do destino. Ainda não há ligação entre essa API e o jogo instalado.

- No computador passaram os 9 testes de `native/decoder/tests` e a auditoria do OBB com o SHA-256 registrado abaixo.
- No Xiaomi M2101K7BI, um executável ARMv7 separado compilado com NDK r28c, API 21 e zlib do Android chamou o mesmo código C do PR. O auditor do computador leu o OBB local e enviou cada registro via ADB. Comparou a saída retornada com Python zlib. Nenhum registrador foi alterado.
- As 1.269 entradas de g2d.dat coincidiram byte a byte. Outras 1.269 chamadas com destino um byte menor retornaram FFT_DECODE_SHORT_OUTPUT. As sentinelas permaneceram intactas. Saídas de 145 e 149 com capacidade exata de teste foram 131.072 e 8.388.652 bytes. Os relatórios do aparelho e do computador coincidem.
- Evidência local temporária em `/tmp/fft719.c9XArX/FFT_Android_Mod/` (phone.c, phone.py, phone.json e report.json). SHA-256 do executável de teste `906d2594a1d913e45682c4525ea38010a717831dacec3a4b025be074c8cf57cb`. Executável removido do aparelho após a coleta. APK e OBB instalados preservados.

### Pendência de integração

O teste usou alocações próprias. Confirmar os limites reais de origem (janela ou cache) e destino de cada chamada no app antes de ligar o decoder. Para 145 verificar o candidato `0x2b5f7c` e o objeto CWORK_MEM. O uso de 149 como limite exclusivo em `0x2bc204` não comprova que essa entrada seja decodificada. Registrar separadamente o consumidor de 149 se observado. Faltam build Android integrada, boot sem intervenção e validação do menu.

## Escopo original do Dot — correção central em CCOMP_Z_DEC::Decode

**Objetivo** — corrigir o desconto duplicado do cabeçalho no caminho comum de descompressão e integrar a mudança à build de teste. Todas as entradas com o mesmo contrato devem passar pela mesma implementação, sem exceções por índice, arquivo ou tela.

Trabalhar localmente em worktree independente de `origin/main`. Preservar os artefatos de referência (ELF, APK e OBB) e os certificados. Gerar a build corrigida em caminho separado. Deixar a validação por ADB para o Codex. Não publicar mudanças.

### Padrão confirmado em g2d.dat

Para um registro comprimido de tamanho total `N` incluindo o cabeçalho, `0xb6244` calcula o limite `N - 16` e `0xb6264` inicia o cursor no deslocamento 16. O intervalo atual `[16, N-16)` disponibiliza `N - 32` bytes quando `N >= 32`. O intervalo candidato `[16, N)` disponibiliza `N - 16`. A diferença é de 16 bytes.

| Evidência | Resultado | Limite da conclusão |
|---|---|---|
| OBB local, zlib no computador | 1.269 de 1.269 fluxos incompletos no intervalo atual. Todos terminaram no intervalo candidato, sem sobra e com o tamanho declarado. | Vale para este arquivo e hash. Outros formatos e chamadores exigem verificação. |
| Celular, entradas 3–5 | Com ajuste temporário, as três imagens carregaram e o jogo chegou ao modo 1. | O ajuste valeu apenas para essas chamadas. |
| Celular, entrada 145, PID 19912 | Sem ajuste em 145, o registro de 22.511 bytes forneceu 22.479 bytes. A saída parou em 129.249 de 131.072 com `Z_BUF_ERROR`. | Falta comprovar a capacidade do destino e testar o intervalo candidato nessa entrada no aparelho. |
| Entrada 149, somente no computador | Saída de 8.388.652 bytes, acima dos 4.195.328 bytes nominais do buffer do logo. | O consumidor e a alocação real de 149 seguem desconhecidos. |

### Implementação

- Usar uma única convenção no descompressor. Quando `N` inclui o cabeçalho, validar que o registro contém pelo menos 16 bytes e cabe na origem disponível. Começar no deslocamento 16 e limitar cada leitura a `N - cursor`. Descontar o cabeçalho uma única vez.
- Se um chamador já fornece o tamanho útil, normalizar esse contrato na fronteira após conferir o ponteiro e a extensão disponível. Não somar 16 indiscriminadamente. Preservar a ABI e o comportamento dos caminhos sem compressão.
- Limitar a saída pela capacidade real restante da alocação. O tamanho declarado no arquivo e o espaço de um bloco zlib não comprovam essa capacidade. Propagar erros de truncamento, falta de progresso e destino insuficiente. Exigir fim de fluxo para declarar sucesso.

### Entrega e critérios de aceite

1. Partir da seção 619 de `docs/REVERSE_ENGINEERING_NOTES.md` (PRs #717 e #718). Rastrear `CFILE_DAT::Decode` em `0xb6e70`, a chamada em `0xb6ec4` e os demais chamadores de `CCOMP_Z_DEC::Decode`. Registrar por endereço a origem de `N`, inclusão do cabeçalho, eventual preenchimento e extensão realmente disponível.
2. Para 145 e 149, identificar quem escolhe o índice, quem aloca o destino, o deslocamento dentro da alocação e quantos bytes restam para a escrita. Distinguir capacidade total de espaço por bloco do zlib. Se faltar prova, indicar o ponto de observação, registrador ou campo para a próxima coleta.
3. Executar a implementação corrigida sobre os 1.269 registros do OBB de referência em teste local com destinos dimensionados. Comparar os bytes de saída com zlib independente usando o auditor da seção 619. Registrar contagens, divergências e os resultados de 3–5, 145 e 149. Separar essa execução da simulação em Python e da validação no aparelho.
4. Incluir regressão que reproduza o truncamento anterior e passe com a correção. Testar cabeçalho incompleto, fluxo truncado, preenchimento, cópia sem compressão, destino exato e destino um byte menor. Verificar que nenhuma escrita ultrapassa o destino e que entradas inválidas continuam falhando.
5. Entregar código, testes, comandos reproduzíveis, caminho e SHA-256 da build corrigida. Listar os chamadores verificados e as lacunas restantes. Se faltar prova de capacidade em algum caminho, identificar o bloqueio e manter esse caminho fora da validação no aparelho até resolvê-lo.

**Validação posterior pelo Codex no celular** — iniciar a build sem ajustes de registradores, verificar a passagem pelo logo e pela entrada 145, observar a entrada 149 se alcançada e registrar se o menu principal aparece e responde ao toque. Distinguir esse resultado dos testes locais.

## Histórico de validação

## Evidência de 14/12/2026

Xiaomi M2101K7BI, Android API 33, ABI armeabi, APK modificado versionCode 1002. A cópia de diagnóstico habilitou depuração e aguardou 5 s após GL2JNILib.init. Observação por LLDB do NDK 28.2, servidor aarch64 no contexto do app. Endereços abaixo relativos ao ELF.

- SHA-256 de libgl2jni.so no APK de diagnóstico e na build anterior `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`
- SHA-256 do OBB 202000 no aparelho e local `ca56bc16ab20f0f395bf1bdb7651b0073698090d395ac76687dc1aabcca370e3`

| PID | Base | PC observado | Evidência |
|---|---|---|---|
| 27181 | 0xdad45000 | 0xdaff699c | Antes de mvn em +0x2b199c, r0=0xffffffff e [r8]=3. r8 aponta para m_iMode (+0x19db20c). |
| 27639 | 0xdaa0e000 | 0xdacc39e0 | Em Logo_FrameMove +0x2b59e0 antes de mvneq, r0=1, CPSR=0x608b0010 (Z=1). |
| 27639 | 0xdaa0e000 | 0xdacbf950 | Na mesma GLThread, após o BL de Logo_FrameMove, r0=0xffffffff em +0x2b1950. |

O ELF mostra BL Sync em 0x2b59cc, comparação com 1 em 0x2b59d8 e conversão em -1 em 0x2b59e0. O dispatcher testa -1 em 0x2b1868 e desvia para 0x2b199c antes do BL exit em 0x2b19a0. Na execução 27639, LLDB notificou SIGSEGV em outra thread depois de observar -1. A causa do sinal e a condição que produziu 1 seguem pendentes. Nenhuma prova de falha do OBB ou de equivalência com o APK comercial.

Logs locais temporários em /tmp/fft-test-HmFBUh/ (debug64.log, logo.log, logo-android.log). A build anterior foi reinstalada após o teste.

## Diagnóstico da entrada 3 de base/g2d.dat

Em Logo_Init, 0x2b590c lê -904 e 0x2b5918 soma PC=0x2b5920, passando 0x2b5598 (A32) a Register. Essa rotina devolve 1 se Decode devolver -1 ou se LoadBegin devolver valor diferente de zero. Evidência em execuções separadas da build de diagnóstico, com endereços relativos ao ELF:

| PID | Observação |
|---|---|
| 6796 | 0x2b5658, r4=3, r0=-1 após Decode. Próxima parada em 0x2b5668, antes de Unload e retorno 1, sem atingir 0x2b5624. |
| 6933 | 0xb6ec4, caminho /mnt/obb/obb:8/base/g2d.dat, índice 3, tamanho 518. inflateInit_ devolveu 0. |
| 7347 | 0xb62fc, r0=-5 (Z_BUF_ERROR), r5=r7=502, avail_in=0, total_in=486, total_out=460827. |

Em 0xb6244 o limite é tamanho menos 16. Em 0xb6264 o cursor também começa em 16. Para este bloco, sobram 486 bytes de entrada. A reprodução local com zlib e o OBB fixado confirma fluxo incompleto. O teste encontra os mesmos 24 bytes iniciais no deslocamento físico 215187456, sem validar a cadeia FAT inteira.

### Experimento com intervenção

PID 8307, após conferir o PC, o limite e os 24 bytes iniciais, LLDB mudou r7 de 502 para 518 em 0xb624c somente nessa chamada. Assim ficaram disponíveis 502 bytes após o cabeçalho. Em 0x2b5658 r0=460844, exatamente o tamanho declarado. Em 0x2b5624 LoadBegin devolveu 0, ainda no índice 3. Depois do detach houve EXIT_SELF 255. O motivo dessa saída posterior permanece desconhecido. Build anterior restaurada e servidor LLDB removido. Nenhum patch permanente.

Logs temporários em /tmp/fft-test-HmFBUh/ (worker.log, decode.log, zerror.log e control.log). Executar em FFT_Android_Mod com Python 3.11 ou posterior:

```sh
python3 -B -m unittest discover -s docs/re-tools -p test_logo_g2d_decode.py -v
```

## Depois do PR #717 (origin/main 8e28e590)

Os dois blocos Python da seção 619 passaram em 6 testes ARM com dependências simuladas e 4 testes sintéticos do auditor. Executei o auditor com o OBB local fixado acima. Para ampliar a leitura, usei uma cópia temporária do auditor, trocando a leitura de 6 registros por count registros e reservando a classificação retina aos índices 3–5.

Com o limite de saída do auditor de 4.195.328 bytes, 1.268 registros terminaram apenas no intervalo [16,N). O índice 149 excedeu o teto do auditor. Repeti localmente com teto de 9 MiB exclusivamente no Python. Os 1.269 registros de g2d.dat ficaram incompletos em [16,N-16) e terminaram em [16,N), sem sobra e com tamanho declarado. O índice 149 produziu 8.388.652 bytes. O teto do teste não demonstra capacidade disponível no aparelho.

### Intervenção no celular, sem patch persistente

LLDB ajustou r7 em 0xb624c para N após conferir índice, caminho, tamanho, ponteiro e tamanho declarado. Apenas entradas 3, 4 e 5 de base/g2d.dat. Em 0x2b5658 os retornos foram 460844, 1843244 e 1843244. Em 0x2b5624 os três retornos foram zero. PID 13485 alcançou 0x2b5684 (ramo de sucesso), exibiu o logo HI CORP e depois saiu com 255.

- PID 14261, modo 1, parada em 0xb62fc com r0=-5 e r5=r7=0x57df. Depois 0x2b199c com r0=-1.
- PID 14392, modo 1, filtro N=0x57ef em 0xb6ec4 identificou base/g2d.dat, índice 145. Depois 0x2b199c com r0=-1. São execuções distintas. Localmente esse registro produziu 129249 bytes incompletos e 131072 com o limite integral.
- Logs em /tmp/fft-test-HmFBUh/{retina,post,postfile}.log. Servidor removido e build anterior restaurada.

## Confirmação da entrada 145 após o PR #718

O PR #718 (main 6cca5041) acrescentou as hipóteses H1–H6 à seção 619. A análise de capacidade do índice 149 continua pendente.

No PID 19912, base 0xddf8a000, repetimos o ajuste temporário apenas nos índices 3–5. Sem intervenção na entrada 145, LLDB registrou no mesmo processo e em ordem:

1. Em 0xb6ec4, modo 1, base/g2d.dat, índice 145, N=22511, origem 0xe008c080, destino 0xdbb017c0, tamanho declarado 131072.
2. Na mesma thread em 0xb62fc, mesmas origem e destino, r0=-5, r5=r7=22495, avail_in=0, total_in=22479, total_out=129249. Os totais coincidem com o ensaio local truncado.
3. Em outra thread em 0x2b199c, modo 1, r0=-1. A ordem observada não prova por si só o repasse do erro entre as threads.

Log temporário em /tmp/fft-test-HmFBUh/same145.log. Servidor removido e build anterior restaurada. Próxima coleta deve identificar o chamador e a alocação efetiva do destino de 145. Não usar o tamanho declarado como prova de capacidade.

## Resolução da #736: nenhum consumidor demonstrado para a entrada 149 (15/12/2026)

Ferramenta `docs/re-tools/b01_g2d_index149_736.py` (16 testes em
`test_b01_g2d_index149_736.py`, artefato
`docs/re-results/B01_G2D_INDEX149_736.json`) repetiu a metodologia de #489
(varredura por endereço, não inferência de ferramenta) sobre os chamadores
conhecidos do dispatcher de decode (`0xb6e70`, a dupla
`GetBuffer`/`GetSize` por trás de `CFILE_DAT::Decode`) e sobre as duas
aparições do literal `149` já apontadas por `REVERSE_ENGINEERING_NOTES.md`
(seção "Entrada 149") como não comprovadas:

- **14 chamadores diretos** (`BL`, não indireto) do dispatcher, achados por
  varredura exaustiva de `.text` — mesma contagem da investigação anterior,
  reconfirmada de forma independente e reproduzível.
- **Nenhum** dos 14 passa o índice (`r1`) como imediato no próprio site da
  chamada — todos usam um registrador (`r4`/`r7`/`r8`). Dois (`0x2afee8`,
  `0x2aff78`) ficam dentro de `GuEmu_libgu_to_gl` (emulação PSP GU→GL) e têm
  destino vindo de `CEGL2_TEX_HYBRID::RAW_GetBuf()` — família de textura, não
  o buffer do logo; isso também corrige a suspeita anterior de que o nome
  `sceGuTexImage` do Ghidra fosse necessariamente um falso positivo por
  assinatura (os nomes `PSX_ccos`/`PSX_csqrt` seguem implausíveis — PSX, não
  PSP — mas `sceGuTexImage` é um nome plausível de SDK PSP exatamente neste
  contexto de emulação GU, mesmo sem renomear nada aqui).
- Em **um** dos 14 (`0x2bc23c`), o registrador (`r8`) resolve uma camada
  atrás até um par de literais selecionados por tier
  (`movne r8,#0x94` / `moveq r8,#0x90`) — **148 ou 144, nunca 149**. Refuta
  com evidência, não só narrativa, o candidato mais específico de #720/#736.
- As duas aparições do literal `149` perto dessa máquina são confirmadas,
  de forma independente, como pistas falsas: `0x2bc204`/`0x2bc1fc` é o fim
  **exclusivo** de `CFILE_DAT::Load` (`149` ou `145`, por tier), emparelhado
  com o índice realmente decodificado (`148`/`144`) — um fencepost, não um
  alvo de decode; `0x2bd004` passa `149` para `iOS_getV2Icon`
  (`0x2b7ccc`), uma função de 24 bytes que é só uma busca em tabela
  (`ldr`+`add`+`ldr`+`bx lr`, sem nenhuma chamada) e nunca alcança o
  dispatcher de decode.

**Conclusão, conforme o critério de aceite de #736:** nenhum consumidor da
entrada 149 é demonstrado no inventário atual. Os 11 chamadores restantes
não tiveram seu registrador de índice resolvido além de uma camada (contadores
de laço ou índices derivados de comandos GU, não constantes) e chamadas
indiretas/por vtable ficam fora do alcance de uma varredura de `BL` direto —
lacunas explícitas, não inventadas, na mesma linha do resto de B01. Isso não
muda a capacidade nominal de 4.195.328 bytes do buffer do logo nem o fato de
que os 8.388.652 bytes da entrada 149 (medidos só no host) excedem essa
capacidade em 4.193.324 bytes — qualquer consumidor real, se existir, usa
outra família de destino.

## Validação visual da #721 em 14/12/2026 — Options do menu principal

Xiaomi M2101K7BI, Android 13, 2400 × 1080 em paisagem. APK já instalado, SHA-256 `c8861bd6b97566151b4bd8e4421e970b90751f699cf7815e6d6b5bec8ca47be7`. Nenhuma instalação ou compilação nesta validação. Inicialização a frio, PID 365 preservado até o retorno ao menu.

- Após pular a introdução, dois toques em Options abriram a tela. O log mostrou a variante 2× principal com 29 → 32 e 31–49 → 34–52. Todos os 20 registros foram lidos com retorno positivo. O tipo numérico do dispositivo no motor não foi medido.
- Fundo, BGM, SE, Handedness, Vibration e Back legíveis, sem os recortes e sobreposições observados no PID 8840. Arraste de BGM de (1850,295) a (1700,295) moveu o indicador. O arraste de volta a (1860,295) restaurou o máximo. Comparação das capturas antes e depois da restauração com ImageMagick AE igual a zero. Não houve medição de áudio.
- Toque em Back em (518,996) retornou ao menu principal com Options selecionado. A janela separada SettingsWnd não aparece neste fluxo e não foi validada. Não foi iniciada partida.
- Evidências locais em `build/validation-721-365/` (menu.png, options.png, bgm.png, restored.png, back.png, fft-dat.log e SHA256SUMS). Sem anexos publicados.
