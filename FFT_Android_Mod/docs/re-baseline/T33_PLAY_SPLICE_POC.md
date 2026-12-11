# T33, passo 3 — chamada indireta em CSOUND_IF_SL::Play

O harness executa sob Unicorn o `bl` original de `CSOUND_IF::Play` e o
corpo ARM de `CSOUND_IF_SL::Play` em `0xbc0a4`. Depois repete a execução
com o `bl` redirecionado para o código C compilado pelo NDK 26.1.10909125.
O ELF de entrada foi `src/lib/armeabi/libgl2jni.so`, SHA-256
`bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`.

O ponto `0xbae40` passa `1` em `[sp,#4]` e adia a reprodução.
O ponto `0xbaefc` passa `0` no mesmo slot e permite a chamada indireta.
O valor em `[sp]` vem de `r5` nos dois pontos. O teste começa no `bl`
com registradores, pilha, objeto e vtable preparados pelo harness.

Nos sete cenários, original e replacement coincidiram em `r0`, sequência
e argumentos das chamadas interceptadas e bytes do array de canais. O
destino de `SetPlayState` foi trocado entre dois endereços de teste via
vtable. Quando o método devolveu erro, o controle negativo preservou o
retorno e as chamadas, mas alterou indevidamente dois campos de estado.

A primeira execução reportou 11 falhas de asserção. O harness punha a
flag no primeiro slot e deixava `1` no segundo, levando o original ao
ramo adiado. O Capstone confirmou a escrita do chamador no segundo slot
e a leitura correspondente em `[sp,#0x24]` após o prólogo de 32 bytes.
A correção do slot, das assinaturas C e da seleção do ponto de chamada
fez a suíte passar.

A partir de `docs/re-tools`, com Unicorn, pyelftools e o NDK disponíveis:

```sh
python -B -m unittest -v test_t33_getslformat_splice_poc test_t33_stop_splice_poc test_t33_play_splice_poc
```

Resultado local: 13 testes passaram, sem skips. Os dois helpers e o
destino OpenSL ES foram interceptados pelo harness. Permanecem fora da
prova o retrigger, o caminho com guard diferente de zero, o chamador
inteiro, a integração com o APK e a execução em Android.
