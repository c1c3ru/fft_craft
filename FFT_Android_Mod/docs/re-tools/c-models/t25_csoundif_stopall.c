/* Reconstruction of CSOUND_IF_SL::StopAll() (0xbb890, 56 B),
 * CSOUND_IF::StopAll(unsigned char) (0xba700, 116 B),
 * CSOUND_IF::Stop(int) (0xba684, 124 B) and
 * GetSLFormat(int) (0xbbc18, 20 B), per
 * docs/REVERSE_ENGINEERING_NOTES.md section 690.
 *
 * CSOUND_IF_SL::StopAll simply calls the already-confirmed
 * CSOUND_IF_SL::Stop(this, channel) (NOTES sec. 667, independently
 * differential-tested in test_t25_csoundifsl_stop.py) once per
 * channel, using CSOUND_IF_SL+0xc (max channel count, already
 * confirmed in EngineInit, NOTES sec. 17.1).
 *
 * CSOUND_IF::Stop(int channel) reuses GetEnable (this+0x8, confirmed
 * in this session's T25 Suspend/Resume slice) as its first guard,
 * then either calls CSOUND_IF_SL::Stop(this->sl, channel) when
 * this->type==4 (same +0x0/+0x4 fields already confirmed, NOTES
 * sec. 16) or does nothing extra -- EITHER WAY it falls through to a
 * shared tail that marks a per-channel entry and ends in a genuine
 * ARM tail call (`b`, not `bl`) into the real memset.
 *
 * CSOUND_IF::StopAll(unsigned char categoryMask) loops over the same
 * per-channel entry array, calling CSOUND_IF::Stop(this, i) (the
 * function above, confirmed in this same slice) only for entries
 * whose category-flag byte intersects categoryMask.
 *
 * GetSLFormat(int) is pure arithmetic, no calls: returns -1 for any
 * channel count other than 1 or 2 (mono/stereo), 0 otherwise --
 * matches the "fmtCode == -1 means invalid" usage already described
 * in NOTES sec. 17.2 (CSOUND_IF_SL::LoadPCM).
 *
 * Entry pointers are passed in as an already-resolved native array
 * (not read from a 4-byte ARM slot inside the CSOUND_IF struct) for
 * the same host/ARM pointer-width reason as every other c-model in
 * this directory.
 */
#include <stdint.h>
#include <string.h>

typedef struct CsoundIfSl {
    uint8_t _unknown_0x0_0xb[0xc];
    int32_t max_channels; /* +0xc, confirmed NOTES sec. 17.1 */
} CsoundIfSl;

typedef void (*sl_stop_fn)(void *sl_this, int32_t channel);

void CSOUND_IF_SL_StopAll_model(CsoundIfSl *self, sl_stop_fn Stop) {
    for (int32_t ch = 0; ch < self->max_channels; ch++) {
        Stop(self, ch);
    }
}

typedef struct CsoundIf {
    int32_t type;                    /* +0x0, confirmed NOTES sec. 16 */
    uint32_t sl_raw;                   /* +0x4, confirmed NOTES sec. 16 */
    int32_t enabled;                   /* +0x8, confirmed this session's Suspend/Resume slice */
    uint8_t _unknown_0xc_0x11f[0x114];
    int32_t channel_count;             /* +0x120 */
} CsoundIf;

typedef struct CsoundIfStopEntry {
    uint8_t _unknown_0x0_0x47[0x48];
    uint8_t category_flags; /* +0x48 */
    uint8_t field_0x49;      /* +0x49 */
    uint8_t field_0x4a;      /* +0x4a */
    uint8_t _unknown_0x4b_0x53[0x9];
    uint8_t reserved_zeroed[0x1c]; /* +0x54, zeroed by Stop */
} CsoundIfStopEntry;

void CSOUND_IF_Stop_model(
    CsoundIf *self, int32_t channel, CsoundIfStopEntry **entries, sl_stop_fn SlStop) {
    CsoundIfStopEntry *entry = entries[channel];

    if (!self->enabled) {
        return;
    }
    if (entry == NULL) {
        return;
    }
    if (entry->field_0x4a <= 1) {
        return;
    }

    if (self->type == 4) {
        SlStop((void *)(uintptr_t)self->sl_raw, channel);
    }

    entry->field_0x49 = (uint8_t)(entry->field_0x49 & ~1);
    entry->field_0x4a = 1;
    memset(entry->reserved_zeroed, 0, sizeof(entry->reserved_zeroed));
}

void CSOUND_IF_StopAll_model(
    CsoundIf *self, uint8_t category_mask, CsoundIfStopEntry **entries, sl_stop_fn SlStop) {
    if (!self->enabled) {
        return;
    }
    if (self->channel_count <= 0) {
        return;
    }
    for (int32_t i = 0; i < self->channel_count; i++) {
        CsoundIfStopEntry *entry = entries[i];
        if (entry == NULL) {
            continue;
        }
        if (category_mask & entry->category_flags) {
            CSOUND_IF_Stop_model(self, i, entries, SlStop);
        }
    }
}

int32_t GetSLFormat_model(int32_t num_channels) {
    uint32_t x = (uint32_t)(num_channels - 1);
    if (x > 1u) {
        return -1;
    }
    return 0;
}
