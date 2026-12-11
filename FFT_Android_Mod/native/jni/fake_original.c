/* Biblioteca falsa usada só pelo teste de host
 * (docs/re-tools/test_t32_native_build_scaffold.py): exporta os
 * mesmos 12 símbolos JNI que a libgl2jni.so real exporta, registra
 * cada chamada recebida (contagem + últimos argumentos) e devolve
 * valores fixos e conhecidos nas duas funções com retorno. Nunca é
 * compilada para Android nem entra em native/CMakeLists.txt como
 * alvo Android -- existe só pra provar que gl2jni_shim.c encaminha
 * de verdade (args e retorno corretos), não pra representar o
 * comportamento real do motor.
 */
#include "host_jni_compat.h"
#include "fake_original.h"

static FftFakeSnapshot g_state;

void fft_fake_reset(void) {
    FftFakeSnapshot zero = {0};
    g_state = zero;
}

void fft_fake_snapshot(FftFakeSnapshot *out) {
    *out = g_state;
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_dialogOnClose(JNIEnv *env, jclass clazz,
                                                             jint which) {
    (void)env;
    (void)clazz;
    g_state.call_count_dialogOnClose++;
    g_state.last_dialogOnClose_which = which;
}

JNIEXPORT jint JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_getCommand(JNIEnv *env, jclass clazz) {
    (void)env;
    (void)clazz;
    g_state.call_count_getCommand++;
    return FFT_FAKE_GET_COMMAND_SENTINEL;
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_init(JNIEnv *env, jclass clazz, jint width,
                                                   jint height) {
    (void)env;
    (void)clazz;
    g_state.call_count_init++;
    g_state.last_init_width = width;
    g_state.last_init_height = height;
}

JNIEXPORT jint JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_isExit(JNIEnv *env, jclass clazz) {
    (void)env;
    (void)clazz;
    g_state.call_count_isExit++;
    return FFT_FAKE_IS_EXIT_SENTINEL;
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_onDestroy(JNIEnv *env, jclass clazz) {
    (void)env;
    (void)clazz;
    g_state.call_count_onDestroy++;
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_onKeyEvent(JNIEnv *env, jclass clazz,
                                                          jint key) {
    (void)env;
    (void)clazz;
    g_state.call_count_onKeyEvent++;
    g_state.last_onKeyEvent_key = key;
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_onPause(JNIEnv *env, jclass clazz) {
    (void)env;
    (void)clazz;
    g_state.call_count_onPause++;
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_onResume(JNIEnv *env, jclass clazz) {
    (void)env;
    (void)clazz;
    g_state.call_count_onResume++;
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_onTouchEvent(JNIEnv *env, jclass clazz,
                                                            jint action, jint id,
                                                            jfloat x, jfloat y,
                                                            jint pointerCount) {
    (void)env;
    (void)clazz;
    g_state.call_count_onTouchEvent++;
    g_state.last_onTouchEvent_action = action;
    g_state.last_onTouchEvent_id = id;
    g_state.last_onTouchEvent_x = x;
    g_state.last_onTouchEvent_y = y;
    g_state.last_onTouchEvent_pointerCount = pointerCount;
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_setAccelerometerValue(JNIEnv *env,
                                                                    jclass clazz, jfloat x,
                                                                    jfloat y, jfloat z) {
    (void)env;
    (void)clazz;
    g_state.call_count_setAccelerometerValue++;
    g_state.last_accel_x = x;
    g_state.last_accel_y = y;
    g_state.last_accel_z = z;
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_setBatteryLevel(JNIEnv *env, jclass clazz,
                                                               jint level) {
    (void)env;
    (void)clazz;
    g_state.call_count_setBatteryLevel++;
    g_state.last_battery_level = level;
}

JNIEXPORT void JNICALL
Java_com_square_1enix_FFT_1Android_GL2JNILib_step(JNIEnv *env, jclass clazz) {
    (void)env;
    (void)clazz;
    g_state.call_count_step++;
}
