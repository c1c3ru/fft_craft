# Proteção de cópias de saves no host — #710

## Escopo

Utilitário de backup para arquivos opacos já exportados pelo usuário em um
host Linux (Python 3.10+). Não acessa Android, não interpreta o formato de
save, não instala APK e não altera o carregador do jogo. A integridade
verificada é a dos bytes copiados, não a validade do conteúdo para o jogo.

## Demonstração reproduzível, sem celular

A partir da raiz do repositório:

```sh
work=$(mktemp -d)
printf 'arquivo sintetico para teste\n' > "$work/exportado.bin"
python3 FFT_Android_Mod/scripts/save_snapshot.py create "$work/exportado.bin" "$work/snapshot"
python3 FFT_Android_Mod/scripts/save_snapshot.py verify "$work/snapshot"
python3 FFT_Android_Mod/scripts/save_snapshot.py restore "$work/snapshot" "$work/recuperado.bin"
cmp "$work/exportado.bin" "$work/recuperado.bin"
```

Os comandos retornam JSON com tamanho em bytes e SHA-256 ou código de saída
não zero em caso de erro. O destino da restauração deve ser um caminho novo
e distinto de qualquer save ativo. A ferramenta não sobrescreve arquivos ou
snapshots existentes. Cada snapshot privado contém `payload.bin` e
`manifest.json`. Mantenha o snapshot em local confiável e preserve o original.

Para limitar o consumo de recursos, o tamanho padrão é de 64 MiB; não é um
limite do formato do jogo. Para arquivos maiores, configure o mesmo
`--max-bytes N` (bytes, número inteiro positivo) antes de cada subcomando.

## Regressão no host

```sh
python3 -B -m unittest discover -s FFT_Android_Mod/scripts/tests -p test_save_snapshot.py -v
```

A suíte usa apenas dados sintéticos e diretórios temporários. Inclui
round-trip, corrupção com tamanho preservado, truncamento, acréscimo de
bytes, manifesto ausente/inválido, limites de tamanho, links simbólicos e
FIFO, proteção contra sobrescrita, erros de sincronização injetados e
códigos de erro do CLI. Resultado local inicial: 15/15 aprovados.

## Limites e pendências

- Utilize pais de diretórios confiáveis em sistema de arquivos Linux com
  suporte a hard links; a publicação de uma recuperação usa link exclusivo
  ao arquivo temporário verificado no mesmo diretório. Links simbólicos
  finais de arquivos de entrada são rejeitados, mas a ferramenta não
  oferece isolamento contra alteração concorrente dos diretórios-pai.
- Arquivos são sincronizados antes do retorno, mas diretórios não são
  sincronizados; não há garantia de durabilidade após queda de energia.
  Interrupção abrupta pode deixar um diretório incompleto ou temporário.
  Um snapshot sem manifesto completo e hash correspondente é rejeitado.
- SHA-256 detecta corrupção relativa a um manifesto confiável; não
  autentica conteúdo quando payload e manifesto são adulterados juntos.
- Exporte um arquivo em repouso: a checagem de tamanho e metadados reduz
  o risco de copiar um arquivo em alteração, mas não substitui um
  mecanismo de consistência do aplicativo.
- O comportamento do carregador em caso de save corrompido, a integração
  real de recuperação e o aceite completo da #710 (dependência #709)
  continuam pendentes. Não há certificação semântica nem aceite em aparelho.
