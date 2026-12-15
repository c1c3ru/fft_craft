# Priority ARM conditional-path contracts

ELF SHA-256: `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`

These are locally observed CMP/TST -> conditional branch edges; they are not dominance claims, execution traces, complete path constraints or proof of semantic equivalence.

## `002c9b11` — __gxx_personality_v0

Thumb-tagged address: local ARM CMP/TST branch contract extraction not supported; no predicate is inferred.

## `0027fe84` — Savedata_Load(unsigned char*, int*)

Observed direct compare/branch pairs: **5**; local bitmask sequences: **0**.

Modeled ARM CFG nodes: **91**; entry-reachable: **91**; unmodeled outgoing edges/transfers: **1**.

Modeled dominators are calculated only for nodes reachable from the function entry. They do not establish dominance across unknown incoming edges, indirect transfers, exceptions or callees.

A route in this graph is a candidate, not a proven executable path. An absent route may be due to unresolved indirect jumps, callee effects, missing code or exceptional control flow.

| Compare / branch | Taken edge | Fallthrough edge |
|---|---|---|
| `0x27ff24` cmp r0, #1; `0x27ff28` beq #0x27ff44 | r0 == 0x1 → `0x27ff44` | r0 != 0x1 → `0x27ff2c` |
| `0x27ff3c` cmp r5, r0; `0x27ff40` beq #0x27ff98 | r5 == r0 → `0x27ff98` | r5 != r0 → `0x27ff44` |
| `0x27ff44` cmp r4, #0; `0x27ff48` beq #0x27ff5c | r4 == 0x0 → `0x27ff5c` | r4 != 0x0 → `0x27ff4c` |
| `0x27ff68` cmp r2, r3; `0x27ff6c` bne #0x27ffe8 | r2 != r3 → `0x27ffe8` | r2 == r3 → `0x27ff70` |
| `0x27ffc4` cmp r4, #0; `0x27ffc8` beq #0x27ffdc | r4 == 0x0 → `0x27ffdc` | r4 != 0x0 → `0x27ffcc` |

### Local memory-bit effects and direct incoming edges

No conservative consecutive LDR/BIC-or-ORR/STR sequence identified.


## `002b3464` — Boot_Init()

Observed direct compare/branch pairs: **4**; local bitmask sequences: **0**.

Modeled ARM CFG nodes: **69**; entry-reachable: **69**; unmodeled outgoing edges/transfers: **1**.

Modeled dominators are calculated only for nodes reachable from the function entry. They do not establish dominance across unknown incoming edges, indirect transfers, exceptions or callees.

A route in this graph is a candidate, not a proven executable path. An absent route may be due to unresolved indirect jumps, callee effects, missing code or exceptional control flow.

| Compare / branch | Taken edge | Fallthrough edge |
|---|---|---|
| `0x2b34ec` cmp r0, #1; `0x2b34f0` beq #0x2b3548 | r0 == 0x1 → `0x2b3548` | r0 != 0x1 → `0x2b34f4` |
| `0x2b34f8` cmp r4, #3; `0x2b34fc` bne #0x2b349c | r4 != 0x3 → `0x2b349c` | r4 == 0x3 → `0x2b3500` |
| `0x2b3538` cmp r2, r3; `0x2b353c` bne #0x2b3570 | r2 != r3 → `0x2b3570` | r2 == r3 → `0x2b3540` |
| `0x2b354c` cmp r5, #0; `0x2b3550` beq #0x2b3564 | r5 == 0x0 → `0x2b3564` | r5 != 0x0 → `0x2b3554` |

### Local memory-bit effects and direct incoming edges

No conservative consecutive LDR/BIC-or-ORR/STR sequence identified.


## `002cb0c0` — __gedf2

Observed direct compare/branch pairs: **0**; local bitmask sequences: **0**.

Modeled ARM CFG nodes: **35**; entry-reachable: **35**; unmodeled outgoing edges/transfers: **0**.

Modeled dominators are calculated only for nodes reachable from the function entry. They do not establish dominance across unknown incoming edges, indirect transfers, exceptions or callees.

A route in this graph is a candidate, not a proven executable path. An absent route may be due to unresolved indirect jumps, callee effects, missing code or exceptional control flow.

| Compare / branch | Taken edge | Fallthrough edge |
|---|---|---|
| No directly adjacent CMP/TST-branch pair | — | — |

### Local memory-bit effects and direct incoming edges

No conservative consecutive LDR/BIC-or-ORR/STR sequence identified.


## `002cb4ac` — __aeabi_ul2f

Observed direct compare/branch pairs: **0**; local bitmask sequences: **0**.

Modeled ARM CFG nodes: **29**; entry-reachable: **29**; unmodeled outgoing edges/transfers: **0**.

Modeled dominators are calculated only for nodes reachable from the function entry. They do not establish dominance across unknown incoming edges, indirect transfers, exceptions or callees.

A route in this graph is a candidate, not a proven executable path. An absent route may be due to unresolved indirect jumps, callee effects, missing code or exceptional control flow.

| Compare / branch | Taken edge | Fallthrough edge |
|---|---|---|
| No directly adjacent CMP/TST-branch pair | — | — |

### Local memory-bit effects and direct incoming edges

No conservative consecutive LDR/BIC-or-ORR/STR sequence identified.


## `002cabdc` — __aeabi_ul2d

Observed direct compare/branch pairs: **0**; local bitmask sequences: **0**.

Modeled ARM CFG nodes: **22**; entry-reachable: **22**; unmodeled outgoing edges/transfers: **2**.

Modeled dominators are calculated only for nodes reachable from the function entry. They do not establish dominance across unknown incoming edges, indirect transfers, exceptions or callees.

A route in this graph is a candidate, not a proven executable path. An absent route may be due to unresolved indirect jumps, callee effects, missing code or exceptional control flow.

| Compare / branch | Taken edge | Fallthrough edge |
|---|---|---|
| No directly adjacent CMP/TST-branch pair | — | — |

### Local memory-bit effects and direct incoming edges

No conservative consecutive LDR/BIC-or-ORR/STR sequence identified.


## `002cb830` — __gesf2

Observed direct compare/branch pairs: **0**; local bitmask sequences: **0**.

Modeled ARM CFG nodes: **26**; entry-reachable: **26**; unmodeled outgoing edges/transfers: **0**.

Modeled dominators are calculated only for nodes reachable from the function entry. They do not establish dominance across unknown incoming edges, indirect transfers, exceptions or callees.

A route in this graph is a candidate, not a proven executable path. An absent route may be due to unresolved indirect jumps, callee effects, missing code or exceptional control flow.

| Compare / branch | Taken edge | Fallthrough edge |
|---|---|---|
| No directly adjacent CMP/TST-branch pair | — | — |

### Local memory-bit effects and direct incoming edges

No conservative consecutive LDR/BIC-or-ORR/STR sequence identified.


## `002cb484` — __floatunsisf

Observed direct compare/branch pairs: **0**; local bitmask sequences: **0**.

Modeled ARM CFG nodes: **8**; entry-reachable: **8**; unmodeled outgoing edges/transfers: **1**.

Modeled dominators are calculated only for nodes reachable from the function entry. They do not establish dominance across unknown incoming edges, indirect transfers, exceptions or callees.

A route in this graph is a candidate, not a proven executable path. An absent route may be due to unresolved indirect jumps, callee effects, missing code or exceptional control flow.

| Compare / branch | Taken edge | Fallthrough edge |
|---|---|---|
| No directly adjacent CMP/TST-branch pair | — | — |

### Local memory-bit effects and direct incoming edges

No conservative consecutive LDR/BIC-or-ORR/STR sequence identified.


## `002c9a25` — operator new[](unsigned int)

Thumb-tagged address: local ARM CMP/TST branch contract extraction not supported; no predicate is inferred.

## `002c9115` — operator delete(void*)

Thumb-tagged address: local ARM CMP/TST branch contract extraction not supported; no predicate is inferred.

## `002c9121` — operator delete[](void*)

Thumb-tagged address: local ARM CMP/TST branch contract extraction not supported; no predicate is inferred.

## `000ab4b0` — CEGL2_FBO::ErrorGL(char const*, char const*, unsigned int)

Observed direct compare/branch pairs: **2**; local bitmask sequences: **0**.

Modeled ARM CFG nodes: **95**; entry-reachable: **95**; unmodeled outgoing edges/transfers: **1**.

Modeled dominators are calculated only for nodes reachable from the function entry. They do not establish dominance across unknown incoming edges, indirect transfers, exceptions or callees.

A route in this graph is a candidate, not a proven executable path. An absent route may be due to unresolved indirect jumps, callee effects, missing code or exceptional control flow.

| Compare / branch | Taken edge | Fallthrough edge |
|---|---|---|
| `0xab594` cmp r0, #0; `0xab598` bne #0xab52c | r0 != 0x0 → `0xab52c` | r0 == 0x0 → `0xab59c` |
| `0xab5a4` cmp r2, r3; `0xab5a8` bne #0xab634 | r2 != r3 → `0xab634` | r2 == r3 → `0xab5ac` |

### Local memory-bit effects and direct incoming edges

No conservative consecutive LDR/BIC-or-ORR/STR sequence identified.


## Verification still required

Inspect incomplete/unmodeled CFG predecessor sets, aliasing, effects of callees and compare behavior with execution traces before any semantic approval.
