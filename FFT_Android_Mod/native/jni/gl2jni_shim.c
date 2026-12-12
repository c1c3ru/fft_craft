/* T32 "fronteira zero": shim JNI que encaminha os 12 métodos nativos
 * declarados em src/smali/com/square_enix/FFT_Android/GL2JNILib.smali
 * integralmente para a libgl2jni.so original, sem reimplementar uma
 * única instrução de lógica do jogo. Prova só duas coisas:
 *
 *   1. Um build NDK/CMake a partir de fonte próprio produz uma .so
 *      exportando exatamente os mesmos 12 símbolos JNI que o smali
 *      exige, para as ABIs que o projeto já usa (armeabi-v7a, x86).
 *   2. O encaminhamento em si (dlopen/dlsym uma vez, chamar pelo
 *      ponteiro resolvido, falhar explicitamente se um símbolo
 *      faltar) funciona -- verificado no host contra uma biblioteca
 *      falsa com os mesmos 12 símbolos (native/jni/fake_original.c).
 *
 * NÃO verificado aqui: execução dentro do APK real num dispositivo
 * (precisa de JVM/Activity Android); essa .so também NÃO está ligada
 * ao app ainda -- isso é T33/T34. Ver
 * docs/re-baseline/T32_NATIVE_BUILD_SCAFFOLD.md.
 */
#ifdef __ANDROID__
#include <jni.h>
#else
#include "host_jni_compat.h"
#endif

#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#include "splice_runtime.h"
#include "splice_t33_getslformat.h"
#include "splice_t33_play.h"
#include "splice_t33_stop.h"

#ifndef FFT_GL2JNI_ORIGINAL_LIB_DEFAULT
#define FFT_GL2JNI_ORIGINAL_LIB_DEFAULT "libgl2jni_orig.so"
#endif

typedef void (*fn_dialogOnClose_t)(JNIEnv *, jclass, jint);
typedef jint (*fn_getCommand_t)(JNIEnv *, jclass);
typedef void (*fn_init_t)(JNIEnv *, jclass, jint, jint);
typedef jint (*fn_isExit_t)(JNIEnv *, jclass);
typedef void (*fn_onDestroy_t)(JNIEnv *, jclass);
typedef void (*fn_onKeyEvent_t)(JNIEnv *, jclass, jint);
typedef void (*fn_onPause_t)(JNIEnv *, jclass);
typedef void (*fn_onResume_t)(JNIEnv *, jclass);
typedef void (*fn_onTouchEvent_t)(JNIEnv *, jclass, jint, jint, jfloat, jfloat, jint);
typedef void (*fn_setAccelerometerValue_t)(JNIEnv *, jclass, jfloat, jfloat, jfloat);
typedef void (*fn_setBatteryLevel_t)(JNIEnv *, jclass, jint);
typedef void (*fn_step_t)(JNIEnv *, jclass);

static struct {
    void *handle;
    int resolved;
    fn_dialogOnClose_t dialogOnClose;
    fn_getCommand_t getCommand;
    fn_init_t init;
    fn_isExit_t isExit;
    fn_onDestroy_t onDestroy;
    fn_onKeyEvent_t onKeyEvent;
    fn_onPause_t onPause;
    fn_onResume_t onResume;
    fn_onTouchEvent_t onTouchEvent;
    fn_setAccelerometerValue_t setAccelerometerValue;
    fn_setBatteryLevel_t setBatteryLevel;
    fn_step_t step;
} g_original;

#define FFT_SHIM_RESOLVE(field, symbol)                                   \
    do {                                                                  \
        g_original.field = (void *)dlsym(g_original.handle, symbol);      \
        if (!g_original.field) {                                         \
            fprintf(stderr,                                               \
                    "gl2jni_shim: missing symbol '%s' in original lib\n", \
                    symbol);                                              \
            abort();                                                      \
        }                                                                  \
    } while (0)

/* T33 (4o passo): instalacao do splice e opt-in explicito via
 * variavel de ambiente -- ligada ao gl2jni_shim desde T32 "fronteira
 * zero", esta funcao continua sendo um no-op (delegacao 100%) a
 * menos que FFT_SPLICE_ENABLE_T33_GETSLFORMAT esteja definida e nao
 * seja "0"/vazia. Nunca aborta o processo se a instalacao falhar --
 * ver docs/re-baseline/T33_SHIM_SPLICE_INTEGRATION_PRD.md secao 5. */
static void fft_shim_maybe_install_splice(void) {
    const char *flag = getenv("FFT_SPLICE_ENABLE_T33_GETSLFORMAT");
    if (!flag || !flag[0] || flag[0] == '0') {
        return;
    }
    uintptr_t base = fft_splice_resolve_image_base((const void *)g_original.init);
    if (!base) {
        fprintf(stderr, "gl2jni_shim: splice: could not resolve original image base\n");
        return;
    }
    if (fft_splice_install_getslformat(base) == 0) {
        fprintf(stderr, "gl2jni_shim: splice: GetSLFormat installed at base %p\n",
                (void *)base);
    } else {
        fprintf(stderr,
                "gl2jni_shim: splice: GetSLFormat NOT installed (guard rejected or "
                "unsupported architecture) -- continuing fully delegated\n");
    }
}

/* T33 (4o passo, 2a fatia): mesmo portao opt-in, pro alvo Stop
 * (passo 2 de T33 -- chamadas externas reais, sem vtable). Ver
 * docs/re-baseline/T33_SHIM_SPLICE_INTEGRATION_PRD.md secao 8. */
static void fft_shim_maybe_install_splice_stop(void) {
    const char *flag = getenv("FFT_SPLICE_ENABLE_T33_STOP");
    if (!flag || !flag[0] || flag[0] == '0') {
        return;
    }
    uintptr_t base = fft_splice_resolve_image_base((const void *)g_original.init);
    if (!base) {
        fprintf(stderr, "gl2jni_shim: splice: could not resolve original image base\n");
        return;
    }
    if (fft_splice_install_stop(base) == 0) {
        fprintf(stderr, "gl2jni_shim: splice: Stop installed at base %p\n", (void *)base);
    } else {
        fprintf(stderr,
                "gl2jni_shim: splice: Stop NOT installed (guard rejected or "
                "unsupported architecture) -- continuing fully delegated\n");
    }
}

/* T33 (4o passo, 3a fatia): mesmo portao opt-in, pro alvo Play
 * (passo 3 de T33 -- chamada indireta via vtable, dois call sites).
 * Ver docs/re-baseline/T33_SHIM_SPLICE_INTEGRATION_PRD.md secao 11. */
static void fft_shim_maybe_install_splice_play(void) {
    const char *flag = getenv("FFT_SPLICE_ENABLE_T33_PLAY");
    if (!flag || !flag[0] || flag[0] == '0') {
        return;
    }
    uintptr_t base = fft_splice_resolve_image_base((const void *)g_original.init);
    if (!base) {
        fprintf(stderr, "gl2jni_shim: splice: could not resolve original image base\n");
        return;
    }
    if (fft_splice_install_play(base) == 0) {
        fprintf(stderr, "gl2jni_shim: splice: Play installed at base %p\n", (void *)base);
    } else {
        fprintf(stderr,
                "gl2jni_shim: splice: Play NOT installed (guard rejected or "
                "unsupported architecture) -- continuing fully delegated\n");
    }
}

/* Não é thread-safe de propósito -- GL2JNILib já é chamada de um
 * único thread de render pelo app original (GL2JNIView), e tornar
 * isto thread-safe por construção pertence à integração real em
 * T33/T34, não a este scaffold. */
static void fft_shim_resolve_original(void) {
    if (g_original.resolved) {
        return;
    }
    const char *path = getenv("FFT_GL2JNI_ORIGINAL_LIB");
    if (!path || !path[0]) {
        path = FFT_GL2JNI_ORIGINAL_LIB_DEFAULT;
    }
    g_original.handle = dlopen(path, RTLD_NOW);
    if (!g_original.handle) {
        fprintf(stderr, "gl2jni_shim: dlopen('%s') failed: %s\n", path,
                dlerror());
        abort();
    }
    FFT_SHIM_RESOLVE(dialogOnClose,
                      "Java_com_square_1enix_FFT_1Android_GL2JNILib_dialogOnClose");
    FFT_SHIM_RESOLVE(getCommand,
                      "Java_com_square_1enix_FFT_1Android_GL2JNILib_getCommand");
    FFT_SHIM_RESOLVE(init, "Java_com_square_1enix_FFT_1Android_GL2JNILib_init");
    FFT_SHIM_RESOLVE(isExit, "Java_com_square_1enix_FFT_1Android_GL2JNILib_isExit");
    FFT_SHIM_RESOLVE(onDestroy,
                      "Java_com_square_1enix_FFT_1Android_GL2JNILib_onDestroy");
    FFT_SHIM_RESOLVE(onKeyEvent,
                      "Java_com_square_1enix_FFT_1Android_GL2JNILib_onKeyEvent");
    FFT_SHIM_RESOLVE(onPause, "Java_com_square_1enix_FFT_1Android_GL2JNILib_onPause");
    FFT_SHIM_RESOLVE(onResume, "Java_com_square_1enix_FFT_1Android_GL2JNILib_onResume");
    FFT_SHIM_RESOLVE(onTouchEvent,
                      "Java_com_square_1enix_FFT_1Android_GL2JNILib_onTouchEvent");
    FFT_SHIM_RESOLVE(setAccelerometerValue,
                      "Java_com_square_1enix_FFT_1Android_GL2JNILib_setAccelerometerValue");
    FFT_SHIM_RESOLVE(setBatteryLevel,
                      "Java_com_square_1enix_FFT_1Android_GL2JNILib_setBatteryLevel");
    FFT_SHIM_RESOLVE(step, "Java_com_square_1enix_FFT_1Android_GL2JNILib_step");
    g_original.resolved = 1;

    fft_shim_maybe_install_splice();
    fft_shim_maybe_install_splice_stop();
    fft_shim_maybe_install_splice_play();
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_dialogOnClose(JNIEnv *env, jclass clazz,
                                                             jint which) {
    fft_shim_resolve_original();
    g_original.dialogOnClose(env, clazz, which);
}

JNIEXPORT jint JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_getCommand(JNIEnv *env, jclass clazz) {
    fft_shim_resolve_original();
    return g_original.getCommand(env, clazz);
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_init(JNIEnv *env, jclass clazz, jint width,
                                                   jint height) {
    fft_shim_resolve_original();
    g_original.init(env, clazz, width, height);
}

JNIEXPORT jint JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_isExit(JNIEnv *env, jclass clazz) {
    fft_shim_resolve_original();
    return g_original.isExit(env, clazz);
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_onDestroy(JNIEnv *env, jclass clazz) {
    fft_shim_resolve_original();
    g_original.onDestroy(env, clazz);
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_onKeyEvent(JNIEnv *env, jclass clazz,
                                                          jint key) {
    fft_shim_resolve_original();
    g_original.onKeyEvent(env, clazz, key);
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_onPause(JNIEnv *env, jclass clazz) {
    fft_shim_resolve_original();
    g_original.onPause(env, clazz);
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_onResume(JNIEnv *env, jclass clazz) {
    fft_shim_resolve_original();
    g_original.onResume(env, clazz);
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_onTouchEvent(JNIEnv *env, jclass clazz,
                                                            jint action, jint id,
                                                            jfloat x, jfloat y,
                                                            jint pointerCount) {
    fft_shim_resolve_original();
    g_original.onTouchEvent(env, clazz, action, id, x, y, pointerCount);
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_setAccelerometerValue(JNIEnv *env,
                                                                    jclass clazz, jfloat x,
                                                                    jfloat y, jfloat z) {
    fft_shim_resolve_original();
    g_original.setAccelerometerValue(env, clazz, x, y, z);
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_setBatteryLevel(JNIEnv *env, jclass clazz,
                                                               jint level) {
    fft_shim_resolve_original();
    g_original.setBatteryLevel(env, clazz, level);
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_step(JNIEnv *env, jclass clazz) {
    fft_shim_resolve_original();
    g_original.step(env, clazz);
}
