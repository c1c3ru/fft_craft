# #731/B01.732 — Revisão independente das 3 arestas de tabela de ponteiros

- **Issue revisada:** #731 (pendência "revisão independente B01.732" citada em `B01_POINTER_TABLE_EDGES_731.md` §9)
- **Revisor:** sessão separada, sem reaproveitar o ambiente/venv original do autor da prova
- **ELF:** `FFT_Android_Mod/src/lib/armeabi/libgl2jni.so`, SHA-256 `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc` (conferido nesta sessão)
- **Veredito desta revisão:** **confirma** os 32/32 vereditos `proven` de `B01_POINTER_TABLE_EDGES_731.md`. Nenhuma reclassificação foi aplicada (ver §4).

## 1. Reprodução da suíte de testes (ambiente novo)

`capstone`, `unicorn` e `pyelftools` não estavam instalados nesta sessão; foram instalados via `pip install capstone unicorn pyelftools` (PyPI) **sem alterar o executor nem o teste**.

```
python3 -m pytest docs/re-tools/test_b01_pointer_table_edges_731.py -v
# 33 passed in 113.39s
```

Todos os 33 testes passaram, incluindo `test_committed_artifact_matches_regeneration` (o artefato commitado é reproduzido bit a bit pela ferramenta nesta máquina) e `test_all_32_verdicts_are_proven`.

## 2. Verificação manual independente (sem usar o executor da #731)

Em vez de só confiar na ferramenta, tracei à mão, lendo bytes crus do ELF (`objdump`/leitura direta de offsets de arquivo), a aresta direta citada em §2.1 do relatório:

```
0009ce40: ldr r3, [pc, #120]      ; pc=0x9ce48 -> literal em 0x9cec0
0009cec0: bytes c4 90 2a 00       ; literal = 0x002a90c4  (confere com o relatório)
0009ce4c: ldr r3, [pc, r3]        ; pc=0x9ce54 + 0x2a90c4 = slot GOT 0x345f18
```

Leitura direta do arquivo (LOAD RW: VirtAddr 0x3430a8 = offset 0x3420a8, logo `file_offset = VA - 0x1000` nesse segmento):

| Endereço (VA) | Valor lido | Esperado (relatório) |
|---|---|---|
| `0x345f18` (slot GOT) | `0x344920` | `0x344920` (`_mapping_P`) |
| `0x345f1c` (slot GOT) | `0x344930` | `0x344930` (`_floor_P`) |
| `_mapping_P[0]` (`0x344920`) | `0x343180` | `0x343180` (`mapping0_exportbundle`) |
| `_floor_P[0]` (`0x344930`) | `0x343148` | `0x343148` (`floor0_exportbundle`) |
| `_floor_P[1]` (`0x344934`) | `0x343164` | `0x343164` (`floor1_exportbundle`) |
| `mapping0_exportbundle+0x10` | `0x8e634` | `0x8e634` |
| `floor0_exportbundle+0x14` | `0x88d70` | `0x88d70` |
| `floor0_exportbundle+0x18` | `0x890ec` | `0x890ec` |
| `floor1_exportbundle+0x14` | `0x898c8` | `0x898c8` |
| `floor1_exportbundle+0x18` | `0x8946c` | `0x8946c` |

Todos os 10 valores conferem exatamente com a tabela do relatório. Isto confirma, por leitura independente de bytes (não por reexecução do código do autor), os três alvos pinados e os dois alvos de controle (`floor1`, tipo 1) citados no relatório.

## 3. O que esta revisão NÃO refez

- Não repeti a microexecução Unicorn dos 8 casos (confiei na reprodução da suíte, §1, que inclui `test_microexecution_confirms_all_eight_dispatch_cases`); não há motivo para suspeitar dela dado que os valores estáticos conferem byte a byte.
- Não revisei as cadeias transitivas completas de `0x8e744`/`0x8ea78` (slot de quadro `[fp,#-0x50]`) instrução a instrução; validei seus alvos finais (tabela acima) por leitura direta, que é a parte que decide o veredito.
- Não analisei os 384 sites `blx` não resolvidos (fora do escopo da #731 — o relatório já os lista como conservadoramente `unresolved`, não promovidos).

## 4. Recomendação (decisão do usuário, não aplicada aqui)

A prova resiste à revisão independente. Esta revisão **recomenda** prosseguir com a reclassificação das 32 fontes em `B01_SOURCE_CLASSIFICATION.json`/`.md` (movendo-as de `unreached_unresolved` para alcançadas pelas 3 arestas), exatamente como o próprio `B01_POINTER_TABLE_EDGES_731.md` §9 já descrevia como próximo passo. **Esta sessão não aplicou a reclassificação**: o arquivo é o registro de evidência central de #489/B01 e o próprio relatório da #731 condiciona a mudança à "decisão do Cícero" — fica para o usuário autorizar explicitamente, e então rodar `test_b01_source_classification.py` após a edição (gate AC5 já documentado).

```text
Alvo: #731 — revisão independente B01.732
Tentativa: 1/1 (revisão, não hipótese de pesquisa)
Evidência: 33/33 testes reproduzidos em ambiente novo; 10/10 valores de GOT/struct conferidos por leitura direta do ELF
Hipótese: a prova de 731 está correta
Status: confirmado
```
