#include "decode_record.h"

#include <stdint.h>
#include <string.h>
#include <zlib.h>

enum { HEADER = 16, WINDOW = 32768 };

static uint32_t le32(const unsigned char *p)
{
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 |
           (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static uInt window(size_t remaining)
{
    return (uInt)(remaining < WINDOW ? remaining : WINDOW);
}

static int overlaps(const void *a, size_t na, const void *b, size_t nb)
{
    const uintptr_t x = (uintptr_t)a, y = (uintptr_t)b;
    return na && nb && (x <= y ? y - x < na : x - y < nb);
}

enum fft_decode_result fft_decode_record(
    const void *source, size_t source_available, size_t record_size,
    void *destination, size_t destination_available,
    size_t exact_zero_padding, size_t *written)
{
    if (written)
        *written = 0;
    if (!source || record_size < HEADER || source_available < HEADER)
        return FFT_DECODE_HEADER;
    if (record_size > source_available)
        return FFT_DECODE_SHORT_INPUT;
    if (!destination && destination_available)
        return FFT_DECODE_SHORT_OUTPUT;

    const unsigned char *record = source;
    const size_t declared = le32(record + 8);
    if (declared > destination_available)
        return FFT_DECODE_SHORT_OUTPUT;
    if (exact_zero_padding > record_size - HEADER)
        return FFT_DECODE_TRAILING;
    const size_t end = record_size - exact_zero_padding;
    for (size_t i = end; i < record_size; ++i)
        if (record[i] != 0)
            return FFT_DECODE_TRAILING;

    if (!(le32(record + 4) & 2)) {
        if (declared != end - HEADER)
            return declared > end - HEADER ? FFT_DECODE_SHORT_INPUT : FFT_DECODE_TRAILING;
        if (declared)
            memmove(destination, record + HEADER, declared);
        if (written)
            *written = declared;
        return FFT_DECODE_OK;
    }

    if (overlaps(record, record_size, destination, declared))
        return FFT_DECODE_FORMAT;

    z_stream stream = {0};
    if (inflateInit(&stream) != Z_OK)
        return FFT_DECODE_ZLIB;

    size_t input = HEADER, output = 0;
    unsigned char extra;
    enum fft_decode_result result;
    for (;;) {
        const uInt in = window(end - input);
        const uInt out = window(declared - output);
        stream.next_in = (Bytef *)(record + input);
        stream.avail_in = in;
        /* Permit trailer parsing after the last output byte. An overrun can
         * write only into the one-byte scratch, never beyond the caller span. */
        stream.next_out = out ? (Bytef *)destination + output : &extra;
        stream.avail_out = out ? out : 1;
        const int rc = inflate(&stream, Z_NO_FLUSH);
        const size_t consumed = in - stream.avail_in;
        const size_t produced = (out ? out : 1) - stream.avail_out;
        input += consumed;
        if (!out && produced) {
            result = output == destination_available ? FFT_DECODE_SHORT_OUTPUT : FFT_DECODE_SIZE;
            break;
        }
        output += produced;

        if (rc == Z_STREAM_END) {
            result = input != end ? FFT_DECODE_TRAILING :
                     output != declared ? FFT_DECODE_SIZE : FFT_DECODE_OK;
            break;
        }
        if (rc != Z_OK && rc != Z_BUF_ERROR) {
            result = (rc == Z_DATA_ERROR || rc == Z_NEED_DICT) ?
                     FFT_DECODE_FORMAT : FFT_DECODE_ZLIB;
            break;
        }
        if (!consumed && !produced) {
            result = input == end ? FFT_DECODE_SHORT_INPUT : FFT_DECODE_FORMAT;
            break;
        }
    }
    if (inflateEnd(&stream) != Z_OK && result == FFT_DECODE_OK)
        result = FFT_DECODE_ZLIB;
    if (result == FFT_DECODE_OK && written)
        *written = output;
    return result;
}
