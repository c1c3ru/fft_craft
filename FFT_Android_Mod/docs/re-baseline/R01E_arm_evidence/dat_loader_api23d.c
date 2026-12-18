/* EXPERIMENTO R01E (rotulado, fora do repo): loader para API 23 (sem RESERVED_ADDRESS_RECURSIVE).
 * Pre-requisito: libgl2jni.so ja carregada (smali). Reserva uma regiao PROT_NONE adjacente a
 * libgl2jni.so e carrega libfftdat.so nela; o adaptador (inalterado) valida a distancia do BL. */
#include <android/dlext.h>
#include <android/log.h>
#include <dlfcn.h>
#include <jni.h>
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <sys/mman.h>
#define L(...) __android_log_print(ANDROID_LOG_INFO, "FFT_DAT", __VA_ARGS__)
JNIEXPORT jint JNICALL JNI_OnLoad(JavaVM *vm, void *reserved) {
    (void)vm; (void)reserved;
    FILE *f = fopen("/proc/self/maps", "r");
    if (!f) return JNI_ERR;
    char line[512], me[400] = "";
    uintptr_t lo = (uintptr_t)-1, hi = 0;
    while (fgets(line, sizeof line, f)) {
        unsigned long a, b;
        if (sscanf(line, "%lx-%lx", &a, &b) != 2) continue;
        char *p = strstr(line, "/libgl2jni.so");
        if (p) { if (a < lo) lo = a; if (b > hi) hi = b; }
        p = strstr(line, "/libfftloader.so");
        if (p && !me[0]) {
            char *s = strchr(line, '/');
            if (s) { strncpy(me, s, sizeof me - 1); char *nl = strchr(me, '\n'); if (nl) *nl = 0; }
        }
    }
    fclose(f);
    if (hi == 0 || !me[0]) { L("loader: gl2jni/loader nao encontrado em maps"); return JNI_ERR; }
    char path[420]; strncpy(path, me, sizeof path - 1); path[sizeof path - 1] = 0;
    char *slash = strrchr(path, '/'); if (!slash) return JNI_ERR;
    strcpy(slash + 1, "libfftdat.so");
    const size_t bytes = 4u << 20;
    void *region = mmap((void *)hi, bytes, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (region != (void *)hi) {
        if (region != MAP_FAILED) munmap(region, bytes);
        region = mmap((void *)(lo - bytes), bytes, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        if (region != (void *)(lo - bytes)) { L("loader: sem regiao adjacente"); return JNI_ERR; }
    }
    L("loader: gl2jni=[%lx,%lx) region=%p path=%s", (unsigned long)lo, (unsigned long)hi, region, path);
    android_dlextinfo ext = { .flags = ANDROID_DLEXT_RESERVED_ADDRESS, .reserved_addr = region, .reserved_size = bytes };
    if (!android_dlopen_ext(path, RTLD_NOW | RTLD_LOCAL, &ext)) {
        L("load failed: %s", dlerror()); return JNI_ERR;
    }
    return JNI_VERSION_1_6;
}
