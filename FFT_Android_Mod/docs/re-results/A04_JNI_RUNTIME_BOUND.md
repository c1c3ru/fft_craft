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

**Método:** o próprio app já chama `StorageUtil.GetIntPath()`/`GetExt1Path()` dentro de `StorageUtil.Init()` e já loga o resultado via `LOG.i("StorageUtil", ...)` — mas a classe `com.yox_project.silver_arrow.LOG` tem um killswitch estático (`m_isOutput`) fixado em `false` na build de produção, que torna `LOG.i/d/e/w` no-op. Não foi necessário instrumentar nenhuma chamada nova: bastou inverter essa constante (`const/4 v0, 0x0` → `0x1` em `LOG.smali`, método `<clinit>`) para destravar o log nativo já existente do próprio app. Nenhuma lógica funcional foi alterada.

**Resultado capturado via `adb logcat` (tag `StorageUtil`, nível `I`), chamada real em `Context` de produção, sem bypass de regra do app:**

```
I/StorageUtil: internal   path = [/data/user/0/com.square_enix.android_googleplay.FFT_en2/files]
I/StorageUtil: external 1 path = [/storage/emulated/0/Android/data/com.square_enix.android_googleplay.FFT_en2/files]
I/StorageUtil: external 2 path = [/sdcard]
```

| Fonte | Caminho real (ASCII, sem surrogate) | B (bytes mod. UTF-8) | B + 6 + 11 + 1 | Limite 260 |
|---|---|---|---|---|
| `GetIntPath()` | `/data/user/0/com.square_enix.android_googleplay.FFT_en2/files` | 61 | 79 | OK, folga de 181 bytes |
| `GetExt1Path()` | `/storage/emulated/0/Android/data/com.square_enix.android_googleplay.FFT_en2/files` | 81 | 99 | OK, folga de 161 bytes |

Ambos os caminhos reais do dispositivo ficam bem dentro do limite de 242 bytes (B) / 260 bytes (total) documentado acima — **nenhum overflow observado nesta amostra real**. A folga é grande (161–181 bytes) porque o nome de pacote `com.square_enix.android_googleplay.FFT_en2` é relativamente curto; um pacote com nome mais longo, ou um usuário secundário (`/data/user/<N>/...` com N de múltiplos dígitos), reduziria essa folga, mas não chegaria perto do limite nos esquemas de path padrão do Android.

**Limitação:** o app trava logo em seguida (bug nativo pré-existente e não relacionado, ver issue de corrida em `AppEngine_FrameStep()` — não é causado por nenhuma mudança deste repositório) antes de qualquer fluxo de gameplay real que pudesse variar esses caminhos (ex.: external SD card removível com ponto de montagem mais longo, ou Android com `/storage/emulated/0` substituído por caminho de usuário gerenciado/work profile). Esta amostra cobre o caso comum (usuário 0, armazenamento interno padrão); não cobre every storage topology possível.

A04 passa a ter **1 dispositivo real amostrado, 2 valores de caminho reais capturados** (`GetIntPath`, `GetExt1Path`), ambos dentro do limite documentado. Ainda `in_progress` para cobertura de topologias de storage alternativas (SD card externo, multi-usuário, work profile).
