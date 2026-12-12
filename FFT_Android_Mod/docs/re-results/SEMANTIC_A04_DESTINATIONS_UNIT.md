# A04.2 — five destinations closed as bounded units

ELF SHA-256: bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc

| Destination | Contract boundary | Cases | Status |
|---|---|---:|---|
| 000714dc | PLT veneer -> imported `free` (R_ARM_JUMP_SLOT 0x347d84); libc body not executed | 32 | modeled |
| 000714e8 | PLT veneer -> imported `malloc` (R_ARM_JUMP_SLOT 0x347d88); libc body not executed | 32 | modeled |
| 000ab674 | CEGL2_SHADER::Load prologue -> arrival at BL 0x000b6620; callee/strcpy not executed | 32 | modeled |
| 000b461c | CINPUT_IF_TOUCH::DeleteDevice whole 56-byte function incl. both leaves | 64 | modeled |
| 002b1bb0 | AppEngine_Dialog_OnClose whole 28-byte function; R0==0 tail-calls SetParam(global,45,0) | 64 | modeled |

Differential Unicorn x independent Python model on original ELF bytes: PC trace, R0-R12, SP/LR, NZCV, reads/writes and sentinel memory checked per case. D1/D2 cases overlap the earlier veneer executor's 64 cases; coverages are not summed.

Unknown / not claimed: imported free/malloc bodies and their runtime addresses, CEGL2_SHADER::Load beyond the first BL, whole-program equivalence, Android runtime behaviour. A04 remains in_progress (#441/#464 open). No new certificates.
