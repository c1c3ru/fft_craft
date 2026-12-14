#ifndef FFT_DECODE_RECORD_H
#define FFT_DECODE_RECORD_H
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

enum fft_decode_result {
    FFT_DECODE_OK,
    FFT_DECODE_HEADER,
    FFT_DECODE_SHORT_INPUT,
    FFT_DECODE_SHORT_OUTPUT,
    FFT_DECODE_FORMAT,
    FFT_DECODE_TRAILING,
    FFT_DECODE_SIZE,
    FFT_DECODE_ZLIB
};

/* record_size includes the 16-byte header. source_available and
 * destination_available are actual extents, not values from the file.
 * exact_zero_padding must be zero unless the caller has verified the format.
 * On failure destination may be partially written; written is valid on success.
 * Compressed input/output spans must not overlap. */
enum fft_decode_result fft_decode_record(
    const void *source, size_t source_available, size_t record_size,
    void *destination, size_t destination_available,
    size_t exact_zero_padding, size_t *written);
#ifdef __cplusplus
}
#endif
#endif
