# T32 — Primeiro passo ("fronteira zero"): esqueleto de build nativo que delega 100% pro binário original

Depende de T03 (feita), T08–T10 (parciais), T14 (parcial) e T27 (não iniciada). Executado em 2026-12-10.

**Estado: `in_progress` (primeiro passo mínimo, não `ready_for_review` nem `done`).** T32 completo exige expor fronteiras reais de módulo com rastreabilidade função original → módulo novo; esta fatia só cria o esqueleto de build e prova que ele compila e encaminha corretamente, com **zero** funções substituídas — é literalmente a fronteira em que toda a superfície delega pro original, deixada explícita para as próximas fatias (T33) começarem a trocar funções uma a uma.

## 1. Por que este é o primeiro passo

`RE_COMPLETUDE_TASKS.md` (seção 2) define o segundo marco de completude ("reconstrução funcional completa") como algo que **nenhuma** das ~30 fatias verticais de P2 entrega: cada uma prova uma função isolada no Unicorn, mas o jogo real continua 100% dependente do `libgl2jni.so` original. T32 é a tarefa que cria a infraestrutura que falta pra isso existir. Antes de migrar qualquer função real (T33), era preciso confirmar, com evidência e não suposição, que:

1. Existe aqui um NDK/CMake funcional capaz de cross-compilar para as ABIs reais do projeto (`armeabi`/na prática `armeabi-v7a`, e `x86` — T03 já tinha confirmado 6 versões de NDK instaladas, mas nenhum projeto nativo usando nenhuma delas).
2. É possível produzir uma `.so` que exporta **exatamente** a mesma superfície JNI que `src/smali/com/square_enix/FFT_Android/GL2JNILib.smali` declara (12 métodos nativos, confirmados por `System.loadLibrary("gl2jni")` no `<clinit>` da própria classe).
3. O mecanismo de delegação (shim → biblioteca original) funciona de fato, não só na teoria.

## 2. O que foi criado

- `native/CMakeLists.txt` — projeto CMake com dois alvos condicionais: `gl2jni_shim` (sempre) e `fake_original` (só quando `NOT ANDROID`, i.e., build de host para teste).
- `native/jni/gl2jni_shim.c` — implementa os 12 exports JNI reais (confirmados por `nm -D` contra `src/lib/armeabi/libgl2jni.so`: `dialogOnClose`, `getCommand`, `init`, `isExit`, `onDestroy`, `onKeyEvent`, `onPause`, `onResume`, `onTouchEvent`, `setAccelerometerValue`, `setBatteryLevel`, `step`). Cada um resolve, uma vez por processo (`dlopen`/`dlsym`, caminho configurável via `FFT_GL2JNI_ORIGINAL_LIB`, default `libgl2jni_orig.so`), o símbolo homônimo na biblioteca original e encaminha a chamada sem tocar em nenhum argumento. Falha de resolução é explícita (`abort()` com mensagem em `stderr`), não um no-op silencioso.
- `native/jni/host_jni_compat.h` — subconjunto mínimo do `<jni.h>` real (só `JNIEnv*`, `jclass`, `jint`, `jfloat`, `JNIEXPORT`/`JNICALL`), usado apenas quando `__ANDROID__` não está definido, para permitir compilar e testar a lógica de encaminhamento no host sem o NDK. O build Android real sempre usa o `<jni.h>` de verdade do NDK.
- `native/jni/fake_original.c`/`.h` — biblioteca falsa só para teste de host, exportando os mesmos 12 símbolos, cada um registrando contagem de chamadas e últimos argumentos recebidos num struct simples, com as duas funções de retorno (`getCommand`, `isExit`) devolvendo sentinelas fixos e conhecidos.
- `native/build_ndk.sh <armeabi-v7a|x86>` — script reprodutível: fixa a versão do NDK (`26.1.10909125`, a mais antiga das 6 confirmadas em T03 que ainda tem sysroot pras duas ABIs de 32 bits que o projeto usa), invoca CMake com o `android.toolchain.cmake` do NDK, e confere com `llvm-readelf --dyn-syms` que a `.so` produzida exporta os 12 símbolos esperados — nem um a menos, nem um a mais.
- `docs/re-tools/test_t32_native_build_scaffold.py` — 16 testes novos (ver seção 3).

**Nenhum arquivo do app (`src/smali/...`, `AndroidManifest.xml`, `scripts/build.sh`, `src/lib/**/libgl2jni.so`) foi tocado.** O scaffold existe inteiramente em `native/`, fora do que `apktool`/`scripts/build.sh` empacotam hoje.

## 3. O que os testes provam, com evidência real de execução

`docs/re-tools/test_t32_native_build_scaffold.py`, 16 testes, todos passando (suíte isolada; ver seção 5 sobre a suíte completa):

- **Compilação real para Android**, não simulada: `NativeBuildScaffoldAndroidCrossCompileTests` chama `native/build_ndk.sh` de verdade para `armeabi-v7a` e para `x86`, usando o NDK 26.1.10909125 já instalado — cross-compilação de fato, confirmada reabrindo a `.so` produzida com `pyelftools` (independente da própria checagem via `llvm-readelf` do script) e comparando o `.dynsym` contra o conjunto exato de 12 símbolos esperados.
- **Compilação e encaminhamento reais no host**: `NativeBuildScaffoldHostTests` builda o CMake de host (`gl2jni_shim` + `fake_original`), carrega os dois `.so` via `ctypes`, aponta `FFT_GL2JNI_ORIGINAL_LIB` pro `fake_original` e chama, uma por uma, as 12 funções exportadas do shim — confirmando que cada argumento (incluindo os 5 de `onTouchEvent` e os 3 floats de `setAccelerometerValue`) chega intacto do lado do "original" falso, e que os dois valores de retorno (`getCommand`, `isExit`) voltam exatamente como o "original" os definiu, não um valor fabricado pelo shim.
- **Falha explícita, não silenciosa**: um teste dedicado aponta `FFT_GL2JNI_ORIGINAL_LIB` pra `libc.so.6` (uma biblioteca real, mas sem nenhum dos 12 símbolos) num **subprocesso novo** (a resolução fica em cache por processo, por isso não pode reusar o processo dos outros testes) e confirma que o processo termina com erro e a mensagem `missing symbol` em `stderr`, não com um retorno de sucesso vazio.
- **Rastreabilidade smali → shim**: um teste faz o parsing literal dos 12 `.method ... native ...` em `GL2JNILib.smali` e confirma que o conjunto é idêntico ao conjunto de funções que o shim cobre — se o smali um dia ganhar ou perder um método nativo, este teste quebra em vez de o scaffold silenciosamente ficar incompleto ou obsoleto.

Build host confirmado funcionando com `gcc 15.2.0`/`glibc 2.43` (Ubuntu) via CMake 4.5.1 + Unix Makefiles (sem `ninja` instalado neste ambiente). Build Android confirmado com NDK 26.1.10909125, `ANDROID_PLATFORM=android-19`, para as duas ABIs.

## 4. Achado de metodologia (bug próprio, não do projeto)

A primeira versão de `host_jni_compat.h` tinha, dentro de um comentário de bloco explicativo, a sequência literal `*/` no meio do texto (`"JNIEnv*/jclass"`), que fecha um comentário C prematuramente. O efeito em cascata foi dramático e, a princípio, enganoso: o compilador reportou erros em `<stdlib.h>` (`unknown type name '__u_char'`) que pareciam indicar um problema de toolchain/glibc no ambiente. Isolado com um `hello world` mínimo fora da árvore do projeto (compilação limpa, mesma `gcc`/`glibc`), confirmando que o ambiente estava correto; o erro real era só o comentário mal fechado, corrigido reescrevendo a frase sem a sequência `*/` no meio do texto. Registrado aqui porque é exatamente o tipo de "erro que aponta pro lugar errado" que vale a pena documentar — **não investigar a causa raiz antes de aceitar a explicação mais óbvia (environment quebrado) teria levado a tentar reinstalar/trocar toolchain por nada.**

## 5. O que isso prova e o que não prova

**Prova:** um projeto de build nativo a partir de fonte próprio, usando o NDK já disponível neste ambiente, compila para as duas ABIs de 32 bits que o projeto distribui e produz uma `.so` com a superfície JNI exata que o app espera; o mecanismo de encaminhamento (resolver símbolos uma vez, chamar pelo ponteiro, falhar alto em caso de símbolo ausente) funciona corretamente para as 12 funções, argumentos e retornos incluídos, verificado contra uma biblioteca independente.

**NÃO prova:**
- Que o shim funciona dentro do APK real/dispositivo — isso precisa de uma JVM Android de verdade (`System.loadLibrary`, `JNIEnv` real, contexto de `Activity`/`GL2JNIView`), não simulado aqui. Os testes de host usam `JNIEnv*`/`jclass` como ponteiros opacos nunca desreferenciados — correto para esta fatia, mas não é uma prova de compatibilidade de ABI Android completa.
- Que a `.so` resultante poderia *hoje* substituir `src/lib/*/libgl2jni.so` no APK — ela não está ligada a `scripts/build.sh`/`apktool`, e isso é exatamente o escopo de T33/T34, não desta tarefa.
- Nenhuma função de jogo foi migrada: a fronteira é **100% delegação**, de propósito — é o ponto de partida seguro, não uma promessa adiada de cobertura.
- Resolução de símbolo não é thread-safe (sem `pthread_once`/mutex); documentado no próprio código como limitação aceita nesta fatia, a ser resolvida quando a integração real em T33/T34 definir o modelo de threading real do `GL2JNIView`.

## 6. Pendências que bloqueiam `done` de T32 completo

- Definir e documentar as fronteiras de módulo reais (quais funções migram para onde, rastreabilidade original → novo) — esta fatia não migra nenhuma, só prova que a infraestrutura de build/encaminhamento existe.
- Ligar o shim ao pipeline real (`scripts/build.sh`/`apktool`) com um mecanismo seguro de delegar pro `.so` original renomeado dentro do próprio APK — não feito aqui de propósito (ver seção 5).
- Resolver thread-safety da resolução de símbolo antes de qualquer uso real.
- Cobrir as outras ABIs/plataformas se T02 vier a exigir (x86_64/arm64 não existem no app atual, conforme T38).
- Suíte completa de `docs/re-tools` não foi reexecutada nesta tarefa (seria o padrão `test_*.py` inteiro, que o próprio `CLAUDE.md` do projeto marca como impraticável rodar de uma vez, >5 min); só a suíte isolada desta fatia (16 testes) foi confirmada. Nenhum arquivo existente de `docs/re-tools` foi modificado nesta tarefa, o que limita o risco de regressão, mas não o elimina — fica como pendência de verificação ampla antes de fechar T32/T33.
