/* Minimal stand-in for <jni.h>, used only when gl2jni_shim.c is
 * compiled for the host (no Android NDK toolchain), where the real
 * NDK jni.h is unavailable. Mirrors the subset of the real JNI ABI
 * this shim actually touches: JNIEnv* and jclass are opaque pointers
 * in both the real header and here, and jint/jfloat are the same fixed
 * C types the JNI spec defines them as (int32_t/float). Never used
 * for the Android build (see native/CMakeLists.txt), which always
 * includes the real NDK <jni.h> instead.
 */
#ifndef FFT_HOST_JNI_COMPAT_H
#define FFT_HOST_JNI_COMPAT_H

#include <stdint.h>

typedef int32_t jint;
typedef float jfloat;
typedef void *JNIEnv;
typedef void *jclass;

#define JNIEXPORT
#define JNICALL

#endif /* FFT_HOST_JNI_COMPAT_H */
