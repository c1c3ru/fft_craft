/* Layout C simples (sem tipos JNI) pra ler, via ctypes do Python, o
 * estado acumulado pela biblioteca falsa de native/jni/fake_original.c.
 * Mantido separado de host_jni_compat.h porque o teste em
 * docs/re-tools/test_t32_native_build_scaffold.py não precisa saber
 * nada de JNI, só deste struct. */
#ifndef FFT_FAKE_ORIGINAL_H
#define FFT_FAKE_ORIGINAL_H

#define FFT_FAKE_GET_COMMAND_SENTINEL 777
#define FFT_FAKE_IS_EXIT_SENTINEL 555

typedef struct {
    int call_count_dialogOnClose;
    int last_dialogOnClose_which;

    int call_count_getCommand;

    int call_count_init;
    int last_init_width;
    int last_init_height;

    int call_count_isExit;

    int call_count_onDestroy;

    int call_count_onKeyEvent;
    int last_onKeyEvent_key;

    int call_count_onPause;

    int call_count_onResume;

    int call_count_onTouchEvent;
    int last_onTouchEvent_action;
    int last_onTouchEvent_id;
    float last_onTouchEvent_x;
    float last_onTouchEvent_y;
    int last_onTouchEvent_pointerCount;

    int call_count_setAccelerometerValue;
    float last_accel_x;
    float last_accel_y;
    float last_accel_z;

    int call_count_setBatteryLevel;
    int last_battery_level;

    int call_count_step;
} FftFakeSnapshot;

void fft_fake_reset(void);
void fft_fake_snapshot(FftFakeSnapshot *out);

#endif /* FFT_FAKE_ORIGINAL_H */
