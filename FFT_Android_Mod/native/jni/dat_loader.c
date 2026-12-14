#include <android/dlext.h>
#include <android/log.h>
#include <dlfcn.h>
#include <jni.h>
#include <sys/mman.h>

/* Keep the test adapter and its game dependency in one linker reservation.
 * The project's ARM BL adapter requires less than 32 MiB between them.
 * ART still loads each library via System.loadLibrary for JNI registration. */
JNIEXPORT jint JNICALL JNI_OnLoad(JavaVM *vm, void *reserved) {
    (void)vm; (void)reserved;
    const size_t bytes = 32u << 20;
    void *region = mmap(NULL, bytes, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (region == MAP_FAILED) return JNI_ERR;
    android_dlextinfo ext = {
        .flags = ANDROID_DLEXT_RESERVED_ADDRESS | ANDROID_DLEXT_RESERVED_ADDRESS_RECURSIVE,
        .reserved_addr = region,
        .reserved_size = bytes
    };
    if (!android_dlopen_ext("libfftdat.so", RTLD_NOW | RTLD_LOCAL, &ext)) {
        __android_log_print(ANDROID_LOG_ERROR, "FFT_DAT", "load failed: %s", dlerror());
        return JNI_ERR;
    }
    return JNI_VERSION_1_6;
}
