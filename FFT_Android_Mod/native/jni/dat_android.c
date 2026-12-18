/* ARM32 adapter for the pinned Android test build. Keep autosave and other
 * destination types on their own paths. No assumptions about cache extents. */
#include "decode_record.h"
#include "dat_menu.h"
#ifdef FFT_DIAG
#include "dat_diag.h"
#endif
#include "splice_runtime.h"
#include <android/log.h>
#include <fcntl.h>
#include <jni.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#define LOG(...) __android_log_print(ANDROID_LOG_INFO, "FFT_DAT", __VA_ARGS__)
extern struct work_memory {
    uintptr_t allocation, aligned;
    uint32_t kib;
} m_WorkMem;
extern int original_decode(void *, int, void *, unsigned)
    __asm__("_ZN9CFILE_DAT6DecodeEiPhi");

static int read_exact(int fd, void *out, size_t size, uint32_t pos) {
    unsigned char *p = out;
    while (size) {
        ssize_t n = pread(fd, p, size, pos);
        if (n <= 0) return 0;
        size -= n;
        p += n;
        pos += n;
    }
    return 1;
}

/* Use an independent file descriptor and a private input allocation. The
 * game's current window may cover only a subset of the DAT. */
static int read_record(int fd, uint32_t index, void *dst, size_t capacity) {
    struct stat st;
    uint32_t header[8], entry[4];
    if (fstat(fd, &st) || st.st_size < 32 ||
        !read_exact(fd, header, sizeof header, 0)) return -1;
    uint32_t size = st.st_size, table = header[2], count = header[3];
    if (size != 22024016 || count != 1269 || table < 32 || table > size || count > (size-table)/16 ||
        index >= count || !read_exact(fd, entry, 16, table + index*16)) return -1;
    uint32_t offset = entry[0], n = entry[1];
    if (offset < 32 || offset > size || n < 16 || n > size-offset ||
        (offset < table+count*16 && offset+n > table)) return -1;
    void *record = malloc(n);
    if (!record) return -1;
    int result = -1;
    size_t written = 0;
    if (read_exact(fd, record, n, offset) &&
        fft_decode_record(record, n, n, dst, capacity, 0, &written) == FFT_DECODE_OK)
        result = (int)written;
    free(record);
    return result;
}

static uintptr_t game_base;

static int is_g2d(void *dat) {
    if (!dat) return 0;
    const char *path = (const char *)dat + 0x18;
    size_t len = strnlen(path, 256);
    const char suffix[] = "/base/g2d.dat";
    return len < 256 && len >= sizeof suffix-1 &&
        !strcmp(path+len-(sizeof suffix-1), suffix);
}

static int decode_g2d(void *dat, int index, void *dst, size_t capacity,
                      uintptr_t caller) {
    const char *path = (const char *)dat + 0x18;
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) { LOG("open failed index=%d", index); return -1; }
    int record = menu_record(caller, index);
    int result = read_record(fd, record, dst, capacity);
    close(fd);
    LOG("caller=%x index=%d record=%d capacity=%u result=%d", (unsigned)caller, index, record, (unsigned)capacity, result);
    return result;
}

static int decode(void *dat, int index, void *dst, unsigned mode) {
    const struct work_memory work = m_WorkMem;
    if (mode > 9 || (uintptr_t)dst != work.aligned)
        return original_decode(dat, index, dst, mode);
    if (!dat || !dst || index < 0 || !work.allocation ||
        work.aligned - work.allocation > 63 || (work.aligned & 63) ||
        !work.kib || work.kib > INT32_MAX/1024) return -1;
    if (!is_g2d(dat)) return original_decode(dat, index, dst, mode);
    uintptr_t caller = (uintptr_t)__builtin_return_address(0) - game_base;
    return decode_g2d(dat, index, dst, work.kib*1024, caller);
}

#ifdef FFT_RAW_BOUNDED
int fft_dat_decode_raw(void *dat, int index, void *dst, unsigned mode,
                       uintptr_t caller) {
    /* Both BLs get dst directly from RAW_GetBuf (0xaf118). Its allocation
     * is 0x20000 bytes (0xaf5b0), offset zero; never use m_WorkMem's size. */
    if ((caller != 0x2afeec && caller != 0x2aff7c) || mode > 9 || !is_g2d(dat))
        return original_decode(dat, index, dst, mode);
    if (!dst || index < 0) return -1;
    return decode_g2d(dat, index, dst, 0x20000, caller);
}
#endif

/* Observe the existing sprite loader. Preserve its return and arguments. */
extern int original_sprite(void *, char *, unsigned char *, unsigned, unsigned, int)
    __asm__("_ZN12CEGL2_SPRITE9LoadBeginEPcPhjji");
static int sprite(void *self, char *name, unsigned char *data, unsigned a,
                  unsigned b, int c) {
    int result = original_sprite(self, name, data, a, b, c);
    LOG("main sprite LoadBegin result=%d", result);
    return result;
}

JNIEXPORT jint JNICALL JNI_OnLoad(JavaVM *vm, void *reserved) {
    (void)vm; (void)reserved;
    /* Direct calls passing the result of CWORK_MEM::Get. */
    static const uintptr_t sites[] = {0x2af4ec,0x2af6c4,0x2afa70,0x2b00c0,
        0x2b3e28,0x2b5654,0x2b5f7c,0x2b6a24,0x2bc23c,0x2c5958,0x2c5a38,
        0x2c75c0};
    uintptr_t base = fft_splice_resolve_image_base((void *)original_decode);
    if (!base || (uintptr_t)original_decode != base+0xb6e70 ||
        (uintptr_t)&m_WorkMem != base+0x19db1d0) {
        LOG("unexpected reference library"); return JNI_ERR;
    }
    game_base = base;
    for (unsigned i=0; i<sizeof sites/sizeof *sites; i++) {
        if (fft_splice_patch_bl(base+sites[i], (uintptr_t)original_decode,
                                (uintptr_t)decode)) {
            LOG("integration failed at %x, distance %d", (unsigned)sites[i],
                (int)((uintptr_t)decode-(base+sites[i])));
            return JNI_ERR;
        }
    }
    if (fft_splice_patch_bl(base+0x2b5f4c, (uintptr_t)original_sprite,
                            (uintptr_t)sprite)) return JNI_ERR;
#ifdef FFT_DIAG
    fft_diag_install(base);
#endif
    LOG("bounded g2d decoder ready");
    return JNI_VERSION_1_6;
}
