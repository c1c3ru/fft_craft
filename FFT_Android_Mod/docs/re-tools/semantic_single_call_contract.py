#!/usr/bin/env python3
"""Structural contract for the T12.2 proof class beyond BX LR and
`pure_leaf_copy_v1` (RE_COMPLETUDE_TASKS.md T12; spec T06-T12-570-560.md,
Q2 decidida 2026-12-17 16:27 -03): a straight-line function with exactly
ONE call to a KNOWN callee, executed under an EXPLICIT stub.

Scope name: single_known_callee_stub_v1.

Like semantic_leaf_copy_contract.py, this never claims certification:
the live differential (stubbed callee, argument forwarding, return
propagation) and the human review stay outside this module. What this
module makes checkable, not just claimed:

- every byte decodes (no gap, no data island);
- exactly one `bl`, and its target is the declared callee -- a second
  call, a `blx`, or a call to any other address fails;
- no other branch of any kind (no conditional, no loop, no tail-call);
- ends in an explicit return (`pop {pc}` / `ldm ..., {pc}` / `bx lr`),
  not fall-off;
- no computed jump / direct PC write outside the final return: any
  instruction whose destination register is PC is rejected, whatever
  its mnemonic (`add`/`sub`/`ldr`/`mov`/`orr`/..., or an `ldm` loading
  PC) -- a closed mnemonic list cannot cover every ALU form the
  disassembler can render.

The callee's own behaviour is NOT covered here: the stub contract
(return codes, argument meaning) lives in the per-function differ
(`semantic_single_call_differ.py`), and the callee internals stay out
of scope until the callee itself is read (see T12.570).
"""
from capstone import Cs, CS_AC_WRITE, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB
from capstone.arm import ARM_INS_BL, ARM_OP_IMM, ARM_OP_REG, ARM_REG_PC

SCOPE = "single_known_callee_stub_v1"
CONTROL_FLOW_CLAIM = (
    "single straight-line block, exactly one bl to the declared callee, "
    "ending in return; every other control transfer is rejected"
)


def bl_targets(code: bytes, address: int, is_thumb: bool = False) -> list[int]:
    """All direct `bl` targets in the body, in order. Empty if the body
    does not decode fully (fail-closed: the caller must treat that as a
    structural failure, not as 'zero calls')."""
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB if is_thumb else CS_MODE_ARM)
    md.detail = True
    insns = list(md.disasm(code, address))
    if sum(i.size for i in insns) != len(code) or not insns:
        return []
    targets = []
    for insn in insns:
        if insn.id == ARM_INS_BL:
            ops = insn.operands
            if len(ops) == 1 and ops[0].type == ARM_OP_IMM:
                targets.append(ops[0].imm)
    return targets


def _is_return(insn) -> bool:
    """True for an explicit return form: `bx` (any register -- the
    historical form is `bx lr`), `pop {pc}` (Capstone also renders the
    multi-register `ldm ..., {pc}` and the `ldr pc, [sp], #4` form as
    `pop`), or the single-register `ldm sp!, {pc}` -- Capstone renders
    that one as `ldm`, not `pop` (D1: the old code only recognised `pop`
    here, so a mid-body `ldm sp!, {pc}` passed as an ordinary
    instruction)."""
    if insn.mnemonic == "bx":
        return True
    if insn.mnemonic.startswith("pop") and "pc" in insn.op_str:
        return True
    if insn.mnemonic.startswith("ldm") and "pc" in insn.op_str:
        return True
    return False


def _writes_pc(insn) -> bool:
    """True if any destination operand of the instruction is PC (D2).
    Uses the Capstone operand access flags, not a closed mnemonic list:
    `sub`/`orr`/`eor`/`mvn`/`rsb`/..., `ldr pc, ...` and `ldm` loading
    PC all write PC and are caught the same way, while a PC used as a
    *source* (`str pc, [sp]`, `cmp pc, ...`) is read-only and is not.
    Return forms are decided by `_is_return` before this is consulted.
    """
    return any(
        op.type == ARM_OP_REG and op.reg == ARM_REG_PC
        and (op.access & CS_AC_WRITE)
        for op in insn.operands
    )


def is_single_known_callee(code: bytes, address: int, callee: int,
                           is_thumb: bool = False) -> bool:
    """Structural check for the single-known-callee class."""
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB if is_thumb else CS_MODE_ARM)
    md.detail = True
    insns = list(md.disasm(code, address))
    consumed = sum(i.size for i in insns)
    if consumed != len(code):
        return False  # a gap means undecodable bytes or a stray data island
    if not insns:
        return False
    bl_seen = []
    for i, insn in enumerate(insns):
        mnem, ops = insn.mnemonic, insn.op_str
        is_last = i == len(insns) - 1
        if mnem == "bl":
            bl_seen.append(insn)
            continue
        if mnem.startswith("blx"):
            return False  # indirect / interworking call: callee not statically known
        if _is_return(insn):
            if not is_last:
                return False  # early return -- not a single straight-line block
            continue
        if mnem.startswith("b") and not mnem.startswith(("bic", "bfc", "bkpt")):
            return False  # any other branch, conditional or not
        if _writes_pc(insn):
            return False  # computed jump / direct PC write outside bx|pop{pc}|ldm{pc}
    if len(bl_seen) != 1:
        return False  # zero calls is pure-leaf territory; two+ is another class
    only = bl_seen[0]
    if len(only.operands) != 1 or only.operands[0].type != ARM_OP_IMM:
        return False
    if only.operands[0].imm != callee:
        return False  # the one call must go to the declared callee
    last = insns[-1]
    if not _is_return(last):
        return False  # must end in an explicit return, not fall off the end
    return True
