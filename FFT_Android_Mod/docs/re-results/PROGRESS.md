# Reverse engineering progress

Binary SHA-256: `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`

| Metric | Quantity |
|---|---:|
| Inventory total | 6,455 functions / 1,837,392 bytes |
| Previously analyzed in CSV | 5,952 functions / 1,778,840 bytes |
| JSON checkpoints (all statuses) | 3,002 |
| Newly accepted structurally | 2,982 functions / 310,584 bytes |
| Needs review | 20 functions |
| Core targets in inventory | 4,642 functions |
| Core targets checkpointed | 2,345 functions |
| Core accepted structurally | 2,334 functions |
| Core needs review | 11 functions |
| Core not yet checkpointed | 0 functions |
| Not yet checkpointed | 0 functions / 0 bytes |

## Checkpoint status

| Status | Functions |
|---|---:|
| auto_structural | 2,982 |
| needs_review | 20 |

## Review queue (largest first)

| Address | Function | Bytes | Coverage % | Resolved tables | Unresolved tables |
|---|---|---:|---:|---:|---:|
| `002ca8a0` | __subdf3 (needs_review) | 688 | 28.49 | 0 | 0 |
| `002ca8a4` | __adddf3 (needs_review) | 684 | 28.07 | 0 | 0 |
| `002cac50` | __muldf3 (needs_review) | 620 | 72.9 | 0 | 0 |
| `000ab4b0` | CEGL2_FBO::ErrorGL(char const*, char const*, unsigned int) (needs_review) | 420 | 90.48 | 1 | 0 |
| `002c9b11` | __gxx_personality_v0 (needs_review) | 388 | 90.21 | 0 | 0 |
| `0027fe84` | Savedata_Load(unsigned char*, int*) (needs_review) | 384 | 94.79 | 0 | 0 |
| `002b3464` | Boot_Init() (needs_review) | 300 | 92.0 | 0 | 0 |
| `002ca215` | __cxa_call_unexpected (needs_review) | 268 | 73.88 | 0 | 0 |
| `002cb0c0` | __gedf2 (needs_review) | 152 | 92.11 | 0 | 0 |
| `002cb4ac` | __aeabi_ul2f (needs_review) | 140 | 82.86 | 0 | 0 |
| `002cb830` | __gesf2 (needs_review) | 116 | 89.66 | 0 | 0 |
| `002cabdc` | __aeabi_ul2d (needs_review) | 116 | 75.86 | 0 | 0 |
| `002ca125` | __cxa_type_match (needs_review) | 112 | 91.07 | 0 | 0 |
| `002c99b5` | operator new(unsigned int) (needs_review) | 76 | 76.32 | 0 | 0 |
| `002ca195` | __cxa_begin_cleanup (needs_review) | 60 | 80.0 | 0 | 0 |
| `002cb484` | __floatunsisf (needs_review) | 40 | 80.0 | 0 | 0 |
| `002ccf98` | _Unwind_DeleteException (needs_review) | 32 | 62.5 | 0 | 0 |
| `002c9a25` | operator new[](unsigned int) (needs_review) | 20 | 30.0 | 0 | 0 |
| `002c9115` | operator delete(void*) (needs_review) | 12 | 83.33 | 0 | 0 |
| `002c9121` | operator delete[](void*) (needs_review) | 8 | 75.0 | 0 | 0 |

> Structural acceptance does not establish semantic equivalence.
> Counts distinguish historical CSV statuses, new accepted checkpoints, and review cases.
