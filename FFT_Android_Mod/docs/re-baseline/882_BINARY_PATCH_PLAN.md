# Plano de patch binário — #882 (fragmento preso no canto da tela de título)

Status: **patch construído e verificado nesta cópia de build/teste** (worktree
`issue-882-logo-evidence`). Byte a byte, independentemente conferido por dois
caminhos (LIEF+capstone e uma sessão nova do Ghidra reabrindo o arquivo do
zero). **Não instalado no aparelho real** — isso continua exigindo autorização
explícita, separada desta construção.

## Recapitulando a causa raiz (já confirmada, ver comentários de #882)

- A tela de **digitar nome** (`Name()`, 0x1b1450, e sua rotina de toque
  `FUN_001b05f0`, 0x1b05f0) liga `iOS_setV2Icon(0x2b,1)` e `iOS_setV2Icon(0x2c,1)`
  ao abrir, e só desliga os dois (`...,0)`) quando um estado de saída específico
  (`DAT_0056ae1a == 0xff`) é alcançado.
- `Main_Init()` (0x2cf3e8) tem uma varredura de reset quase exaustiva desses
  ícones ao (re)entrar na tela de título, de `0x00` a `0x101` — **menos
  `0x2b` e `0x2c`**, que pula direto de `0x2a` para `0x2d`.
- Se a tela de nome for encerrada por qualquer caminho que não passe por
  aquele estado `0xff`, os dois ícones ficam ligados para sempre no processo,
  e a tela de título nunca os desliga de volta.

## Correção a nível de fonte (hipotética, não aplicável — não há source)

Se houvesse acesso ao C++ original, a correção seria trivial: adicionar, na
mesma sequência já existente em `Main_Init()`,

```c
iOS_setV2Icon(0x2a, 0);
iOS_setV2Icon(0x2b, 0);   // <- faltando
iOS_setV2Icon(0x2c, 0);   // <- faltando
iOS_setV2Icon(0x2d, 0);
```

Como só existe o `.so` compilado, isso vira um patch binário: inserir duas
chamadas de função num trecho de ARM32 já compilado.

## Técnica: trampolim por chamada roubada (sem crescer o arquivo)

Não dá para "inserir uma linha" num binário compilado sem deslocar tudo que
vem depois (quebraria todo branch/referência subsequente). A técnica padrão
e de menor risco é um **trampolim**: roubar UM site de chamada já existente
no meio da própria varredura de `Main_Init`, redirecioná-lo para um
"code cave" (um trecho de bytes livres em algum lugar do `.text`), e lá
reproduzir a chamada original + as duas novas + voltar.

Concretamente, a sequência compilada para `iOS_setV2Icon(0x2a,0)` dentro de
`Main_Init` tem a forma (ARM32, 3 instruções de 4 bytes):

```
mov r0, #0x2a
mov r1, #0
bl  iOS_setV2Icon      ; <- esta instrução (4 bytes) é o único byte-alvo em Main_Init
```

O patch troca só essa última instrução (`bl iOS_setV2Icon`) por `bl <cave>`
— nada mais em `Main_Init` muda. `r0`/`r1` continuam carregados exatamente
como o compilador já os deixou, então o cave só precisa:

```arm
cave:
    push {lr}          ; preserva o retorno para Main_Init
    bl   iOS_setV2Icon ; reproduz a chamada original (r0=0x2a, r1=0, já nos registradores)
    mov  r0, #0x2b
    mov  r1, #0
    bl   iOS_setV2Icon
    mov  r0, #0x2c
    mov  r1, #0
    bl   iOS_setV2Icon
    pop  {pc}          ; volta para a instrução seguinte em Main_Init
```

9 instruções, **36 bytes**, alinhado em 4 bytes, tudo em modo ARM (confirmado:
as instruções de `Main_Init`/`Main_FrameRender` já lidas nesta sessão são
ARM32 de 4 bytes, não Thumb — ex. `ldr r2,[r6,r5]` = `05 20 96 e7`). `bl` tem
alcance de ±32 MB; o `.so` inteiro (`.text` vai de `0x81c50` a `0x2de23c`,
~2.4 MB) cabe com folga de qualquer ponto para qualquer outro.

Por que isso é seguro, isoladamente:
- `r0`-`r3` são registradores de uso livre entre chamadas (convenção AAPCS);
  nada em `Main_Init` depende do valor deles sobreviver através da chamada
  original — senão o próprio compilador não teria podido gerar a sequência
  `mov/mov/bl` isolada que já está lá.
- `lr` é explicitamente salvo (`push {lr}`) e restaurado (`pop {pc}`), então
  o retorno de `Main_Init` para quem o chamou continua intacto.
- As duas chamadas novas usam exatamente a mesma convenção e a mesma função
  (`iOS_setV2Icon`) já chamada 270+ vezes em outros lugares do binário, com
  os mesmos valores (`0x2b,0` / `0x2c,0`) que a própria tela de nome já usa
  no seu próprio caminho de saída — não é um valor ou padrão de chamada novo.

## Onde ficou o "espaço livre" (resolvido)

Confirmei que **não existe cave pronto** dentro do `.text` existente:
`list_unknowns` do Ghidra não aponta nenhum byte "não reclamado" em todo o
binário, e o segmento `LOAD` executável original tem `TamArq == TamMem`
(sem folga de zero-fill reservada). Ou seja, este `.so` está densamente
empacotado — não há um buraco de 36 bytes sobrando em lugar nenhum.

A solução foi **acrescentar um novo segmento `PT_LOAD` (R+E) de 48 bytes ao
final do arquivo**, via [LIEF](https://lief.re/) (biblioteca padrão para
esse tipo de cirurgia em ELF/PE/Mach-O), contendo só os 36 bytes do cave.
Isso cresce o arquivo em ~7 KB no total (a tabela de program headers também
cresce, o que desloca em `+0x1000` todo o conteúdo a partir de `.interp`,
inclusive o `.text` inteiro — mecanismo normal de realocação de um builder
de ELF, não uma falha).

## O que foi feito nesta construção

1. `pip install lief keystone-engine capstone` na venv `.venv-re-tools` do
   projeto (ferramentas de análise, não tocam no jogo).
2. Script Python (`build_patch_v3.py`, guardado só localmente nesta sessão)
   que: abre o `.so` original com LIEF, adiciona o segmento novo, confirma
   por desmontagem (capstone) que o site roubado é mesmo
   `mov r0,#0x2a / mov r1,#0 / bl iOS_setV2Icon`, monta o cave e o redirect
   com keystone, grava os bytes, e reabre o arquivo escrito para conferir
   de novo, do zero, que tudo bate.
3. **Confirmação independente via Ghidra**: reabri o `.so` patchado como um
   binário novo (sessão limpa, sem reaproveitar nada da análise anterior).
   `Main_Init` decompilado mostra `FUN_019f0000(0x2a,0);` exatamente na
   posição da lacuna (entre `iOS_setV2Icon(0x29,0)` e `iOS_setV2Icon(0x2d,0)`)
   — o resto da função ficou byte a byte idêntico ao original.
4. Diff byte a byte gravado em `882_icon_patch_diff.json`, no mesmo espírito
   de `native_lib_patch_diff.json` (ver nota sobre offsets ali: como o
   arquivo cresce, a mesma instrução lógica fica em offsets diferentes antes
   e depois — documentado explicitamente no JSON).
5. `.so` original preservado em
   `src/lib/armeabi/libgl2jni.so.before_882_icon_patch` (hash
   `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`, igual
   ao que já estava em uso).
6. Rodei `scripts/build.sh` de verdade com o `.so` patchado em
   `src/lib/armeabi/libgl2jni.so`: `apktool b` → `zipalign` → `apksigner`
   (chave `keystore/debug.keystore` já versionada). Resultado:
   `build/FFT_Android_Mod-signed.apk`, com o `.so` dentro dele conferido
   byte a byte igual ao patchado (hash
   `4c8e177e86b74039bf5ca8a1c8db2016ae1b9444149828f6db144226bbe8fba1`).
7. **Não fiz**: `adb install` desse APK no aparelho real, nem qualquer teste
   em jogo. Isso fica para quando houver autorização explícita.

## Por que a instalação em si é segura para o save (achado novo desta avaliação)

Essa era minha maior preocupação antes de avaliar: Android normalmente recusa
atualizar um app in-place se o certificado de assinatura mudar, obrigando
desinstalar antes — o que apagaria o save. Conferi isso agora, sem mexer em
nada:

- O app **já instalado no Xiaomi** (puxado como `installed_base.apk`, só
  leitura) está assinado com `CN=Android Debug`, SHA-256
  `67e8feb9...878c74c`.
- O build do **próprio pipeline deste projeto** (`build/FFT_Android_Mod-signed.apk`,
  gerado por `scripts/build.sh` a partir da `keystore/debug.keystore`
  versionada no repo) está assinado com **o mesmo certificado, byte a
  byte** — mesma keystore, reutilizada.
- `scripts/install.sh` já usa `adb install -r` (atualização in-place, não
  desinstala).

Ou seja: **um novo build gerado por este mesmo pipeline, com o `.so` já
patchado, pode ser instalado por cima do que já está no aparelho sem apagar
o save** — porque a assinatura bate exatamente com a que já está instalada.
Isso remove o maior risco prático que eu via antes de avaliar.

## Plano de reversão

Guardar o `.so` atual (hash já confirmado:
`bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`) antes de
qualquer patch. Reverter é reinstalar um build feito a partir desse `.so`
original pela mesma `scripts/install.sh -r` — mesma assinatura, mesmo
caminho seguro, sem perda de save em nenhuma direção.

## Como testar, quando autorizado

```
cd FFT_Android_Mod
adb -s AIBUR4JBNBLNQKKZ install -r build/FFT_Android_Mod-signed.apk
```

(`-r` atualiza mantendo os dados do app — confirmado que a assinatura bate
com a já instalada). Depois: abrir a tela de criar nome de personagem, sair
dela **sem** completar a confirmação normal (ex. apertar voltar do Android no
meio), voltar à tela de título, e conferir se o fragmento no canto superior
direito (visto nas evidências já postadas na issue) deixa de aparecer.

Para reverter: reconstruir com o `.so` de
`libgl2jni.so.before_882_icon_patch` e repetir o mesmo `install -r` — mesma
assinatura, mesmo caminho seguro, sem perda de save em nenhuma direção.

## Conclusão

O patch está construído, verificado por dois caminhos independentes
(LIEF/capstone e uma sessão limpa do Ghidra) e empacotado num APK assinado
com o mesmo certificado já instalado no aparelho de teste — pronto para
`adb install -r` quando houver autorização. Nada foi instalado ou executado
no aparelho real nesta sessão.
