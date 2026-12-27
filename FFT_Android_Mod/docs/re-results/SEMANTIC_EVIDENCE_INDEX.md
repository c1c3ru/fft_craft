# ARM review evidence index

Static ARM-mode disassembly only. Reachability is heuristic; unvisited slots may be literal data. No semantic equivalence is proved.

ELF SHA-256: `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`

Evidence collected: **13/13** pending functions.
Evidence schema: v2

These reports do not constitute semantic verification.

| Address | Function | Evidence |
|---|---|---|
| `002c9b11` | __gxx_personality_v0 | [Evidence](semantic-evidence/002c9b11.md) |
| `002cb0c0` | __gedf2 | [Evidence](semantic-evidence/002cb0c0.md) |
| `002cb4ac` | __aeabi_ul2f | [Evidence](semantic-evidence/002cb4ac.md) |
| `002cabdc` | __aeabi_ul2d | [Evidence](semantic-evidence/002cabdc.md) |
| `002cb830` | __gesf2 | [Evidence](semantic-evidence/002cb830.md) |
| `002cb484` | __floatunsisf | [Evidence](semantic-evidence/002cb484.md) |
| `002c9a25` | operator new[](unsigned int) | [Evidence](semantic-evidence/002c9a25.md) |
| `002c9115` | operator delete(void*) | [Evidence](semantic-evidence/002c9115.md) |
| `002c9121` | operator delete[](void*) | [Evidence](semantic-evidence/002c9121.md) |
| `002ca215` | __cxa_call_unexpected | [Evidence](semantic-evidence/002ca215.md) |
| `002ca125` | __cxa_type_match | [Evidence](semantic-evidence/002ca125.md) |
| `002c99b5` | operator new(unsigned int) | [Evidence](semantic-evidence/002c99b5.md) |
| `002ca195` | __cxa_begin_cleanup | [Evidence](semantic-evidence/002ca195.md) |
