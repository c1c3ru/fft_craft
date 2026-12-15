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
- Após verificar tamanho e SHA-256, o leitor valida a geometria FAT32 deste objeto, compara as duas FATs e verifica as cadeias de clusters. O job falha se o formato divergir.
- O workflow **não** envia o OBB real como artifact; apenas `b01-obb-integrity-only.json`. Não executa APK, JNI nem ELF e não libera certificados semânticos.

**Custos e acesso:** a transferência pode consumir tráfego LFS e minutos do GitHub Actions. Conferir permissões e franquia/cobrança antes de iniciar manualmente. Não usar o job em agendamentos ou em cinco workers.

## Critério posterior

Depois da integridade, correlacionar a estrutura do OBB às rotinas reais de leitura no ELF/Smali, documentando recursos/entradas e chamadas ainda desconhecidos, sem publicar material de terceiros. Um hash válido e diretório ZIP não estabelecem cobertura completa nem equivalência funcional do jogo. B01 continua `in_progress` e A03/R01/R02 ainda aguardam seu aceite.

Reprodução de 14/12/2026 confirmou tamanho e SHA-256 sem custo de rede (objeto já em cache LFS local) e validou de novo os 23 nomes completos (4 diretórios, 23 arquivos, 813.632.937 bytes). Dos 5 `basename_candidates` já contados, 4 são literais ASCII confirmados no ELF por busca direta de bytes — `fftpack.bin` (offset de arquivo 3005632) e um grupo contíguo `sound.dat`/`g2d.dat`/`music.dat` (offsets 3011368–3011392, prováveis entradas de uma mesma tabela estática) — sem ainda rastrear os xrefs que comprovariam o uso real. Correlacionar esses xrefs ao leitor (e ao 5º candidato em Smali) é o trabalho de #733, aberto para não bloquear o fechamento deste item de materialização/classificação.

### Resolução da #733 (15/12/2026)

Ferramenta `docs/re-tools/b01_obb_xref_733.py` (13 testes em
`test_b01_obb_xref_733.py`, artefato `docs/re-results/B01_OBB_XREF_733.json`)
rastreou os xrefs reais dos 5 `basename_candidates`, não apenas a presença do
nome:

- **`sound.dat`/`g2d.dat`/`music.dat`**: confirmado por relocação —
  `0x34490c`–`0x344914` é uma tabela de 3 slots `R_ARM_RELATIVE` cujos valores
  são exatamente os endereços `.rodata` dessas três strings, nessa ordem.
  `Boot_Init` (`0x2b3464`) percorre essa tabela via
  `Project_Archive_GetFile(i)` e grava o objeto resultante em
  `m_pFileDAT[i]` (já descrito em `docs/REVERSE_ENGINEERING_NOTES.md`,
  buscar `0x34490c`); este artefato reconfirma a tabela diretamente pela
  relocação do ELF pinado, não pela narrativa anterior.
- **`fftpack.bin`**: não é um caso novo — é o mesmo xref já provado pela
  cadeia StorageUtil → JNI → `CAPP_INFO::Init` de #464
  (`docs/re-results/A04_JNI_RUNTIME_BOUND.md`); apenas confirmado aqui que o
  literal `.rodata` bate byte a byte.
- **5º candidato (Smali) = `movie/09.mp4`**, não um arquivo de dados de
  jogo e não um caminho construído dinamicamente: `GL2JNIActivity$9$3.smali`
  compara o retorno de `MoviePlayer.GetMovieFileName()` com o regex
  `".*/09.mp4"` via `String.matches(...)` só para decidir a UI de
  skip-dialog da cutscene #9 — a correspondência de nome não indica um
  segundo leitor de arquivo.

Dos 23 vínculos do manifesto, **5 passam a `found`** (evidência de xref, não
só presença de nome) e **18 continuam `unresolved`** — sem nenhum token ASCII
de caminho/nome no ELF ou no Smali, não promovidos por suposição. Os caminhos
reais dos 18 `unresolved` continuam fora deste artefato e de qualquer saída
pública (só `path_sha256`), seguindo a mesma convenção de privacidade que
`b01_obb_metadata.py` já aplicava.

## Reproduzir a auditoria de metadados da #482

Com o OBB já disponível em um ambiente privado autorizado, execute na raiz do projeto com Python 3.11 ou posterior. O comando local não acessa a rede.

```sh
python3 FFT_Android_Mod/docs/re-tools/b01_obb_metadata.py
```

A saída padrão contém apenas o resumo JSON. Para criar também o manifesto privado v2, acrescente `--private-manifest` com o caminho de um arquivo novo fora do repositório. O arquivo é exclusivo do proprietário e contém hashes dos caminhos, tamanhos e classes das referências. Guarde-o em armazenamento privado. O CI publica somente o resumo e nunca usa essa opção.

O ensaio local conferiu os 23 identificadores e tamanhos do manifesto anterior. Foram encontrados 4 diretórios incluindo a raiz e 813.632.937 bytes declarados em arquivos. A comparação de tokens ASCII ignora caixa e barras iniciais. Não houve correspondência de caminho completo. Cinco nomes isolados coincidiram, quatro no ELF e um no Smali. Os 23 vínculos seguem `unresolved`. Um caminho completo coincidente receberia `found` apenas no inventário estático. Para decidir alcance, falta rastrear o leitor e a montagem dos caminhos.

Nos PRs, o workflow testa o ponteiro Git LFS e volumes sintéticos. A transferência do objeto permanece exclusiva do acionamento manual com confirmação explícita.
