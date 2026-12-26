/* #570 item 3: direct evidence of the real callees behind the two bounded
 * Thumb allocator wrappers (_ZdlPv at 0x2c9115, _Znaj at 0x2c9a25) and their
 * observable side effects on a real device. Everything here calls into the
 * game's own compiled code directly, by address, with crafted edge-case
 * inputs; it never calls the host's own malloc/free/operator new/delete.
 *
 * Addresses keep the low bit set (0x...115, 0x...a25): these are Thumb
 * function values, the same convention already used throughout the #570
 * evidence (see b01_thumb_allocator_callers_570.py, which strips that same
 * bit to get the even instruction address used for disassembly). A raw
 * function pointer with bit0 set is exactly what ARM/Thumb interworking
 * needs for a BLX-style call through a C function pointer.
 *
 * Only two cases are exercised without any exception-handling machinery,
 * deliberately:
 *   1. delete(nullptr): the C++ standard requires this to be a safe no-op,
 *      so no crash is expected.
 *   2. new[](0): the standard requires a valid, unique, non-null pointer,
 *      never an exception, so no crash is expected either.
 * The third case (an impossible allocation size) is NOT wrapped in a
 * try/catch: that would require building this file as C++ and linking a
 * C++ runtime able to unwind through the original binary's own, separately
 * compiled exception tables, which this project's build has never needed
 * and cannot be verified from this file alone. Left as plain C, a genuine
 * allocation failure simply runs its course: if the real code throws
 * std::bad_alloc and nothing catches it, Android's own crash handler logs
 * the exception's what() text to logcat before the process aborts, which
 * is itself the evidence this case is after. A LOG right before the call
 * marks exactly where any crash happens. */
#include "dat_diag.h"
#include <android/log.h>
#include <stdint.h>

#define LOG(...) __android_log_print(ANDROID_LOG_INFO, "FFT_DIAG_ALLOC", __VA_ARGS__)

typedef void (*delete_fn)(void *);
typedef void *(*new_array_fn)(unsigned);

void fft_diag_alloc_test(uintptr_t base) {
    delete_fn real_delete = (delete_fn)(base + 0x2c9115);
    new_array_fn real_new_array = (new_array_fn)(base + 0x2c9a25);

    LOG("start delete=%lx new_array=%lx", (unsigned long)(uintptr_t)real_delete,
        (unsigned long)(uintptr_t)real_new_array);

    LOG("case=delete-null calling");
    real_delete((void *)0);
    LOG("case=delete-null returned (no crash)");

    LOG("case=new-zero calling");
    void *zero_alloc = real_new_array(0);
    LOG("case=new-zero returned ptr=%p nonnull=%d", zero_alloc, zero_alloc != (void *)0);
    if (zero_alloc) {
        LOG("case=new-zero-delete calling");
        real_delete(zero_alloc);
        LOG("case=new-zero-delete returned (no crash)");
    }

    LOG("case=new-huge calling size=0xfffffff0 (a crash right after this line is expected and informative; check logcat's own crash/abort message for what it says)");
    void *huge_alloc = real_new_array(0xfffffff0u);
    LOG("case=new-huge unexpectedly returned ptr=%p (no exception, no crash)", huge_alloc);
    if (huge_alloc) real_delete(huge_alloc);

    LOG("done");
}
