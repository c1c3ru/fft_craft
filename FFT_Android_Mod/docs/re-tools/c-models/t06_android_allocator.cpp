// #570. Run only in a fresh ARM32 process with the pinned ELF (see runner).
#include <dlfcn.h>
#include <malloc.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <unistd.h>

static_assert(sizeof(void*) == 4);
using Allocate = void* (*)(size_t);
using Delete = void (*)(void*);
using Handler = void (*)();
static uintptr_t base;
static rlimit saved;
static unsigned calls;
#define CHECK(expr) do { if (!(expr)) { fprintf(stderr, "failed line %d: %s\n", __LINE__, #expr); _exit(1); } } while (0)

static void limit_reached() { _exit(76); }

static void recover() {
    CHECK(++calls == 1);
    CHECK(setrlimit(RLIMIT_AS, &saved) == 0);
}

static void constrain() {
    FILE* f = fopen("/proc/self/statm", "r");
    unsigned pages;
    CHECK(f && fscanf(f, "%u", &pages) == 1);
    fclose(f);
    CHECK(getrlimit(RLIMIT_AS, &saved) == 0);
    uint64_t cap = uint64_t(pages) * getpagesize() + (16u << 20);
    CHECK(cap < saved.rlim_cur);
    rlimit limit{rlim_t(cap), saved.rlim_max};
    CHECK(setrlimit(RLIMIT_AS, &limit) == 0);
}

static void* reference(size_t n) {
    void* p = malloc(n);
    if (!p) {
        recover();
        p = malloc(n);
    }
    return p;
}
static void release(void* p) { if (p) free(p); }

static void exercise(Allocate alloc, Delete del, size_t n) {
    size_t before = mallinfo().uordblks;
    auto p = static_cast<volatile unsigned char*>(alloc(n));
    CHECK(p);
    auto raw = const_cast<unsigned char*>(p);
    CHECK(malloc_usable_size(raw) >= n);
    if (n) {
        p[0] = 0x3a;
        if (n > 1) p[n-1] = 0xc5;
        CHECK(p[0] == 0x3a && (n == 1 || p[n-1] == 0xc5));
    }
    size_t during = mallinfo().uordblks;
    del(raw);
    size_t after = mallinfo().uordblks;
    if (n >= (1u << 20)) {
        CHECK(during >= before + n && after == before);
        printf("heap %u %u %u\n", before, during, after);
    }
}

// Observe only the pinned library's uncaught termination site. Other faults fail.
static void fault(int, siginfo_t* info, void* context) {
    auto pc = static_cast<ucontext_t*>(context)->uc_mcontext.arm_pc;
    _exit(pc - base == 0x2c9d76 && uintptr_t(info->si_addr) == 0xdeadcab1 ? 77 : 78);
}

int main() {
    setbuf(stdout, nullptr);
    void* h = dlopen("./libgl2jni.so", RTLD_NOW | RTLD_LOCAL);
    if (!h) { puts(dlerror()); return 1; }
    auto alloc = reinterpret_cast<Allocate>(dlsym(h, "_Znaj"));
    auto del = reinterpret_cast<Delete>(dlsym(h, "_ZdlPv"));
    auto array_del = reinterpret_cast<Delete>(dlsym(h, "_ZdaPv"));
    Dl_info lib{};
    CHECK(alloc && dladdr(reinterpret_cast<void*>(alloc), &lib));
    base = uintptr_t(lib.dli_fbase);
    CHECK(uintptr_t(alloc) == base + 0x2c9a25 && uintptr_t(del) == base + 0x2c9115);
    CHECK(uintptr_t(array_del) == base + 0x2c9121);
    CHECK(uintptr_t(dlsym(h,"_Znwj")) == base + 0x2c99b5);
    const size_t sizes[] = {0, 1, 64, 65536, 1u << 20};
    for (int mode = 0; mode < 3; ++mode) {
        auto fn = mode == 0 ? reference : alloc;
        auto drop = mode == 0 ? release : mode == 1 ? del : array_del;
        size_t start = mallinfo().uordblks;
        drop(nullptr);
        CHECK(mallinfo().uordblks == start);
        for (auto n : sizes) exercise(fn, drop, n);
        printf("normal mode=%d passed\n", mode);
    }
    // ADD at 0x2c99a6 reads PC+4, plus literal 0x01714b1e. Private child BSS only.
    auto slot = reinterpret_cast<Handler volatile*>(base + 0x19de4c8);
    auto getter = reinterpret_cast<Handler (*)()>(base + 0x2c99a1);
    CHECK(!*slot && !getter());
    for (int mode = 0; mode < 3; ++mode) {
        pid_t pid = fork();
        CHECK(pid >= 0);
        if (!pid) {
            alarm(10);
            if (mode == 2) {
                struct sigaction sa{};
                sa.sa_sigaction = fault;
                sa.sa_flags = SA_SIGINFO;
                CHECK(sigaction(SIGSEGV, &sa, nullptr) == 0);
            } else if (mode == 1) {
                *slot = recover;
                CHECK(getter() == recover);
            }
            constrain();
            if (mode == 2) { alloc(64u << 20); _exit(2); }
            exercise(mode ? alloc : reference, mode ? array_del : release, 64u << 20);
            CHECK(calls == 1);
            _exit(0);
        }
        int status;
        CHECK(waitpid(pid, &status, 0) == pid);
        printf("failure mode=%d status=%d\n", mode, status);
        CHECK(WIFEXITED(status) && WEXITSTATUS(status) == (mode == 2 ? 77 : 0));
    }
    // Never touch a huge allocation. A returning call or a signal fails the test.
    const size_t limits[] = {0x7fffffff, 0x80000000, UINT32_MAX};
    for (auto n : limits) {
        pid_t pid = fork();
        CHECK(pid >= 0);
        if (!pid) {
            alarm(10);
            *slot = limit_reached;
            CHECK(getter() == limit_reached);
            constrain();
            alloc(n);
            _exit(2);
        }
        int status;
        CHECK(waitpid(pid, &status, 0) == pid);
        printf("limit %u status=%d\n", n, status);
        CHECK(WIFEXITED(status) && WEXITSTATUS(status) == 76);
    }
    CHECK(!*slot);
    puts("T06_ANDROID_OK");
    _exit(0);
}
