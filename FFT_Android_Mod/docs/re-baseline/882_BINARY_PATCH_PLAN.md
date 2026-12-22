# Plano de patch binário — #882 (fragmento preso no canto da tela de título)

Status: **avaliação/projeto, nenhum byte do `.so` foi alterado**. Documenta como
um patch *seria* feito com segurança, para decisão posterior. Não substitui
autorização explícita para aplicar.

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

## O que falta para aplicar de verdade (não feito nesta avaliação)

1. **Achar um cave real de 36 bytes livres no `.text`.** Verifiquei o fim do
   `.text` (`0x2de1dc`-`0x2de23c`): não é espaço livre, são thunks/veneers
   ARM↔Thumb de PLT (`bx pc` + `ldr r12,[pc]` + `add pc,pc,r12`) — descartado.
   Precisa de uma varredura dedicada por folgas de alinhamento entre funções
   (comum, mas não verificado byte a byte ainda nesta sessão).
2. Gravar o diff byte a byte (offset/antes/depois) no mesmo formato que o
   projeto já usa em `native_lib_patch_diff.json` / `apply_native_lib_patch.py`,
   para manter o mesmo padrão de verificação por SHA-256 já estabelecido.
3. Recompilar e assinar via `scripts/build.sh` (apktool → zipalign →
   apksigner com `keystore/debug.keystore`, já versionada no repo).
4. Testar primeiro **sem instalar no aparelho real**: comparar hashes,
   rodar o jogo num emulador se houver, só então instalar.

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

## Conclusão desta avaliação

A técnica (trampolim de 36 bytes, 1 instrução redirecionada) e o caminho de
build/instalação são sólidos e de baixo risco. O que falta para ir de "plano"
a "patch aplicado" é (a) achar o cave real e (b) decisão do usuário para
aplicar — nenhum dos dois foi feito aqui.
