# C02: falha e recuperação na montagem do OBB

Recorte de #706: contrato do controlador Android antes do game loop.
Não altera o fluxo normal de jogo, o OBB real, os saves ou o APK.
Os 15 cenários exercitam o controlador Java real com serviços
Android simulados e um arquivo temporário vazio.

| Situação | Resultado esperado, verificado no host |
| --- | --- |
| Arquivo ausente ou serviço indisponível | Um erro; sem iniciar consulta de caminho. |
| Montagem aceita, mas sem callback | Um erro ao atingir 15 s simulados; callback atrasado não publica caminho. |
| Callback de montagem, caminho temporariamente indisponível | Até cinco consultas, espaçadas em 250 ms simulados; sucesso na quinta ainda é aceito, sem remontar. |
| Erro definitivo enquanto aguarda o próximo caminho | Cancela a consulta pendente e publica um único erro; nem retry já capturado nem callback atrasado reativam a montagem. |
| Agendador não aceita a espera inicial ou o retry | Erro imediato apropriado à fase, sem trabalho pendente. |
| Activity anterior expirou e uma nova abre com OBB já montado | A nova consulta e publica o caminho uma vez. Eventos atrasados da antiga não alteram a sessão nova. |
| Activity encerrada ou controlador cancelado | Não publica sucesso ou falha depois do encerramento. |

O teste de recuperação representa o estado informado pelo sistema no
início de uma nova Activity; não força o Android a montar, desmontar ou
reabrir nada. Não se deve provocar esse cenário na instalação usada
para jogar ou modificar o save para tentar reproduzi-lo.

A evidência é regressão no host, não aceite em Xiaomi para o item #732
associado à #722. Também não comprova recuperação do modo Error nativo
(#738), de leitura DAT (#720) ou de saves. #706 permanece aberta, sem
reescrever o game loop. Na campanha, mantenha a mesma build; se ocorrer
erro naturalmente, anote a tela/ação anterior e se reabrir restabeleceu
o acesso, sem apagar dados.

## Reproduzir

```sh
cd FFT_Android_Mod
scripts/check-obb-mount.sh --host
```

Use JDK 21 (como no workflow) ou a alternativa ECJ documentada nele.
Resultado deste recorte com ECJ 3.39.0 pinado: **15 cenários aprovados**
(11 existentes e quatro novos).
