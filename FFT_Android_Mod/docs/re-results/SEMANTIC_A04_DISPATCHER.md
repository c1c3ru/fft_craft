# A04 — execução integrada do dispatcher ARM e getter (ELF original)

ELF original SHA256: `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc`.

## Hipótese semântica a validar com estado controlado

O destino `0x000b6c58`, identificado pela [auditoria estática original](SEMANTIC_A04_DESTINATIONS.md), possui estes 4 opcodes A32:

```asm
000b6c58  ldr r3, [r0, #8]
000b6c5c  add r2, r2, r1, lsl #2
000b6c60  ldr r0, [r3, r2, lsl #2]
000b6c64  bx  lr
```

Quatro endereços A02 carregam `R2` com 0, 1, 2 e 3 antes de `B 0x000b6c58`, sem modificar o restante. Com `R0` apontando para um objeto sintético e `R1=row`, o contrato independente é:

- ler ponteiro para vetor de palavras em `R0+8`, guardando-o em `R3`;
- calcular `R2 = column + 4*row` com wrap-around ARM32;
- ler palavra em `vetor + 4*R2`, retorná-la em `R0`;
- retornar ao `LR` original, preservando demais registros, SP/LR, flags e memória.

O outro destino curto `0x000b8a18` tem `LDR R0,[R0,#8]` e `BX LR`. Será comparado a um modelo independente de leitura de 32 bits.

**Gate exigido pelo CI:** quatro callers originais × quatro valores de row × oito seeds × quatro estados NZCV = **512 testes integrados**; getter = **32 testes**; total esperado **544**. Comparar PC trace real, duas leituras esperadas no dispatcher, uma no getter, ausência de escrituras, conteúdo integral de regiões sintéticas e sentinelas, R0–R12, SP/LR, CPSR e checkpoint reprodutível. Nenhum certificado novo.

**Resultado comprovado no ELF original:** [workflow #40750531709](https://github.com/c1c3ru/fft_craft/actions/runs/40750531709) (run canônica — head `d34259e` da PR #407 mergeada), artifact `real-elf-250-static-audit` ID `12843397708`, commit `d34259e`: **4 callers / 512 testes diferenciais + 1 getter / 32 testes = 544 execuções**, sem falhas, sem certificados adicionais e checkpoint reproduzido byte por byte. Memória sintética controlada e dois acessos por cenário do dispatcher; nenhum código externo a esses blocos foi executado. (A run #40749838024 / artifact `12842678515` / commit `dbedd42d`, citada aqui antes, foi uma run anterior da branch da PR #407, supersedida pelo head mergeado; os números 512/32/544 são os mesmos nas duas runs. Correção de citação, A04.7, 2026-12-13.)

**Atualização — fronteiras (2026-12-12, A04.2/A04.4):** os cinco destinos restantes foram fechados como unidade até a fronteira (224 casos, PR #683 + workflow PR #690, run #43): `000714dc` (PLT `free`), `000714e8` (PLT `malloc`), `000ab674` (prólogo até o `BL 0x000b6620`), `000b461c` (função inteira) e `002b1bb0` (função inteira, fallthrough classificado) — ver `SEMANTIC_A04_DESTINATIONS.md`. O auto-loop `002a1268` foi classificado na A04.4 (`TransRotPers`, 4 bytes, `B` para si mesmo; reachability UNRESOLVED parcial — chamador interno `TransRotPers3` referencia 3× e ambos os símbolos são GLOBAL exportados, mas nenhum chamador em runtime foi demonstrado; terminação não alegada). Nenhum cenário sintético estabelece equivalência global do jogo ou dos valores reais de Android.
