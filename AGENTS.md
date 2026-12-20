# Instruções para agentes — fft_craft

Estas instruções se aplicam a agentes de programação no repositório inteiro. Respeite instruções mais específicas em diretórios e as decisões explícitas do usuário. O objetivo é avançar na reconstrução com evidências verificáveis, sem confundir progresso estrutural com equivalência semântica.

## Regra permanente de prioridade — estabilidade e antiguidade

- **Estabilidade primeiro.** Priorize defeitos que impedem iniciar, jogar, salvar, carregar ou recuperar a partida; crashes, corrupção/perda de dados, falhas de segurança e regressões críticas têm precedência sobre novas funcionalidades e mudanças exploratórias. Priorize também os caminhos de falha, recuperação e ciclo de vida que ainda não foram exercitados.
- **Antiguidade na fila.** Entre issues abertas de impacto/urgência comparáveis e sem dependências bloqueantes, selecione a mais antiga por data de criação. Antes de avançar, consulte as issues e PRs atuais para evitar duplicação de trabalho. Se a mais antiga estiver bloqueada, registre a evidência do bloqueio, o responsável ou a próxima ação e passe à próxima elegível; reavalie quando o bloqueio for removido.
- **Preserve o que já funciona.** Não substitua componentes estáveis nem faça reimplementações amplas apenas para encerrar backlog. Prefira intervenções pequenas, reversíveis e justificadas por uma falha, risco ou necessidade observável. Não altere unilateralmente o escopo ou o critério de aceite de uma issue; proponha a revisão ao mantenedor quando o objetivo funcional mudar.
- **Teste antes de encerrar.** Reaproveite evidências verificáveis de builds identificadas; rode testes focados e de regressão pertinentes, incluindo inicialização, menus/touch, áudio, batalha, save/load e retomada quando aplicáveis. Agrupe testes em dispositivo físico para reduzir reinstalações, preserve saves e identifique aparelho, versão, hash do APK, cenário e resultado. Diferencie execução do agente, CI e teste reportado pelo mantenedor; nunca marque como aprovado um cenário não exercitado.
- **Fechamento rastreável.** Documente critérios cumpridos, PR/commit, checks e limitações na própria issue; faça merge conforme a política de entrega e feche somente após aceite verificável. Se o mantenedor aceitar explicitamente um escopo funcional limitado, registre a decisão sem atribuir equivalência semântica, cobertura ou certificações não comprovadas. Não encerre incidentes distintos por mera ausência de falha em um teste não relacionado.
- **Coordene com o rastreador.** Mantenha as dependências e o andamento sincronizados com o plano vigente e o `RE_COMPLETION_TRACKER.json` quando a tarefa estiver representada nele; não reordene ou promova estados/certificações automaticamente por um fechamento administrativo.

## Protocolo Reflexion (feedback verificável)

Para cada tarefa ou hipótese:

1. **Delimite o alvo.** Registre issue, função/endereço, artefatos relevantes, critério de aceitação e estado inicial. Não infira sucesso a partir de contagens de instruções ou testes sintéticos.
2. **Consulte evidências existentes.** Verifique código, documentação, checkpoints e logs relevantes antes de executar um experimento. Não repita investigação já validada; distinga resultados confirmados de hipóteses.
3. **Faça a menor alteração testável.** Evite mudanças amplas e simultâneas sem necessidade. Preserve contratos, interfaces e a rastreabilidade ao ELF original.
4. **Valide em camadas.** Execute primeiro testes focados; depois testes de regressão e verificações diferenciais adequadas. Trate CI verde como evidência dos checks executados, não como prova universal de equivalência.
5. **Após falha, produza reflexão curta e acionável**, baseada no feedback real. Inclua:
   - identificador do alvo e tentativa;
   - comando/teste executado e resultado observável;
   - causa provável **como hipótese**, sem afirmá-la como fato;
   - mudança concreta para a próxima tentativa;
   - teste que pode confirmar ou refutar essa hipótese.
6. **Na próxima tentativa, mude a estratégia com motivo explícito.** Não repetir o mesmo patch, prompt ou teste sem nova evidência.
7. **Interrompa cedo ao atingir critérios objetivos.** Limite padrão: **até 3 tentativas por hipótese**; pare também diante de ausência de progresso, falta de ferramenta/artefato ou custo desproporcional. Em bloqueio, descreva evidências e próximo passo em vez de declarar sucesso.
8. **Consolide aprendizados**, sem registrar dados sigilosos. Preserve caminho da evidência/commit/check e status: `confirmado`, `refutado` ou `pendente`. Não promova reflexão não verificada a conhecimento comprovado.

## Engenharia reversa e critérios de evidência

- Diferencie explicitamente **cobertura estrutural**, **contratos semânticos**, **execuções diferenciais** e **implementação equivalente**.
- Para ARM/Thumb, JNI e C/C++, confirme quando aplicável parâmetros, fluxo de controle, layout dos objetos, chamadas externas, acessos/efeitos de memória, flags e retornos.
- Não invente destinos de saltos indiretos, valores de registradores, tamanhos de buffers, terminação NUL ou condições de retorno. Marque lacunas e planeje experimentos para resolvê-las.
- Não substitua evidência real de execução por mocks. Mocks podem testar o harness, mas sua cobertura deve ser apresentada separadamente.
- Não altere baselines, reduza checks, ignore falhas ou marque tarefas como completas apenas para obter CI verde.
- Em qualquer conclusão, informe: **o que foi alterado**, **quais comandos/checks passaram**, **o que não foi executado**, **quais riscos restam** e **qual evidência permite a afirmação**.

## Economia de tokens e execuções

- Recupere **somente aprendizados relevantes** ao alvo atual; prefira até 5 notas curtas a despejar logs extensos no contexto.
- Agregue erros idênticos por causa raiz com rastreabilidade às ocorrências; não perca casos distintos.
- Antes de rodar CI pesado, confirme se mudanças relevantes exigem o job. Prefira teste local/focado e use emuladores ou grandes matrizes quando necessários para o contrato avaliado.
- Em tarefas paralelas, cada agente deve trabalhar em alvos independentes. Não sobrescrever alterações ou checkpoints de outro agente; coordenar integração por commits/PRs e revalidar após merge.
- Aumente cobertura sem sacrificar rigor, segurança, reprodutibilidade ou fidelidade ao comportamento original.

## Formato breve de reflexão

```text
Alvo: <issue/função/endereço>
Tentativa: <n/3>
Evidência: <teste, execução ou log e resultado>
Hipótese da falha: <explicação ainda não comprovada>
Mudança proposta: <ação mínima e específica>
Validação seguinte: <teste com critério de aprovação>
Status: pendente | confirmado | refutado
```

## Política de entrega

Não faça push direto para `main` quando houver fluxo de revisão por PR. Não declare que um commit, push, merge, teste ou benchmark foi realizado sem confirmação da ferramenta correspondente. Mantenha mudanças reversíveis e documente limitações. O protocolo de reflexão orienta decisões, mas **somente a evidência objetiva valida a entrega**.
