/* Reconstruction of CSOUND_IF::SetEnable(int) (0xba39c, 8 B),
 * CSOUND_IF::Suspend() (0xba310, 68 B) and CSOUND_IF::Resume()
 * (0xba354, 72 B), per docs/REVERSE_ENGINEERING_NOTES.md section 689.
 *
 * Real finding, confirmed within this same slice (not borrowed from
 * elsewhere): both Suspend and Resume start with a `bl` to a local,
 * unsymbolized 8-byte function (0xba308) whose entire body is
 * `ldr r0,[r0,#8]; bx lr` -- i.e. it just returns this+0x8. That is
 * the EXACT SAME field SetEnable(int) writes
 * (`this->field_0x8 = flag`). So the unnamed helper is simply
 * "GetEnable()", and both Suspend/Resume's first line is really
 * `if (!this->enabled) return;` -- confirmed by address, not
 * invented as a convenient name.
 *
 * this->type (+0x0) and this->sl (+0x4) are already confirmed
 * elsewhere (NOTES sec. 16: "this->sl = new CSOUND_IF_SL();" and the
 * "this->type == 4" check in FrameMove). CSOUND_IF_SL::EngineSuspend/
 * EngineResume (the two real sub-calls, already read_full, NOTES
 * sec. 545) are passed in as function pointers; this file makes no
 * further claim about their own behavior.
 */
#include <stdint.h>

typedef void (*engine_suspend_fn)(void *sl);
typedef void (*engine_resume_fn)(void *sl);

typedef struct CsoundIf {
    int32_t type;           /* +0x0, confirmed elsewhere */
    /* +0x4, confirmed elsewhere ("this->sl"): kept as a plain
     * uint32_t, not a real pointer -- the real struct is 32-bit ARM,
     * and a genuine host pointer here would be 8 bytes on a 64-bit
     * host, shifting every field below it out of its confirmed real
     * offset (same convention as every other c-model in this
     * directory that stores a pointer-shaped field). Suspend/Resume
     * never dereference it themselves, only pass it through to the
     * (stubbed) engine call, so the raw bits are cast to a pointer
     * only at that call site. */
    uint32_t sl_raw;
    int32_t enabled;        /* +0x8, confirmed by SetEnable/this slice's GetEnable cross-reference */
    uint8_t _unknown_0xc_0x117[0x110];
    int32_t suspend_state;  /* +0x11c */
} CsoundIf;

void CSOUND_IF_SetEnable_model(CsoundIf *self, int32_t flag) {
    self->enabled = flag;
}

void CSOUND_IF_Suspend_model(CsoundIf *self, engine_suspend_fn EngineSuspend) {
    if (!self->enabled) {
        return;
    }
    if (self->suspend_state == 1) {
        return;
    }
    if (self->type == 4) {
        EngineSuspend((void *)(uintptr_t)self->sl_raw);
    }
    self->suspend_state = 1;
}

void CSOUND_IF_Resume_model(CsoundIf *self, engine_resume_fn EngineResume) {
    if (!self->enabled) {
        return;
    }
    /* Real bytes: `add r3,r3,#1; cmp r3,#1; bls` -- skip (return)
     * when (uint32_t)(suspend_state + 1) <= 1, i.e. suspend_state is
     * 0 or -1. Kept as the literal unsigned comparison, not
     * simplified to "suspend_state == 1", to match the real
     * instructions exactly (relevant for out-of-range values). */
    if ((uint32_t)(self->suspend_state + 1) <= 1u) {
        return;
    }
    if (self->type == 4) {
        EngineResume((void *)(uintptr_t)self->sl_raw);
    }
    self->suspend_state = 0;
}
