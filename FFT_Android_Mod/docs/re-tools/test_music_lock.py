"""A música não pode ser fechada enquanto a thread do som a decodifica."""
import re
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

try:
    import unicorn
    from unicorn import arm_const as arm
except ImportError:
    unicorn = None

ROOT = Path(__file__).resolve().parents[2]
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"
SOURCE = ROOT / "native/jni/dat_music.c"
DECODE, OPEN, UNMAP, CLEAR = 0xBD740, 0xBD56C, 0xBD414, 0x9E624
CLOSE = range(0xBD474, 0xBD4BC)

# Duas threads, com o mesmo formato do jogo: uma lê, outra fecha e reabre.
RACE = r"""
#define _GNU_SOURCE
#include "dat_music.h"
#include <assert.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
static _Alignas(16) char loader[2824];
static atomic_int reading, overlap, reads, stop, order;
static void **source(void) { return (void **)(loader + 0x820); }
static void touch(void) { if (atomic_load(&reading)) atomic_fetch_add(&overlap, 1); }
int decode(void *l, signed char *o, int n, long long a, long long b, int *p)
    __asm__("_ZN17CSOUND_LOADER_OGG6DecodeEPaixxPi");
int decode(void *l, signed char *o, int n, long long a, long long b, int *p) {
    (void)o; (void)p;
    assert(l == loader && a == -1 && b == 0x123456789LL);
    atomic_store(&reading, 1); usleep(50); atomic_store(&reading, 0);
    atomic_fetch_add(&reads, 1);
    return n;
}
int open_(void *l, char *f, unsigned char *d, unsigned o, unsigned s)
    __asm__("_ZN17CSOUND_LOADER_OGG4OpenEPcPhjj");
int open_(void *l, char *f, unsigned char *d, unsigned o, unsigned s) {
    (void)f; (void)d; assert(l == loader && o == 7 && s == 9);
    touch(); *source() = loader; return 1;
}
void unmap(void *m) __asm__("_ZN14COggMemMapFile5CloseEv");
void unmap(void *m) { assert(m == loader + 8); touch(); order = 1; }
int clear(void *v) __asm__("ov_clear");
int clear(void *v) {
    assert(v == loader + 0x820 && order == 1); order = 2; touch();
    memset(v, 0, 720); return 0;
}
static int locked;
static void *sound(void *x) {
    signed char out[8];
    /* A pausa imita o intervalo entre dois blocos tocados: sem ela a thread
     * retoma a trava na hora e a outra quase nunca entra. */
    for (; !atomic_load(&stop); usleep(50))
        assert((locked ? fft_music_decode : decode)(loader, out, 8, -1,
                                                  0x123456789LL, NULL) == 8);
    return x;
}
static int run(int with_lock) {
    pthread_t t;
    locked = with_lock; stop = overlap = reads = 0;
    pthread_create(&t, NULL, sound, NULL);
    for (int i = 0; i < 1000 || atomic_load(&reads) < 200; i++) {
        assert((locked ? fft_music_open : open_)(loader, NULL, NULL, 7, 9) == 1);
        if (locked) fft_music_unmap(loader + 8);
        else { unmap(loader + 8); clear(loader + 0x820); }
        assert(order == 2 && *source() == NULL);
        order = 1; (locked ? fft_music_clear : clear)(loader + 0x820);
        usleep(20);
    }
    stop = 1; pthread_join(t, NULL);
    return overlap;
}
int main(void) {
    int before = run(0), after = run(1);
    printf("%d %d\n", before, after);
    /* mapa sem música carregada: ov_clear não pode ser chamado */
    order = 0; fft_music_unmap(loader + 8); assert(order == 1);
}
"""


def callers(data, target):
    found = set()
    for at in range(0, len(data) - 3, 4):
        word = struct.unpack_from("<I", data, at)[0]
        offset = word & 0xFFFFFF
        offset -= (offset >> 23) << 24
        if word >> 24 == 0xEB and at + 8 + 4 * offset == target:
            found.add(at)
    return found


class MusicLock(unittest.TestCase):
    def test_close_waits_for_the_sound_thread(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "race.c"
            source.write_text(RACE)
            program = Path(folder) / "race"
            subprocess.run(
                ["gcc", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror",
                 "-I", ROOT / "native/jni", source, SOURCE,
                 ROOT / "native/jni/splice_runtime.c", "-pthread", "-ldl",
                 "-o", program], check=True)
            result = subprocess.run([program], check=True, text=True,
                                    capture_output=True, timeout=30)
        without_lock, with_lock = map(int, result.stdout.split())
        self.assertGreater(without_lock, 0, "o teste não reproduz a corrida")
        self.assertEqual(with_lock, 0)

    def test_every_call_that_touches_the_music_is_locked(self):
        data = ELF.read_bytes()
        sites = {int(site, 16): name for site, name in re.findall(
            r"\{(0x[0-9a-f]+), \(uintptr_t\)original_music_(\w+)",
            SOURCE.read_text())}
        close = lambda target: {at for at in callers(data, target) if at in CLOSE}
        expected = {
            "decode": callers(data, DECODE), "open": callers(data, OPEN),
            "unmap": close(UNMAP), "clear": close(CLEAR)}
        for name, calls in expected.items():
            self.assertTrue(calls, name)
            self.assertEqual({at for at in sites if sites[at] == name}, calls, name)

    @unittest.skipUnless(unicorn, "requer unicorn")
    def test_reading_a_closed_music_returns_zero(self):
        """O código do jogo, depois da trava: música fechada = 0 bytes, sem falha."""
        uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_ARM)
        data = ELF.read_bytes()
        uc.mem_map(0, (len(data) + 0xFFF) & ~0xFFF)
        uc.mem_write(0, data)
        uc.mem_map(0x10000000, 0x10000)
        stack, loader, end = 0x10008000, 0x10001000, 0x1000F000
        uc.mem_write(stack, struct.pack("<qqI", -1, -1, 0))
        for reg, value in ((arm.UC_ARM_REG_SP, stack), (arm.UC_ARM_REG_LR, end),
                           (arm.UC_ARM_REG_R0, loader),
                           (arm.UC_ARM_REG_R1, loader + 0x20),
                           (arm.UC_ARM_REG_R2, 2048)):
            uc.reg_write(reg, value)
        uc.emu_start(DECODE, end, count=10000)
        self.assertEqual(uc.reg_read(arm.UC_ARM_REG_PC), end)
        self.assertEqual(uc.reg_read(arm.UC_ARM_REG_R0), 0)


if __name__ == "__main__":
    unittest.main()
