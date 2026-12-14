# Bloqueio de boot no Android real — corrida em `m_iMode` (AppEngine_FrameStep)

## Contexto

Durante a captura da primeira amostra real de `StorageUtil.GetIntPath()`/`GetExt1Path()` em dispositivo físico (ver `A04_JNI_RUNTIME_BOUND.md` e `A04_ANDROID_EMULATOR_PATHS.md`), o processo do jogo (`com.square_enix.android_googleplay.FFT_en2`) encerra de forma reprodutível logo após `GL2JNIActivity.onCreate`, na primeira chamada de `GL2JNIView$Renderer.onDrawFrame -> GL2JNILib.step() -> AppEngine_FrameStep()`. Isso bloqueia qualquer progresso além da tela inicial e impede alcançar os issues #441/#489/#494 em fluxo de gameplay real.

Reproduzido em: dispositivo Xiaomi Redmi M2101K7BI (Android 13, SDK 33, não rootado), em **todas** as variantes testadas nesta sessão — manifest limpo, `vmSafeMode=true`, `debuggable=true`, após reboot do dispositivo, após `pm clear`, com e sem instalação incremental, e inclusive no APK pré-existente "conhecido bom" do checkout principal (não é causado por nenhuma alteração deste repositório).

## Evidência estática (Ghidra, `libgl2jni.so`, armeabi, sha256 `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`)

`AppEngine_FrameStep()` (`0x2c1790`–`0x2c19bf`, 560 bytes) decompila para um `switch(m_iMode)` com casos válidos 0 (Boot), 1 (Main), 2 (Movie), 3 (Logo), 4 (Settings), 5 (SettingsWnd), 6 (Link), 8 (Error); o caso 7 e qualquer outro valor caem no mesmo `default`:

```c
switchD_002c1828_default:
    /* WARNING: Subroutine does not return */
    exit(-1);
```

O offset relatado nos backtraces do `logcat` nesta sessão — `AppEngine_FrameStep()+528` — corresponde exatamente a `0x2c1790 + 0x210 = 0x2c19a0`, o endereço do `BL` para `exit` (confirmado pela própria análise do Ghidra: "terminal call at 0x2c19a0 to ...exit, hasNoReturn=true"). Os backtraces do dispositivo relatam o pc com um deslocamento fixo de `0x10000` em relação ao VA do Ghidra (`0x2b19a0` vs `0x2c19a0`), consistente com a diferença usual entre offset de arquivo mapeado e endereço preferido do ELF — mesma função, mesmo byte.

`m_iMode` é uma variável global (`0x19eb20c`) lida pelo próprio `switch` em `0x2c1820` e referenciada por um pequeno cluster de endereços vizinhos dentro do módulo AppEngine (`0x2c18c8`, `0x2c1ad4`, `0x2c1b70`, `0x2c2104`–`0x2c2218`), prováveis funções de transição de modo (`AppEngine_SetMode` ou equivalente) não decompiladas nesta investigação.

## Interpretação

Isso **não é** uma verificação anti-depuração nem uma checagem de integridade/assinatura: é uma chamada de erro genérica (`exit(-1)`) para um valor de `m_iMode` fora do conjunto esperado. Como a chamada acontece na *primeira* execução de `step()` logo após `init()` (chamado de `GL2JNIView$Renderer.onSurfaceChanged`, uma frame antes), a hipótese mais simples e consistente com toda a evidência observada é uma **corrida de inicialização**: a rotina nativa de boot (que deveria gravar `m_iMode = 0`, modo Boot, antes do primeiro frame real) ainda não rodou — ou roda em outra thread/callback assíncrono — quando a GLThread já chama `step()`.

Isso também explica a variação de sintomas observada ao longo da sessão (SIGABRT, SIGSEGV com endereços de falha `0x0`/`0x8`/lixo, e nesta captura final um `exit()` limpo sem sinal): dependendo do valor de lixo que `m_iMode` (e possivelmente outras globais do mesmo módulo, ainda não inicializadas) contém no exato instante da corrida, a execução cai no `default` (saída limpa) ou em um dos casos "válidos" com estado interno ainda não pronto, produzindo um crash por ponteiro inválido mais adiante na mesma chamada. Esta é uma hipótese bem fundamentada pela evidência estática e pelos backtraces, **não uma prova formal de todos os sintomas**; não foi feita depuração ao vivo (anexar debugger) porque o processo chama `exit()`/autodestrói quando `android:debuggable="true"` está presente, e o dispositivo não é rooted (sem `run-as`/`ptrace` fora desse caminho).

## Tentativa de correção testada e descartada

Inserido um `Thread.sleep(500)` em `GL2JNIView$Renderer.onSurfaceChanged` logo após `GL2JNILib.init(II)`, na expectativa de dar tempo à inicialização assíncrona. **Não resolveu** — mesmo crash reproduzido após o patch. Revertido (não há motivo para manter um atraso que não ataca a causa real). Consistente com a hipótese de que a escrita de `m_iMode` acontece em um ponto que esse atraso específico não alcança (ex.: dentro do próprio `init()`/thread nativa de boot, não dependente de tempo de parede da GLThread).

## Próximos passos (não executados nesta sessão)

1. Decompilar o cluster de endereços que referenciam `m_iMode` (`0x2c18c8`, `0x2c1ad4`, `0x2c1b70`, `0x2c2104`–`0x2c2218`) para identificar a função de boot que deveria gravar `m_iMode = 0` e confirmar se ela é chamada de forma síncrona ou assíncrona a partir de `GL2JNILib.init()`.
2. Caso confirmada a escrita assíncrona, um patch nativo (não apenas smali) que force `m_iMode = 0` antes do primeiro `step()`, ou que sincronize via mutex/flag "boot pronto", é a correção estrutural correta — não um `sleep` arbitrário.
3. Esse bloqueio não impediu a captura da amostra real de #441 (ver `A04_JNI_RUNTIME_BOUND.md`), pois o log de `StorageUtil` ocorre antes deste ponto na inicialização da activity. Resolver esta corrida é necessário apenas para alcançar fluxo de gameplay real (texturas, DAT, etc.), não para o gate de bytes de R1/caminho já cumprido.
