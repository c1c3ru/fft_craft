#include <stdint.h>

/* Models the 7-element affinity-matching loop inside EvaluationFunction
 * (0x277c74-0x277c90 in libgl2jni.so armeabi), confirmed by direct
 * disassembly:
 *
 *   277c74: ldrh ip, [r1, #0x1a]
 *   277c78: ldrh r0, [r2, #0x36]
 *   277c7c: add  r1, r1, #2
 *   277c80: add  r2, r2, #2
 *   277c84: cmp  ip, r0
 *   277c88: addeq r6, r6, #0x33      <- per_match_bonus, real immediate 0x33 (51)
 *   277c8c: subs r3, r3, #1
 *   277c90: bne  277c74                (loop runs exactly 7 times, r3 starts at 7)
 *
 * per_match_bonus is parameterized (not a constant 51) only so this
 * model can be driven at both the real immediate (0x33/51) and the
 * hypothetical doubled immediate (0x66/102) referenced in
 * docs/AI_DIFFICULTY_RESEARCH.md section 6 -- the loop's structure,
 * comparison and 7-iteration count are read directly from the real
 * bytes, not invented.
 */
uint32_t elemental_bonus_loop_model(const uint16_t ability_affinity[7],
                                     const uint16_t target_affinity[7],
                                     uint32_t initial_bonus,
                                     uint32_t per_match_bonus) {
    uint32_t bonus = initial_bonus;
    for (int i = 0; i < 7; i++) {
        if (ability_affinity[i] == target_affinity[i]) {
            bonus += per_match_bonus;
        }
    }
    return bonus;
}
