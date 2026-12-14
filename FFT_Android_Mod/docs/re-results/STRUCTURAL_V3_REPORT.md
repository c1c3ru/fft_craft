# Structural analyzer v3 — migration and coverage

Automatic structural acceptance checks all ARM instruction slots, candidate PC-relative data words, unresolved flow and jump-table bounds/targets. It is **not semantic equivalence**.

| Metric | Count |
|---|---:|
| v3 checkpoints | 1261 |
| Legacy checkpoint records unchanged | 1741 |
| v3 structurally accepted | 1241 |
| v3 still under review | 20 |
| Archived v2 originals | 1201 |
| Referenced candidate literal words | 3174 |
| Unexplained instruction slots | 312 |
| Independently checked jump tables | 38 |
| Unsafe / unresolved checked tables | 0 |

## Remaining v3 review examples

| Address | Unexplained slots | Reason |
|---|---:|---|
| `000ab4b0` | 0 | instruction_conflict |
| `0027fe84` | 0 | instruction_conflict |
| `002b3464` | 0 | instruction_conflict |
| `002c9115` | 0 | thumb_requires_call_and_return_review |
| `002c9121` | 0 | thumb_requires_call_and_return_review |
| `002c99b5` | 0 | thumb_trailing_bytes_or_partial_cfg |
| `002c9a25` | 0 | thumb_trailing_bytes_or_partial_cfg |
| `002c9b11` | 0 | thumb_trailing_bytes_or_partial_cfg |
| `002ca125` | 0 | thumb_trailing_bytes_or_partial_cfg |
| `002ca195` | 0 | thumb_trailing_bytes_or_partial_cfg |
| `002ca215` | 0 | thumb_trailing_bytes_or_partial_cfg |
| `002ca8a0` | 123 | unexplained_code_slots |
| `002ca8a4` | 123 | unexplained_code_slots |
| `002cabdc` | 7 | unexplained_code_slots |
| `002cac50` | 42 | unexplained_code_slots |
| `002cb0c0` | 3 | unexplained_code_slots |
| `002cb484` | 2 | unexplained_code_slots |
| `002cb4ac` | 6 | unexplained_code_slots |
| `002cb830` | 3 | unexplained_code_slots |
| `002ccf98` | 3 | unexplained_code_slots |

## Migration contract

Original v2 JSON checkpoints are archived in `structural-v2/` on first upgrade; unprocessed checkpoints remain untouched.
A ruleset fingerprint prevents repeating unchanged v3 checkpoints, but changed rules trigger selective reruns.
Missing instructions, ambiguous literal words and unsafe table targets remain in review.
