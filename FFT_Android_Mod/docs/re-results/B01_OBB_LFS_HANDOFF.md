# B01 — verificação do OBB Git LFS sob autorização explícita

**Estado:** pendente de materialização; não concluir B01 sem comprovar o conteúdo real. O arquivo versionado em `obb-data` é um ponteiro Git LFS de **134 bytes**. Ele declara `size 815622218` e `oid sha256 ca56bc16ab20f0f395bf1bdb7651b0073698090d395ac76687dc1aabcca370e3`, valores que ainda não demonstram integridade do arquivo grande.

## Workflow de custo controlado

`.github/workflows/re-b01-obb-lfs-manual.yml`

- Em um PR, roda **somente** a verificação barata do ponteiro (sem transferência LFS).
- A etapa de materialização tem gatilho exclusivamente `workflow_dispatch`; exige selecionar explicitamente `DOWNLOAD_815622218_BYTES`, em lugar do padrão `NO`.
- A execução manual transfere **somente esse arquivo LFS**, compara tamanho e SHA-256 e escreve um relatório JSON de metadados.
- Após verificar tamanho e SHA-256, o leitor valida a geometria FAT32 deste objeto, compara as duas FATs e verifica as cadeias de clusters. O job falha se o formato divergir.
- O workflow **não** envia o OBB real como artifact; apenas `b01-obb-integrity-only.json`. Não executa APK, JNI nem ELF e não libera certificados semânticos.

**Custos e acesso:** a transferência pode consumir tráfego LFS e minutos do GitHub Actions. Conferir permissões e franquia/cobrança antes de iniciar manualmente. Não usar o job em agendamentos ou em cinco workers.

## Critério posterior

Depois da integridade, correlacionar a estrutura do OBB às rotinas reais de leitura no ELF/Smali, documentando recursos/entradas e chamadas ainda desconhecidos, sem publicar material de terceiros. Um hash válido e diretório ZIP não estabelecem cobertura completa nem equivalência funcional do jogo. B01 continua `in_progress` e A03/R01/R02 ainda aguardam seu aceite.

## Reproduzir a auditoria de metadados da #482

Com o OBB já disponível em um ambiente privado autorizado, execute na raiz do projeto com Python 3.11 ou posterior. O comando local não acessa a rede.

```sh
python3 FFT_Android_Mod/docs/re-tools/b01_obb_metadata.py
```

A saída padrão contém apenas o resumo JSON. Para criar também o manifesto privado v2, acrescente `--private-manifest` com o caminho de um arquivo novo fora do repositório. O arquivo é exclusivo do proprietário e contém hashes dos caminhos, tamanhos e classes das referências. Guarde-o em armazenamento privado. O CI publica somente o resumo e nunca usa essa opção.

O ensaio local conferiu os 23 identificadores e tamanhos do manifesto anterior. Foram encontrados 4 diretórios incluindo a raiz e 813.632.937 bytes declarados em arquivos. A comparação de tokens ASCII ignora caixa e barras iniciais. Não houve correspondência de caminho completo. Cinco nomes isolados coincidiram, quatro no ELF e um no Smali. Os 23 vínculos seguem `unresolved`. Um caminho completo coincidente receberia `found` apenas no inventário estático. Para decidir alcance, falta rastrear o leitor e a montagem dos caminhos.

Nos PRs, o workflow testa o ponteiro Git LFS e volumes sintéticos. A transferência do objeto permanece exclusiva do acionamento manual com confirmação explícita.
