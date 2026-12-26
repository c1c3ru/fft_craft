# #708 — Registro versionado das evidências de teste no host

## Diagnóstico e escopo

A issue I02 (#708) exige um pacote identificado, logs e teste de instalação/
execução, e depende de I01 (#707). A inspeção dos scripts existentes
`scripts/build.sh`, `scripts/env.sh` e `scripts/install.sh` mostrou nomes
de saída fixos, etapas de alinhamento/assinatura/verificação, mas nenhum
manifesto de proveniência por revisão gerado por esse fluxo. A existência
de um arquivo com o nome esperado não comprova a revisão que o gerou.
O README relata uma execução histórica do pipeline; não equivale a uma
nova validação de instalação. Neste host não há zipalign nem apksigner
no PATH.

Este incremento trata apenas a rastreabilidade de **relatórios de testes
sintéticos produzidos pelo próprio projeto**. Não modifica o pipeline de
APK/OBB, não gera, assina nem publica binários do jogo, não acessa dispositivo
e não altera saves. O aceite I02 permanece pendente.

## Evidência automatizada

O workflow `Save snapshot host stability` captura a saída padrão e de erro
das duas suítes de teste no diretório de evidência novo, usando o SHA real
do checkout no CI (em PR pode ser o merge de teste, não o head da branch).
O wrapper mantém o código de saída do comando, verifica os hashes e recusa
sobrescrever um diretório existente. O workflow confere novamente o hash
e a revisão antes de publicar somente:

- `test.log`: resultado dos testes;
- `metadata.txt`: versão do esquema, commit do checkout e exit code;
- `SHA256SUMS`: SHA-256 dos dois arquivos, com caminhos relativos.

O artefato tem o identificador da execução/tentativa e retenção de 14 dias.
Uma execução com testes reprovados continua reprovada, mas pode conservar a
evidência quando a coleta e a verificação concluírem. Interrupções ou falhas
de armazenamento podem impedir a publicação.

## Reprodução local

Na raiz do repositório, usando Linux e GNU coreutils:

```sh
work=$(mktemp -d)
bash FFT_Android_Mod/scripts/capture_host_evidence.sh \
  "$work/report" "$(git rev-parse HEAD)" -- \
  bash -e -c '
    python3 -B -m unittest discover -s FFT_Android_Mod/scripts/tests -p test_capture_host_evidence.py -v
    python3 -B -m unittest discover -s FFT_Android_Mod/scripts/tests -p test_save_snapshot.py -v
  '
python3 -B FFT_Android_Mod/scripts/verify_host_evidence.py \
  "$work/report" "$(git rev-parse HEAD)" --outcome success
```

Validação inicial no host: 7/7 testes do coletor e 15/15 testes de snapshot.
A execução combinada foi verificada usando uma revisão sintética no workspace
de desenvolvimento; o workflow usa a revisão real do checkout.

Os testes do coletor incluem falha do comando, comando não encontrado,
captura stderr/stdout, preservação do resultado anterior, commit inválido,
detecção de alteração nos arquivos e verificação após mover o diretório.

## Limites

- Use o coletor apenas para comandos e diretórios-pai confiáveis, sem
  imprimir dados pessoais, segredos ou conteúdo de terceiros nos logs.
- A revisão é declarada pelo chamador; no CI ela é obtida de git e
  conferida novamente. Localmente, não prova ausência de alterações não
  commitadas.
- A verificação protege contra corrupção relativa a um manifesto confiável,
  não autentica o relatório. Um relatório de falha com checksum válido
  continua sendo uma falha; confira exit_code e conclusão do job.
- Desde 2026-12-21 o verificador rejeita manifestos parciais (mesmo quando
  sha256sum retorna sucesso), nomes adicionais/duplicados, metadados
  malformados, links simbólicos finais e divergência do SHA de checkout.
  O CI compara também o código de saída ao resultado observado da etapa
  de captura. Um comando reprovado pode ter evidência íntegra: a opção
  `--outcome failure` valida essa consistência, não transforma falha em sucesso.
  O verificador espera relatórios em repouso e diretório-pai confiável,
  não é assinatura nem proteção contra manipulação simultânea dos arquivos.
  12/12 testes do coletor/verificador e 19/19 do snapshot passaram localmente.
- Logs contêm tempos variáveis; este mecanismo permite reproduzir e
  identificar o teste, não exige logs byte a byte idênticos.
- Assinatura, reprodutibilidade de build de aplicativo, instalação e
  execução continuam fora da evidência produzida. #708 depende de #707.

Não há promoção de certificação semântica nem aprovação do app.
