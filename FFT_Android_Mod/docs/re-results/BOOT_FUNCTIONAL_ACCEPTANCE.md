# Matriz de estabilidade funcional — boot e primeira batalha

Data da consolidação: 2026-12-20. Referências: #704 (R03), #702 (R01) e #703 (R02).

## Evidências de aceites anteriores

Os registros abaixo consolidam testes já executados e reportados pelo mantenedor. Não constituem uma nova execução em dispositivo nem uma verificação independente da implementação.

| Fluxo observado | Resultado reportado | Registro |
|---|---|---|
| New Game, abertura, telas intermediárias e chegada à primeira batalha | Sem falhas | [#725](https://github.com/c1c3ru/fft_craft/issues/725#issuecomment-7875346889) |
| Controles touchscreen (cinco testes) | Aprovados | [#703](https://github.com/c1c3ru/fft_craft/issues/703#issuecomment-7875258171) |
| Configurações, restauração do controle e retorno à partida | Aprovados | [#726](https://github.com/c1c3ru/fft_craft/issues/726#issuecomment-7875399876) |
| Áudio e animações (cinco testes) | Aprovados | [#727](https://github.com/c1c3ru/fft_craft/issues/727#issuecomment-7875410652) |
| Salvamento e recarga em slot livre (cinco testes) | Aprovados | [#728](https://github.com/c1c3ru/fft_craft/issues/728#issuecomment-7875425318) |
| Aceite funcional de áudio, limitado ao fluxo observado | Aprovado com limitação explícita | [#702](https://github.com/c1c3ru/fft_craft/issues/702#issuecomment-7875216659) |
| Sessão posterior de estabilidade | 8m12s, sem crash reportado; guarda não acionada | [#738](https://github.com/c1c3ru/fft_craft/issues/738#issuecomment-7885643204) |

Identificação registrada junto à #725: Xiaomi M2101K7BI, Android 13, versão 1.0.0 (versionCode 1002), SHA-256 do APK `9234b895a1051481508c96ded3500e8b9f50a398f7aec37e8858fa98b38f7ae8` ([registro ADB](https://github.com/c1c3ru/fft_craft/issues/725#issuecomment-7875326367)). O hash do OBB não foi coletado. A sessão posterior da #738 não comprova identidade de APK/OBB com a sessão da #725.

## Limites e encaminhamento

- A matriz dá suporte ao aceite funcional do caminho normal já observado; não comprova toda a implementação, equivalência semântica, caminhos de erro ou todas as versões/dispositivos.
- Os aceites das #702 e #703 são funcionais e não substituem automaticamente os critérios técnicos do rastreador R01/R02. Seus estados e critérios permanecem inalterados nesta consolidação.
- Em 2026-12-21 o mantenedor confirmou expressamente o aceite funcional restrito (New Game até a primeira batalha) e autorizou o encerramento da [#704](https://github.com/c1c3ru/fft_craft/issues/704), sem exigir reconstrução do boot existente. O PR #860 foi incorporado em `d482ddc95b081bdd516c50a68fe511f5806606f1` com 6/6 workflows do PR aprovados. R03 continua em andamento no rastreador técnico, com critérios e dependências integrais inalterados. O encerramento da issue não demonstra equivalência ou caminhos de falha/recuperação.
- #732/#722: recuperação e ciclo de instalação/boot frio/retomada não abrangidos. #743: validação visual específica pendente. #710: corrupção e recuperação de salvamentos não comprovadas no aparelho. #709 e #720: matriz comparativa e integração ainda não completamente demonstradas.
- Priorizar regressão e estabilidade do caminho funcional existente. Não modificar o fluxo que já passou pelos testes apenas para atingir cobertura numérica.

Nenhum certificado novo, código do jogo ou APK/OBB é produzido por esta documentação.
