#!/usr/bin/env python3
"""B01 / issue #494: static stack-discipline proof for A32 returns.

For one declared entry, follow every direct edge (``B``, fall-through, ``BL`` with an
assumed return) to a fixed point, tracking symbolically: the stack-pointer offset
from the entry, the content of each stack slot (``r4_0`` = "r4 as it was at entry")
and which registers still hold their entry values. At every return (``pop {..., pc}``
or ``bx lr``) the analysis proves, or refuses to prove, that:

  * control returns to the entry's ``lr`` (the PC slot holds ``lr_0``);
  * the stack pointer is back at its entry value;
  * each callee-saved register (r4-r11) holds its entry value again.

When paths join, the state is merged conservatively (registers kept only if
unmodified on every path; slots kept only if equal on every path). Paths that join
with different stack-pointer offsets are a real conflict and stay ``unresolved``.

This is STATIC evidence under stated assumptions (calls preserve ``sp``, r4-r11 and
the stack above ``sp``; stores through other pointers do not alias the stack;
indirect edges are not followed). It is not a semantic certificate.
"""
from collections import deque

from capstone.arm import (
    ARM_CC_AL, ARM_CC_INVALID, ARM_INS_ADD, ARM_INS_B, ARM_INS_BL, ARM_INS_BLX,
    ARM_INS_BX, ARM_INS_LDM, ARM_INS_LDR, ARM_INS_MOV, ARM_INS_POP, ARM_INS_PUSH,
    ARM_INS_STMDB, ARM_INS_STR, ARM_INS_SUB, ARM_OP_IMM, ARM_OP_MEM, ARM_OP_REG,
    ARM_REG_PC, ARM_REG_SP,
)

ALIASES = {"sb": "r9", "sl": "r10", "fp": "r11", "ip": "r12"}
ORDER = {**{f"r{i}": i for i in range(13)}, "sp": 13, "lr": 14, "pc": 15}
CALLEE_SAVED = tuple(f"r{i}" for i in range(4, 12))
CALL_CLOBBERED = frozenset({"r0", "r1", "r2", "r3", "r12", "lr"})
ALL_REGS = frozenset(f"r{i}" for i in range(13)) | {"lr"}
MAX_NODE_VISITS = 20000

PROVEN = "proven_return_to_entry_lr_sp_balanced"
UNRESOLVED = "unresolved"


def h(value):
    return f"{value:08x}"


def reg_name(md, reg):
    name = md.reg_name(reg)
    return ALIASES.get(name, name)


def _store(stack, offset, token):
    return frozenset((o, t) for o, t in stack if o != offset) | {(offset, token)}


def _token(unmod, name):
    return f"{name}_0" if name in unmod else "x"


def _slot(stack, offset):
    for o, t in stack:
        if o == offset:
            return t
    return None


def _regs(md, ins, skip_base):
    names = [reg_name(md, op.reg) for op in ins.operands if op.type == ARM_OP_REG]
    return names[1:] if skip_base else names


def _is_sp_base(md, ins):
    return (bool(ins.operands) and ins.operands[0].type == ARM_OP_REG
            and reg_name(md, ins.operands[0].reg) == "sp" and bool(ins.writeback))


def _merge(old, new):
    """Join two states; ``None`` when their stack-pointer offsets disagree."""
    if old[0] != new[0]:
        return None
    unmod = old[1] & new[1]
    stack = frozenset(old[2] & new[2])
    return (old[0], unmod, stack)


def _in(windows, pc):
    return pc % 4 == 0 and any(lo <= pc < hi for lo, hi in windows)


def analyze_entry(read_word, windows, entry, md):
    """Analyse one entry to a fixed point; see the module docstring.

    ``windows`` is a list of ``(lo, hi)`` intervals the analysis may follow edges in.
    Returns a dict with ``returns``, ``edges`` (taken ``B``/``BL`` edges with the
    final stack state at their source), ``unresolved``, ``conflicts``, ``node_states``
    and ``visited``. ``read_word(pc)`` gives the 4 bytes at ``pc`` or ``None``.
    """
    result = {"entry": h(entry), "returns": [], "edges": [], "unresolved": [],
              "conflicts": [], "visited": 0}
    states, queued = {}, set()
    queue = deque()
    return_sites, edge_sites, unresolved = {}, {}, {}
    conflicts = {}

    def flow(target, state, via):
        if not _in(windows, target):
            unresolved[(via, "edge_leaves_window", target)] = {
                "at": h(via), "reason": "edge_leaves_window", "target": h(target & 0xFFFFFFFF)}
            return
        if target not in states:
            states[target] = state
        else:
            merged = _merge(states[target], state)
            if merged is None:
                conflicts[(target, via)] = {
                    "at": h(target), "from": h(via),
                    "reason": "stack_pointer_differs_at_join"}
                return
            if merged == states[target]:
                return
            states[target] = merged
        if target not in queued:
            queued.add(target)
            queue.append(target)

    if not _in(windows, entry):
        result["unresolved"].append({"at": h(entry), "reason": "entry_not_analyzable"})
        result["node_states"] = {}
        return result
    flow(entry, (0, ALL_REGS, frozenset()), entry)

    visits = 0
    while queue:
        pc = queue.popleft()
        queued.discard(pc)
        visits += 1
        if visits > MAX_NODE_VISITS:
            unresolved[(pc, "analysis_step_budget_exceeded", 0)] = {
                "at": h(pc), "reason": "analysis_step_budget_exceeded"}
            break
        sp, unmod, stack = states[pc]
        raw = read_word(pc)
        decoded = list(md.disasm(raw, pc)) if raw is not None and len(raw) == 4 else []
        if len(decoded) != 1 or decoded[0].size != 4:
            unresolved[(pc, "undecodable_a32_slot", 0)] = {"at": h(pc), "reason": "undecodable_a32_slot"}
            continue
        ins = decoded[0]
        cond = ins.cc not in (ARM_CC_AL, ARM_CC_INVALID)
        nxt = pc + 4

        def unmodeled(reason):
            unresolved[(pc, reason, 0)] = {"at": h(pc), "reason": reason}

        if ins.id == ARM_INS_B:
            if not ins.operands or ins.operands[0].type != ARM_OP_IMM:
                unmodeled("non_immediate_branch")
            else:
                target = ins.operands[0].imm & 0xFFFFFFFF
                edge_sites[(pc, target, "branch")] = None
                flow(target, (sp, unmod, stack), pc)
            if cond:
                flow(nxt, (sp, unmod, stack), pc)
        elif ins.id in (ARM_INS_BL, ARM_INS_BLX):
            if ins.operands and ins.operands[0].type == ARM_OP_IMM:
                edge_sites[(pc, ins.operands[0].imm & 0xFFFFFFFF, "call")] = None
            else:
                unmodeled("indirect_call_unresolved")
            flow(nxt, (sp, unmod - CALL_CLOBBERED, stack), pc)  # assumed return
        elif ins.id == ARM_INS_BX:
            if ins.operands and ins.operands[0].type == ARM_OP_REG \
                    and reg_name(md, ins.operands[0].reg) == "lr":
                return_sites[pc] = ("bx_lr", cond, None)
            else:
                unmodeled("bx_indirect_unresolved")
            if cond:
                flow(nxt, (sp, unmod, stack), pc)
        elif ins.id == ARM_INS_MOV and ins.op_str.replace(" ", "") == "pc,lr":
            return_sites[pc] = ("mov_pc_lr", cond, None)
            if cond:
                flow(nxt, (sp, unmod, stack), pc)
        elif ins.id in (ARM_INS_PUSH, ARM_INS_STMDB) and (
                ins.id == ARM_INS_PUSH or _is_sp_base(md, ins)):
            if cond:
                unmodeled("conditional_stack_operation")
                continue
            names = sorted(_regs(md, ins, ins.id == ARM_INS_STMDB), key=ORDER.__getitem__)
            new_sp = sp - 4 * len(names)
            new_stack = stack
            for i, name in enumerate(names):
                new_stack = _store(new_stack, new_sp + 4 * i, _token(unmod, name))
            flow(nxt, (new_sp, unmod, new_stack), pc)
        elif ins.id in (ARM_INS_POP, ARM_INS_LDM) and (
                ins.id == ARM_INS_POP or _is_sp_base(md, ins)):
            names = sorted(_regs(md, ins, ins.id == ARM_INS_LDM), key=ORDER.__getitem__)
            if "pc" in names:
                return_sites[pc] = ("pop_pc", cond, tuple(names))
                if cond:
                    flow(nxt, (sp, unmod, stack), pc)
            elif cond:
                unmodeled("conditional_stack_operation")
            else:
                new_unmod = unmod
                for i, name in enumerate(names):
                    token = _slot(stack, sp + 4 * i) or "x"
                    new_unmod = new_unmod | {name} if token == f"{name}_0" else new_unmod - {name}
                flow(nxt, (sp + 4 * len(names), new_unmod, stack), pc)
        elif ins.id in (ARM_INS_ADD, ARM_INS_SUB) and len(ins.operands) == 3 \
                and ins.operands[0].type == ARM_OP_REG and ins.operands[0].reg == ARM_REG_SP \
                and ins.operands[1].type == ARM_OP_REG and ins.operands[1].reg == ARM_REG_SP \
                and ins.operands[2].type == ARM_OP_IMM:
            if cond:
                unmodeled("conditional_stack_operation")
                continue
            delta = int(ins.operands[2].imm)
            flow(nxt, (sp + delta if ins.id == ARM_INS_ADD else sp - delta, unmod, stack), pc)
        elif ins.id in (ARM_INS_STR, ARM_INS_LDR) and len(ins.operands) >= 2 \
                and ins.operands[1].type == ARM_OP_MEM and ins.operands[1].mem.base == ARM_REG_SP:
            if cond or ins.operands[0].type != ARM_OP_REG or ins.operands[0].reg == ARM_REG_PC \
                    or ins.operands[1].mem.index != 0:
                unmodeled("conditional_stack_operation" if cond else "unmodeled_stack_access")
                continue
            name = reg_name(md, ins.operands[0].reg)
            disp = ins.operands[1].mem.disp
            if len(ins.operands) >= 3 and ins.operands[2].type == ARM_OP_IMM:   # post-index
                address, new_sp = sp, sp + int(ins.operands[2].imm)
            elif ins.writeback:                                                  # pre-index
                address, new_sp = sp + disp, sp + disp
            else:
                address, new_sp = sp + disp, sp
            if ins.id == ARM_INS_STR:
                flow(nxt, (new_sp, unmod, _store(stack, address, _token(unmod, name))), pc)
            else:
                token = _slot(stack, address) or "x"
                new_unmod = unmod | {name} if token == f"{name}_0" else unmod - {name}
                flow(nxt, (new_sp, new_unmod, stack), pc)
        else:
            _read, written = ins.regs_access()
            names = {reg_name(md, r) for r in written}
            if ARM_REG_PC in written:
                unmodeled("unmodeled_pc_write")
                if cond:
                    flow(nxt, (sp, unmod - names, stack), pc)
            elif ARM_REG_SP in written:
                unmodeled("unmodeled_sp_write")
            elif any(op.type == ARM_OP_MEM and op.mem.base == ARM_REG_SP for op in ins.operands):
                unmodeled("unmodeled_stack_access")
            else:
                flow(nxt, (sp, unmod - names, stack), pc)

    # Judge returns and edges only now, with the converged states.
    for pc in sorted(return_sites):
        kind, cond, names = return_sites[pc]
        if pc not in states:
            continue
        sp, unmod, stack = states[pc]
        if kind == "pop_pc":
            token, after_unmod = "x", unmod
            for i, name in enumerate(names):
                slot = _slot(stack, sp + 4 * i) or "x"
                if name == "pc":
                    token = slot
                else:
                    after_unmod = after_unmod | {name} if slot == f"{name}_0" else after_unmod - {name}
            after_sp = sp + 4 * len(names)
        else:
            token, after_unmod, after_sp = ("lr_0" if "lr" in unmod else "x"), unmod, sp
        problems = []
        if token != "lr_0":
            problems.append("return_address_not_entry_lr")
        if after_sp != 0:
            problems.append("sp_not_balanced")
        modified = [r for r in CALLEE_SAVED if r not in after_unmod]
        if modified:
            problems.append("callee_saved_not_restored")
        if conflicts:
            problems.append("stack_pointer_conflict_at_a_join")
        result["returns"].append({
            "site": h(pc), "kind": kind, "conditional": cond,
            "verdict": UNRESOLVED if problems else PROVEN, "problems": problems,
            "sp_at_return": after_sp, "return_slot_token": token,
            "callee_saved_not_restored": modified})
    for (src, dst, kind) in sorted(edge_sites):
        if src in states:
            sp, unmod, stack = states[src]
            result["edges"].append({
                "from": h(src), "to": h(dst), "kind": kind, "sp": sp,
                "lr_unmodified": "lr" in unmod,
                "frame": sorted((o, t) for o, t in stack)})
    result["unresolved"] = sorted(unresolved.values(), key=lambda u: (u["at"], u["reason"]))
    result["conflicts"] = sorted(conflicts.values(), key=lambda c: (c["at"], c["from"]))
    result["visited"] = len(states)
    result["node_states"] = dict(states)
    return result
