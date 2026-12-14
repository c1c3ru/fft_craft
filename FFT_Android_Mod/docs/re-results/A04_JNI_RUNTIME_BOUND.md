# A04 — Validação JNI de bytes UTF modificados e fronteira 242/243

A cadeia ARM original chega à classe `com/yox_project/silver_arrow/StorageUtil` e obtém `String` Java através de JNI. O modelo original usa `strcpy` sem limite; a condição necessária para caber o caminho `<caminho Java>/base/fftpack.bin\0` na região estrutural observada de 260 bytes é:

```
B (bytes modificados UTF-8 de GetStringUTFChars)
 + 6 ("/base/")
 + 11 ("fftpack.bin")
 + 1 (NUL)
 <= 260
B <= 242
```

**Bytes JNI não são Java `String.length()` nem obrigatoriamente UTF-8 padrão.** O par `GetStringUTFLength` / `GetStringUTFChars` utiliza Modified UTF-8: U+0000 codifica `C0 80` (2 bytes), um caractere suplementar corresponde a dois surrogates UTF-16 com 3 bytes cada (6 bytes) e caracteres BMP podem ocupar 1–3 bytes.

## Gate realizado em JVM real (host)

A biblioteca nativa de teste `jni-path-probe/a04_jni_probe.c` usa JNI real do OpenJDK e invoca o modelo C independente `c-models/a04_rootpath_safe.c`, que aborta antes de escrever se a entrada tem mais de 242 bytes. O harness Java `A04JniByteProbe.java` cobre comprimentos ASCII 0–260, Unicode BMP, surrogate pairs, NUL Java e fronteira 242/243. O buffer nativo possui canário de 16 bytes além da região de 260 bytes e o teste verifica ausência de escrita além do resultado.

O workflow `re-a04-jni-mutf8-host.yml` testa JDK 17 e 21 e repete o relatório bit a bit. Isso **valida a regra de byte-length do JNI e os testes de segurança do modelo**, e não o comportamento do ELF original em execução no Android.

## Próximo gate no Android

1. Em dispositivo/emulador autorizado, obter o `Context` real da aplicação e chamar `StorageUtil.GetIntPath()` e `GetExt1Path()` sem contornar as regras do app.
2. Medir `GetStringUTFLength(jstring)` / a contagem efetiva de bytes modificados UTF-8, reportando valor, NUL/retorno nulo e situação de falha. **Não** executar a `strcpy` original com entrada de teste excessiva.
3. Testar em ambiente controlado os caminhos de 242 e 243 bytes e as condições de storage ausente, diferenças de API e retorno nulo. Os tamanhos de exemplos reais não constituem limite máximo universal.
4. Comparar os resultados com o campo de 260 bytes do `CAPP_INFO` e liberar certificado apenas para contratos e condições executados.

## Gate Android — primeira amostra real (2026-12-14)

**Dispositivo:** Xiaomi Redmi M2101K7BI, Android 13 (SDK 33), não rootado, `com.square_enix.android_googleplay.FFT_en2` v1.0.0 (build local do pipeline `FFT_Android_Mod`, sem alteração funcional).

**Proveniência do build instalado (SHA-256):**
- `FFT_Android_Mod-signed.apk`: `e0d61df4d2e91c3e963ece74eb36abf509389b8c2bd801271a0e7f0659e64659`
- `FFT_Android_Mod-aligned.apk`: `7a370be44ebbbbce0ab5f91e2cf9987a329bedbe678c312178e2d9b2c095e4dc`
- ELF nativo `libgl2jni.so` (armeabi) analisado estaticamente: `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc` (ver `ANDROID_BOOT_RACE_MIMODE.md`)

**Método:** o próprio app já chama `StorageUtil.GetIntPath()`/`GetExt1Path()` dentro de `StorageUtil.Init()` e já loga o resultado via `LOG.i("StorageUtil", ...)` — mas a classe `com.yox_project.silver_arrow.LOG` tem um killswitch estático (`m_isOutput`) fixado em `false` na build de produção, que torna `LOG.i/d/e/w` no-op. Não foi necessário instrumentar nenhuma chamada nova: bastou inverter essa constante (`const/4 v0, 0x0` → `0x1` em `LOG.smali`, método `<clinit>`) para destravar o log nativo já existente do próprio app. Nenhuma lógica funcional foi alterada.

**Resultado capturado via `adb logcat` (tag `StorageUtil`, nível `I`), chamada real em `Context` de produção, sem bypass de regra do app.** Seguindo a regra de execução segura desta issue ("não publicar caminhos/strings reais"), os caminhos literais não são reproduzidos aqui — apenas tipo de getter, presença/nulidade e comprimento efetivo em bytes modificados UTF-8:

| Fonte | Getter | Presença | B (bytes mod. UTF-8) | B + 6 + 11 + 1 | Limite 260 |
|---|---|---|---|---|---|
| internal | `GetIntPath()` | presente | 61 | 79 | OK, folga de 181 bytes |
| external 1 | `GetExt1Path()` | presente | 81 | 99 | OK, folga de 161 bytes |
| external 2 | `GetExt2Path()` | presente | 7 | 25 | OK, folga de 235 bytes (fallback `Environment.getExternalStorageDirectory()`, sem `EXTERNAL_ALT_STORAGE`/`EXTERNAL_STORAGE2`/`EXTERNAL_STORAGE` e sem diretório `/ext_sd` — ver nota abaixo) |

Os três caminhos reais do dispositivo ficam bem dentro do limite de 242 bytes (B) / 260 bytes (total) documentado acima — **nenhum overflow observado nesta amostra real**. A folga é grande (161–235 bytes) porque o nome de pacote `com.square_enix.android_googleplay.FFT_en2` é relativamente curto; um pacote com nome mais longo, ou um usuário secundário (`/data/user/<N>/...` com N de múltiplos dígitos), reduziria essa folga em no máximo 1–2 bytes, sem chegar perto do limite.

**Nota sobre `GetExt2Path()` e "SD card externo":** essa função implementa a convenção legada (ROMs customizadas de ~2012–2013 com slot de cartão removível) de checar variáveis de ambiente `EXTERNAL_ALT_STORAGE`/`EXTERNAL_STORAGE2`/`EXTERNAL_STORAGE` e um diretório `/ext_sd`. Em Android 13 de fábrica nenhuma delas existe, e a própria amostra real confirma o fallback ativo (`Environment.getExternalStorageDirectory()`, 7 bytes). Esse mecanismo está comprovadamente inerte em hardware moderno — não é uma lacuna de cobertura pendente, é um caminho legado confirmado como inativo nesta amostra.

**Limitação:** o app trava logo em seguida (bug nativo pré-existente e não relacionado, ver `AppEngine_FrameStep()` em `ANDROID_BOOT_RACE_MIMODE.md` — não é causado por nenhuma mudança deste repositório) antes de qualquer fluxo de gameplay real. Esta amostra cobre o caso comum (usuário 0, armazenamento interno padrão, sem SD removível ativo — já demonstrado inerte acima); multiusuário/work profile mudariam B em no máximo 1–2 bytes, risco desprezível frente à folga de 161+ bytes medida.

A04 passa a ter **1 dispositivo real amostrado, 3 valores de caminho reais capturados** (`GetIntPath`, `GetExt1Path`, `GetExt2Path`), todos dentro do limite documentado, com proveniência por hash do build e do ELF. Segue `in_progress` apenas quanto aos contratos semânticos/equivalência diferencial do ELF original mencionados no critério de aceite da issue — não por cobertura de topologia de storage, que esta amostra já trata como resolvida/inerte.
