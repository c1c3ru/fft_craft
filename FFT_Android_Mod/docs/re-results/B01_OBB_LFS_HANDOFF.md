# B01 — verificação do OBB Git LFS sob autorização explícita

## Verificação local de 13/12/2026

O objeto já materializado no checkout tem 815.622.218 bytes e SHA-256
`ca56bc16ab20f0f395bf1bdb7651b0073698090d395ac76687dc1aabcca370e3`.
Tamanho e digest coincidiram com o ponteiro Git antes da leitura de metadados.
Nenhum download LFS ou disparo de CI foi necessário.

O 7-Zip não abriu a imagem. A leitura direta do cabeçalho FAT32 mostrou
1.593.012 setores de 512 bytes e 74 bytes adicionais fora do volume.
As duas FATs de 1.560 setores são idênticas. A partir do cluster raiz 2,
a caminhada das cadeias de 4.096 bytes por cluster encontrou 4 diretórios
(incluindo a raiz) e 23 arquivos, com 813.632.937 bytes declarados.
Os 198.658 clusters percorridos não se repetiram. Nenhum arquivo foi extraído.

O manifesto privado local v1 contém hashes de caminhos e tamanhos. Nenhum dos
23 caminhos completos coincidiu com literais ASCII de caminhos com extensão
no ELF ou Smali, ignorando caixa e barra inicial. Todos permanecem
`unresolved`. Verificar montagem, nomes relativos e composição dinâmica
no leitor antes de classificar alcance. Falta reproduzir no job privado.
O relatório do workflow atual reconhece somente ZIP.

## Workflow de custo controlado

`.github/workflows/re-b01-obb-lfs-manual.yml`

- Em um PR, roda **somente** a verificação barata do ponteiro (sem transferência LFS).
- A etapa de materialização tem gatilho exclusivamente `workflow_dispatch`; exige selecionar explicitamente `DOWNLOAD_815622218_BYTES`, em lugar do padrão `NO`.
- A execução manual transfere **somente esse arquivo LFS**, compara tamanho e SHA-256 e escreve um relatório JSON de metadados.
- Se o arquivo for ZIP, lê apenas o diretório central (quantidade de entradas, tamanhos declarados), sem extração, CRC completo ou nomes publicados. Se não for ZIP, informa `unknown_not_zip`.
- O workflow **não** envia o OBB real como artifact; apenas `b01-obb-integrity-only.json`. Não executa APK, JNI nem ELF e não libera certificados semânticos.

**Custos e acesso:** a transferência pode consumir tráfego LFS e minutos do GitHub Actions. Conferir permissões e franquia/cobrança antes de iniciar manualmente. Não usar o job em agendamentos ou em cinco workers.

## Critério posterior

Depois da integridade, correlacionar a estrutura do OBB às rotinas reais de leitura no ELF/Smali, documentando recursos/entradas e chamadas ainda desconhecidos, sem publicar material de terceiros. Um hash válido e diretório ZIP não estabelecem cobertura completa nem equivalência funcional do jogo. B01 continua `in_progress` e A03/R01/R02 ainda aguardam seu aceite.
