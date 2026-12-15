# ARM semantic review triage

Unverified checkpoints: **16**; core targets: **11**.

These are structural observations, not semantic equivalence proofs.

| Review reason | Total | Core |
|---|---:|---:|
| coverage_below_95 | 15 | 11 |
| resolved_jump_table_check | 1 | 0 |

## Highest priority evidence collection

| Address | Function | Coverage | Reason | Next check |
|---|---|---:|---|---|
| `002c9b11` | __gxx_personality_v0 | 90.21% | coverage_below_95 | Disassemble uncovered blocks and side effects |
| `0027fe84` | Savedata_Load(unsigned char*, int*) | 94.79% | coverage_below_95 | Disassemble uncovered blocks and side effects |
| `002b3464` | Boot_Init() | 92.0% | coverage_below_95 | Disassemble uncovered blocks and side effects |
| `002cb0c0` | __gedf2 | 92.11% | coverage_below_95 | Disassemble uncovered blocks and side effects |
| `002cb4ac` | __aeabi_ul2f | 82.86% | coverage_below_95 | Disassemble uncovered blocks and side effects |
| `002cabdc` | __aeabi_ul2d | 75.86% | coverage_below_95 | Disassemble uncovered blocks and side effects |
| `002cb830` | __gesf2 | 89.66% | coverage_below_95 | Disassemble uncovered blocks and side effects |
| `002cb484` | __floatunsisf | 80.0% | coverage_below_95 | Disassemble uncovered blocks and side effects |
| `002c9a25` | operator new[](unsigned int) | 30.0% | coverage_below_95 | Disassemble uncovered blocks and side effects |
| `002c9115` | operator delete(void*) | 83.33% | coverage_below_95 | Disassemble uncovered blocks and side effects |
| `002c9121` | operator delete[](void*) | 75.0% | coverage_below_95 | Disassemble uncovered blocks and side effects |
| `000ab4b0` | CEGL2_FBO::ErrorGL(char const*, char const*, unsigned int) | 90.48% | resolved_jump_table_check | Verify guard, all cases and default path |
| `002ca215` | __cxa_call_unexpected | 73.88% | coverage_below_95 | Disassemble uncovered blocks and side effects |
| `002ca125` | __cxa_type_match | 91.07% | coverage_below_95 | Disassemble uncovered blocks and side effects |
| `002c99b5` | operator new(unsigned int) | 76.32% | coverage_below_95 | Disassemble uncovered blocks and side effects |
| `002ca195` | __cxa_begin_cleanup | 80.0% | coverage_below_95 | Disassemble uncovered blocks and side effects |

Approval requires instruction-level control-flow evidence, input/output invariants, and ideally differential tests or execution traces. Do not change needs_review solely from these summaries.
