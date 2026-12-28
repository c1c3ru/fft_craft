/* begin_cleanup_driver.c -- argv-driven driver for begin_cleanup_model.c.
 *
 * Usage:
 *   begin_cleanup_driver <p_in> <word0> <word1> <counter> <slot> <saved>
 *       <ret_ptr> <ret_slot> <ret_saved> <ret_counter> <ret_word0>
 *       <ret_word1> <r4_init> <sp_init>
 * All arguments are u32 hex (with or without 0x). Prints one line:
 *   ok=1 path=<n> instr=<n> stub_calls=<n> stub_arg=<hex> r0=<n>
 *   r4=<hex> sp=<hex> written=<n>
 *   writes=<addr>=<value>,... (the model's ordered data stores only)
 *   obj_saved=<hex> obj_counter=<hex> obj_word0=<hex> obj_word1=<hex>
 *   obj_slot=<hex> ret_saved=<hex> ret_counter=<hex> ret_word0=<hex>
 *   ret_word1=<hex> ret_slot=<hex>
 * Exit 0 on success, 2 on bad arguments, 1 if the model rejects the
 * inputs. No output other than the result line (stdout) and errors
 * (stderr), so a test can parse it with a single regex.
 *
 * Adapted from the independent reviewer's driver
 * (hidden_files/branched-class/review-work/review-c-model-driver.c,
 * 2026-12-25), which hard-coded the 7 differ scenarios; this version
 * takes the inputs on the command line so the test drives it from
 * begin_cleanup_differ.CASES (single source of truth).
 */

#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "begin_cleanup_model.c"

static int parse_u32(const char *s, uint32_t *out) {
    char *end = NULL;
    unsigned long v = strtoul(s, &end, 0);
    if (end == s || *end != '\0' || v > 0xFFFFFFFFUL) {
        return 0;
    }
    *out = (uint32_t)v;
    return 1;
}

int main(int argc, char **argv) {
    begin_cleanup_input_t in;
    begin_cleanup_result_t out;
    uint32_t *fields[14];
    int i;

    if (argc != 15) {
        fprintf(stderr,
                "usage: %s <p_in> <word0> <word1> <counter> <slot> "
                "<saved> <ret_ptr> <ret_slot> <ret_saved> <ret_counter> "
                "<ret_word0> <ret_word1> <r4_init> <sp_init>\n",
                argv[0]);
        return 2;
    }
    fields[0] = &in.p_in;
    fields[1] = &in.word0;
    fields[2] = &in.word1;
    fields[3] = &in.counter;
    fields[4] = &in.slot;
    fields[5] = &in.saved;
    fields[6] = &in.ret_ptr;
    fields[7] = &in.ret_slot;
    fields[8] = &in.ret_saved;
    fields[9] = &in.ret_counter;
    fields[10] = &in.ret_word0;
    fields[11] = &in.ret_word1;
    fields[12] = &in.r4_init;
    fields[13] = &in.sp_init;
    for (i = 0; i < 14; i++) {
        if (!parse_u32(argv[1 + i], fields[i])) {
            fprintf(stderr, "bad u32 argument %d: %s\n", i + 1, argv[1 + i]);
            return 2;
        }
    }
    memset(&out, 0, sizeof out);
    if (!begin_cleanup_model(&in, &out)) {
        fprintf(stderr, "model rejected the inputs\n");
        return 1;
    }
    printf("ok=1 path=%d instr=%u stub_calls=%u stub_arg=%#x r0=%u "
           "r4=%#x sp=%#x written=%u writes=",
           (int)out.path, out.instructions, out.stub_calls, out.stub_arg,
           out.r0_final, out.r4_final, out.sp_final, out.written_bytes);
    for (i = 0; (uint32_t)i < out.write_count; i++) {
        printf("%s%#x=%#x", i ? "," : "", out.writes[i].addr,
               out.writes[i].value);
    }
    printf(" obj_saved=%#x obj_counter=%#x obj_word0=%#x obj_word1=%#x "
           "obj_slot=%#x ret_saved=%#x ret_counter=%#x ret_word0=%#x "
           "ret_word1=%#x ret_slot=%#x\n",
           out.obj_final.saved, out.obj_final.counter, out.obj_final.word0,
           out.obj_final.word1, out.obj_final.slot, out.ret_final.saved,
           out.ret_final.counter, out.ret_final.word0, out.ret_final.word1,
           out.ret_final.slot);
    return 0;
}
