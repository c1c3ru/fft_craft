/* begin_cleanup_model.c -- reference model (model v2 = observed semantics)
 *
 * First instance of class `single_known_callee_branched_v1` (spec
 * SPEC-SINGLE-KNOWN-CALLEE-BRANCHED.md, 2026-12-25, section 3.3):
 * `__cxa_begin_cleanup` at 0x2ca195 (physical 0x2ca194), 60 bytes, Thumb.
 *
 * The model is an independent specification of the wrapper's observed
 * semantics, in the R03 pattern: it is parametrised by the scenario
 * inputs and produces, per path, the final registers, the ordered list
 * of memory writes and the final buffers. It is NOT invoked by the
 * differ (begin_cleanup_differ.py) -- the differ computes its
 * expectations in Python (`_run_case`) and compares the live Unicorn
 * run against them, never against stored counts and never against
 * this model. Agreement between this model and the real execution is
 * verified by `test_begin_cleanup_c_model.py`, which compiles this
 * model and compares it against the differ's scenarios S1-S7 under
 * Unicorn. Validated by execution (2026-12-25, see that test):
 * the model agrees with Unicorn on 7/7 scenarios (path, instruction
 * count, stub call, final registers, written bytes, ordered data
 * stores and the five named fields of each final buffer).
 *
 * Body (live Capstone disassembly, Thumb; 24 reachable instructions,
 * 50 B; 10 B tail = 2 B alignment NOP + 8 B literal pool):
 *     0x2ca194  push   {r4, lr}
 *     0x2ca196  adds   r4, r0, #0
 *     0x2ca198  subs   r4, #0x38
 *     0x2ca19a  bl     #0x2c8da0          ; the one known callee
 *     0x2ca19e  ldr    r2, [r4, #0x38]    ; [r0]
 *     0x2ca1a0  ldr    r3, [pc, #0x24]    ; L1 = 0x432b2b00
 *     0x2ca1a2  cmp    r2, r3
 *     0x2ca1a4  beq    #0x2ca1ac
 *     0x2ca1a6  str    r4, [r0, #8]
 *     0x2ca1a8  movs   r0, #1
 *     0x2ca1aa  pop    {r4, pc}           ; the only return
 *     0x2ca1ac  ldr    r2, [r4, #0x3c]    ; [r0, #4]
 *     0x2ca1ae  ldr    r3, [pc, #0x1c]    ; L2 = 0x474e5543
 *     0x2ca1b0  cmp    r2, r3
 *     0x2ca1b2  bne    #0x2ca1a6
 *     0x2ca1b4  ldr    r3, [r4, #0x20]    ; counter = [r0, #-0x18]
 *     0x2ca1b6  adds   r3, #1
 *     0x2ca1b8  str    r3, [r4, #0x20]
 *     0x2ca1ba  cmp    r3, #1
 *     0x2ca1bc  bne    #0x2ca1a8
 *     0x2ca1be  ldr    r3, [r0, #8]
 *     0x2ca1c0  str    r3, [r4, #0x1c]    ; [r0, #-0x1c] = old [r0, #8]
 *     0x2ca1c2  str    r4, [r0, #8]
 *     0x2ca1c4  b      #0x2ca1a8
 *
 * Paths (spec section 1.3). r4 = P_in - 0x38 throughout; the wrapper
 * uses the stub-returned r0 (ret_ptr) as the base of `[r0, #8]`, while
 * the counter store and the P4 saved store are addressed via r4, i.e.
 * relative to P_in. The counter test is on counter+1 == 1, which in
 * u32 arithmetic is exactly counter == 0 (so 0xFFFFFFFF + 1 wraps to
 * 0 and takes P3, not P4).
 *
 *   P1  [r0] != L1                                          11 instr
 *       writes: [ret_ptr, #8] = P_in - 0x38
 *   P2  [r0] == L1, [r0, #4] != L2                          15 instr
 *       writes: [ret_ptr, #8] = P_in - 0x38
 *   P3  [r0] == L1, [r0, #4] == L2, counter != 0            19 instr
 *       writes: [P_in, #-0x18] = counter + 1 (u32 wrap). No slot
 *       store: the `bne` at 0x2ca1bc jumps to 0x2ca1a8, skipping
 *       blocks B (0x2ca1a6) and E (0x2ca1c2).
 *   P4  [r0] == L1, [r0, #4] == L2, counter == 0            23 instr
 *       writes, in order: [P_in, #-0x18] = 1;
 *                         [P_in, #-0x1c] = old [ret_ptr, #8];
 *                         [ret_ptr, #8] = P_in - 0x38
 *   Always: final r0 == 1 (movs before the only return).
 *
 * CONDITIONAL CERTIFICATE (spec Q-D6): any certificate built on this
 * model is conditional on the stub contract -- the stub receives r0 =
 * P_in and returns a per-scenario configured pointer in r0, preserves
 * r4-r11 and sp, and may clobber r1-r3/r12. What the real callee
 * `sub_2c8da0` (0x2c8da0) returns in r0 is UNKNOWN (spec Q-B1); this
 * model proves only that the wrapper follows the returned pointer,
 * whatever it is. Do not read this model as a claim about the callee.
 *
 * LITERALS (spec Q-B2): L1 = 0x432b2b00 and L2 = 0x474e5543 are raw
 * values from the literal pool ([0x2ca1c8] and [0x2ca1cc]). Their
 * MEANING is NOT asserted here -- no claim is made that they are type
 * tags, magic values, or anything else. The model needs only the
 * values, not the meaning.
 *
 * NOT asserted (spec section 3.4): final r1/r2/r3/r12, final lr, lr at
 * the call, the callee's internals. The model also does not describe
 * the push's lr slot: the stack write of the pushed lr is real (it is
 * part of the 8 push bytes counted in `written_bytes`), but its value
 * is the harness-supplied entry lr, not a wrapper property.
 */

#include <stdint.h>
#include <stddef.h>

/* Literal pool values (raw values only; meaning not asserted, Q-B2). */
#define BEGIN_CLEANUP_L1 0x432b2b00u /* [0x2ca1c8], compared with [r0] */
#define BEGIN_CLEANUP_L2 0x474e5543u /* [0x2ca1cc], compared with [r0, #4] */

/* Object layout, relative to a pointer P (spec section 3.3): the OBJ
 * buffer covers [P - 0x1c, P + 0xc), 0x28 bytes. */
#define BEGIN_CLEANUP_OBJ_SIZE 0x28u
#define BEGIN_CLEANUP_OFF_SAVED   0x00u /* [P, -0x1c] */
#define BEGIN_CLEANUP_OFF_COUNTER 0x04u /* [P, -0x18] */
#define BEGIN_CLEANUP_OFF_WORD0   0x1cu /* [P] */
#define BEGIN_CLEANUP_OFF_WORD1   0x20u /* [P, #4] */
#define BEGIN_CLEANUP_OFF_SLOT    0x24u /* [P, #8] */

typedef enum {
    BEGIN_CLEANUP_P1 = 1,
    BEGIN_CLEANUP_P2 = 2,
    BEGIN_CLEANUP_P3 = 3,
    BEGIN_CLEANUP_P4 = 4
} begin_cleanup_path_t;

/* Scenario inputs (spec section 3.3). The five named parameters are
 * word0, word1, counter, ret_ptr and slot; the remaining fields are
 * carried values the final buffers need in order to be exact:
 *  - `saved` / `ret_saved`: initial [P, #-0x1c] of OBJ / RET. The
 *    wrapper never writes RET.saved, and writes OBJ.saved only on P4;
 *    on every other path both are carried over unchanged.
 *  - `ret_slot`: initial [ret_ptr, #8]. It is the value the wrapper
 *    reads on P4 only when ret_ptr != p_in (the RET buffer's slot,
 *    differ S7). When ret_ptr == p_in it denotes the same cell as
 *    `slot`, so the wrapper reads `slot` and `ret_slot` is ignored
 *    (the differ passes a distinct sentinel there in S6 precisely
 *    to prove the load follows the returned pointer).
 *  - `ret_counter` / `ret_word0` / `ret_word1`: initial [ret_ptr,
 *    #-0x18] / [ret_ptr] / [ret_ptr, #4]. The wrapper never reads or
 *    writes them; they are carried over unchanged into ret_final.
 *    (In the differ, RET is initialised with counter 0, word0
 *    0x11111111, word1 0x22222222.)
 *  - `r4_init` / `sp_init`: harness-supplied entry values, preserved
 *    by push/pop (r4) and restored by pop (sp).
 * Precondition: ret_ptr is either p_in or a pointer to a disjoint
 * buffer covering [ret_ptr - 0x1c, ret_ptr + 0xc). */
typedef struct {
    uint32_t p_in;      /* entry pointer P_in (r0 at entry) */
    uint32_t word0;     /* [P_in] */
    uint32_t word1;     /* [P_in, #4] */
    uint32_t counter;   /* [P_in, #-0x18] */
    uint32_t slot;      /* [P_in, #8], initial */
    uint32_t saved;     /* [P_in, #-0x1c], initial (carried) */
    uint32_t ret_ptr;   /* r0 returned by the stub */
    uint32_t ret_slot;  /* [ret_ptr, #8], initial */
    uint32_t ret_saved; /* [ret_ptr, #-0x1c], initial (carried) */
    uint32_t ret_counter; /* [ret_ptr, #-0x18], initial (carried) */
    uint32_t ret_word0;   /* [ret_ptr], initial (carried) */
    uint32_t ret_word1;   /* [ret_ptr, #4], initial (carried) */
    uint32_t r4_init;   /* entry r4 (sentinel; preserved by push/pop) */
    uint32_t sp_init;   /* entry sp (restored by pop) */
} begin_cleanup_input_t;

typedef struct {
    uint32_t addr;  /* address written */
    uint32_t value; /* 32-bit value stored */
} begin_cleanup_write_t;

/* The five named fields of one object buffer, final state. All other
 * bytes of the 0x28-byte buffer are carried over unchanged by the
 * wrapper (it writes nothing else). */
typedef struct {
    uint32_t saved;   /* [P, #-0x1c] */
    uint32_t counter; /* [P, #-0x18] */
    uint32_t word0;   /* [P] */
    uint32_t word1;   /* [P, #4] */
    uint32_t slot;    /* [P, #8] */
} begin_cleanup_buffer_t;

typedef struct {
    begin_cleanup_path_t path;
    uint32_t instructions; /* executed instructions: 11/15/19/23 */
    uint32_t stub_calls;   /* exactly 1, to the declared callee */
    uint32_t stub_arg;     /* r0 forwarded to the callee: P_in */
    uint32_t r0_final;     /* always 1 */
    uint32_t r4_final;     /* == r4_init (push/pop) */
    uint32_t sp_final;     /* == sp_init (push/pop) */
    /* Ordered data stores of the path (the `str` instructions only).
     * written_bytes = 8 (push {r4, lr}) + 4 * write_count, i.e.
     * 12/12/12/20 per path P1/P2/P3/P4, matching the differ. */
    begin_cleanup_write_t writes[3];
    uint32_t write_count;
    uint32_t written_bytes;
    begin_cleanup_buffer_t obj_final; /* buffer at P_in */
    begin_cleanup_buffer_t ret_final; /* buffer at ret_ptr */
} begin_cleanup_result_t;

static uint32_t begin_cleanup_u32(uint32_t value) {
    return value & 0xffffffffu;
}

static begin_cleanup_path_t begin_cleanup_select_path(uint32_t word0,
                                                    uint32_t word1,
                                                    uint32_t counter) {
    if (word0 != BEGIN_CLEANUP_L1) {
        return BEGIN_CLEANUP_P1;
    }
    if (word1 != BEGIN_CLEANUP_L2) {
        return BEGIN_CLEANUP_P2;
    }
    /* cmp (counter + 1), #1: P4 iff counter + 1 == 1, i.e. counter == 0
     * in u32 arithmetic (0xFFFFFFFF + 1 wraps to 0, so it takes P3). */
    if (counter != 0u) {
        return BEGIN_CLEANUP_P3;
    }
    return BEGIN_CLEANUP_P4;
}

/* Independent reference model of `__cxa_begin_cleanup`. Returns 1 on
 * success, 0 on a null argument. Pure function of the inputs: no
 * memory is read or written, and no callee is invoked -- the single
 * `bl` is represented only by stub_calls / stub_arg. */
int begin_cleanup_model(const begin_cleanup_input_t *in,
                        begin_cleanup_result_t *out) {
    uint32_t r4;       /* P_in - 0x38 (adds r4, r0, #0; subs r4, #0x38) */
    uint32_t counter1; /* counter + 1, u32 wrap (adds r3, #1) */
    uint32_t old_slot; /* [ret_ptr, #8] before any store (P4 load) */
    uint32_t identity; /* ret_ptr == p_in: OBJ and RET are one buffer */

    if (in == NULL || out == NULL) {
        return 0;
    }

    r4 = begin_cleanup_u32(in->p_in - 0x38u);
    counter1 = begin_cleanup_u32(in->counter + 1u);
    identity = (in->ret_ptr == in->p_in) ? 1u : 0u;
    /* [ret_ptr, #8] before any store (the P4 load at 0x2ca1be reads
     * through the stub-returned pointer): when the stub returns P_in
     * that cell is OBJ.slot (in->slot); when it returns a distinct
     * RET buffer it is RET.slot (in->ret_slot). The pre-fix code
     * always read in->ret_slot, which is wrong on the identity
     * return (S6: 0xAAAAAAAA instead of the real 0x5EED5EED). */
    old_slot = identity ? in->slot : in->ret_slot;

    out->path = begin_cleanup_select_path(in->word0, in->word1,
                                         in->counter);
    out->stub_calls = 1u;
    out->stub_arg = in->p_in;
    out->r0_final = 1u;
    out->r4_final = in->r4_init;
    out->sp_final = in->sp_init;
    out->write_count = 0u;

    /* Final buffers: start from the initial values; the wrapper only
     * changes counter, saved and slot, as listed per path below.
     * ret_final is the buffer at ret_ptr: when the stub returns P_in
     * (identity) that IS the OBJ buffer, so it starts from the OBJ
     * inputs; when it returns a distinct pointer it starts from the
     * RET inputs. (Before this fix ret_final always started from the
     * RET inputs, so on the identity return it described a buffer
     * the wrapper never touches -- e.g. S6 ret_final.slot was r4
     * while the harness RET buffer kept 0xAAAAAAAA.) */
    out->obj_final.saved = in->saved;
    out->obj_final.counter = in->counter;
    out->obj_final.word0 = in->word0;
    out->obj_final.word1 = in->word1;
    out->obj_final.slot = in->slot;
    if (identity) {
        out->ret_final.saved = in->saved;
        out->ret_final.counter = in->counter;
        out->ret_final.word0 = in->word0;
        out->ret_final.word1 = in->word1;
        out->ret_final.slot = in->slot;
    } else {
        out->ret_final.saved = in->ret_saved;
        out->ret_final.counter = in->ret_counter;
        out->ret_final.word0 = in->ret_word0;
        out->ret_final.word1 = in->ret_word1;
        out->ret_final.slot = in->ret_slot;
    }

    switch (out->path) {
    case BEGIN_CLEANUP_P1: /* [r0] != L1: 11 instr */
        out->instructions = 11u;
        /* str r4, [r0, #8] -- r0 here is the stub-returned pointer. */
        out->writes[0].addr = begin_cleanup_u32(in->ret_ptr + 8u);
        out->writes[0].value = r4;
        out->write_count = 1u;
        out->ret_final.slot = r4;
        if (identity) {
            out->obj_final.slot = r4;
        }
        break;

    case BEGIN_CLEANUP_P2: /* [r0] == L1, [r0, #4] != L2: 15 instr */
        out->instructions = 15u;
        /* str r4, [r0, #8] -- same single store as P1. */
        out->writes[0].addr = begin_cleanup_u32(in->ret_ptr + 8u);
        out->writes[0].value = r4;
        out->write_count = 1u;
        out->ret_final.slot = r4;
        if (identity) {
            out->obj_final.slot = r4;
        }
        break;

    case BEGIN_CLEANUP_P3: /* counter != 0: 19 instr */
        out->instructions = 19u;
        /* str r3, [r4, #0x20] -- counter += 1, addressed via r4, so
         * it always lands in OBJ, whatever the stub returned. This is
         * the ONLY data store on P3: the `bne` at 0x2ca1bc jumps to
         * 0x2ca1a8, so neither slot store (0x2ca1a6, 0x2ca1c2)
         * executes. */
        out->writes[0].addr = begin_cleanup_u32(in->p_in - 0x18u);
        out->writes[0].value = counter1;
        out->write_count = 1u;
        out->obj_final.counter = counter1;
        if (identity) {
            /* The counter store lands in OBJ via r4; on the identity
             * return OBJ is also the buffer at ret_ptr. */
            out->ret_final.counter = counter1;
        }
        break;

    case BEGIN_CLEANUP_P4: /* counter == 0: 23 instr */
        out->instructions = 23u;
        /* str r3, [r4, #0x20] -- counter 0 -> 1. */
        out->writes[0].addr = begin_cleanup_u32(in->p_in - 0x18u);
        out->writes[0].value = counter1; /* == 1 */
        out->write_count = 1u;
        out->obj_final.counter = counter1;
        if (identity) {
            out->ret_final.counter = counter1;
        }
        /* ldr r3, [r0, #8]; str r3, [r4, #0x1c] -- the old slot at
         * the RETURNED pointer is copied to [P_in, #-0x1c] (via r4).
         * The load happens before the store below, so the old value
         * is what is copied even when ret_ptr == p_in. */
        out->writes[1].addr = begin_cleanup_u32(in->p_in - 0x1cu);
        out->writes[1].value = old_slot;
        out->write_count = 2u;
        out->obj_final.saved = old_slot;
        if (identity) {
            /* The saved store lands in OBJ via r4; on the identity
             * return OBJ is also the buffer at ret_ptr. */
            out->ret_final.saved = old_slot;
        }
        /* str r4, [r0, #8] -- r0 is the stub-returned pointer. */
        out->writes[2].addr = begin_cleanup_u32(in->ret_ptr + 8u);
        out->writes[2].value = r4;
        out->write_count = 3u;
        out->ret_final.slot = r4;
        if (identity) {
            out->obj_final.slot = r4;
        }
        break;

    default:
        return 0;
    }

    /* 8 push bytes + 4 bytes per data store: 12/12/12/20. */
    out->written_bytes = 8u + 4u * out->write_count;
    return 1;
}
