/* O jogo fechava sozinho ao trocar de música (Xiaomi, 29/12/2026: SIGSEGV na
 * thread AudioTrack, em ov_read, com vorbis_info nulo).
 *
 * CB_for_Stream decodifica a música na thread do som; Stream_Unload a fecha na
 * thread do jogo. O jogo só consulta um aviso "estou lendo" (canal+0x54) antes
 * de fechar: se o som entrar logo depois da consulta, ov_read usa memória que
 * ov_clear está liberando. Aqui ler, abrir e fechar a mesma música passam a
 * esperar um pelo outro. Depois de fechada, ov_read devolve erro e o próprio
 * callback do jogo para o tocador.
 *
 * Destruir o tocador NÃO pode ficar sob a trava: o Android espera ali a thread
 * do som, que poderia estar esperando a trava. */
#include "dat_music.h"
#include "splice_runtime.h"
#include <pthread.h>
#include <string.h>

extern int original_music_decode(void *, signed char *, int, long long,
                                 long long, int *)
    __asm__("_ZN17CSOUND_LOADER_OGG6DecodeEPaixxPi");
extern int original_music_open(void *, char *, unsigned char *, unsigned,
                               unsigned)
    __asm__("_ZN17CSOUND_LOADER_OGG4OpenEPcPhjj");
extern void original_music_unmap(void *) __asm__("_ZN14COggMemMapFile5CloseEv");
extern int original_music_clear(void *) __asm__("ov_clear");

/* Campos de CSOUND_LOADER_OGG. */
enum { MAP = 8, VORBIS = 0x820 };

/* Uma trava por música, para que carregar um efeito não segure a que toca.
 * Duas músicas na mesma trava só esperam um pouco mais: nenhuma função daqui
 * pega duas. */
static pthread_mutex_t locks[16] = {
    [0 ... 15] = PTHREAD_MUTEX_INITIALIZER
};

static pthread_mutex_t *lock_of(const void *loader) {
    uintptr_t p = (uintptr_t)loader;
    pthread_mutex_t *lock = &locks[(p >> 4 ^ p >> 8 ^ p >> 12) & 15];
    pthread_mutex_lock(lock);
    return lock;
}

int fft_music_decode(void *loader, signed char *out, int size,
                     long long loop_in, long long loop_out, int *looped) {
    pthread_mutex_t *lock = lock_of(loader);
    int bytes = original_music_decode(loader, out, size, loop_in, loop_out,
                                      looped);
    pthread_mutex_unlock(lock);
    return bytes;
}

int fft_music_open(void *loader, char *path, unsigned char *data,
                   unsigned offset, unsigned size) {
    pthread_mutex_t *lock = lock_of(loader);
    int ok = original_music_open(loader, path, data, offset, size);
    pthread_mutex_unlock(lock);
    return ok;
}

/* Close desfaz o mapa do arquivo e depois chama ov_clear. Os dois passos ficam
 * sob a mesma trava, na mesma ordem; Close então vê a música já limpa e pula
 * a segunda chamada. */
void fft_music_unmap(void *map) {
    char *loader = (char *)map - MAP;
    void *source;
    pthread_mutex_t *lock = lock_of(loader);
    original_music_unmap(map);
    memcpy(&source, loader + VORBIS, sizeof source);
    if (source) {
        original_music_clear(loader + VORBIS);
        memset(loader + VORBIS, 0, sizeof source);
    }
    pthread_mutex_unlock(lock);
}

/* Close sem mapa aberto: só resta ov_clear. */
int fft_music_clear(void *vorbis) {
    pthread_mutex_t *lock = lock_of((char *)vorbis - VORBIS);
    int result = original_music_clear(vorbis);
    pthread_mutex_unlock(lock);
    return result;
}

int fft_music_install(uintptr_t base) {
    const struct { uintptr_t site, original, hook; } calls[] = {
        {0xbb664, (uintptr_t)original_music_decode, (uintptr_t)fft_music_decode},
        {0xbc63c, (uintptr_t)original_music_decode, (uintptr_t)fft_music_decode},
        {0xbc770, (uintptr_t)original_music_decode, (uintptr_t)fft_music_decode},
        {0xbc6c4, (uintptr_t)original_music_open, (uintptr_t)fft_music_open},
        {0xbc7f8, (uintptr_t)original_music_open, (uintptr_t)fft_music_open},
        {0xbd4b4, (uintptr_t)original_music_unmap, (uintptr_t)fft_music_unmap},
        {0xbd4a0, (uintptr_t)original_music_clear, (uintptr_t)fft_music_clear},
    };
    const unsigned count = sizeof calls / sizeof *calls;
    for (unsigned i = 0; i < count; i++)
        if (!fft_splice_bytes_match_expected_bl(base + calls[i].site,
                                                calls[i].original)) return -1;
    for (unsigned i = 0; i < count; i++)
        if (fft_splice_patch_bl(base + calls[i].site, calls[i].original,
                                calls[i].hook)) return -1;
    return 0;
}
