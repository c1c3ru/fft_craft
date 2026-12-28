#!/usr/bin/env python3
"""Structural contract for the `single_known_callee_branched_v1` proof
class (branched-class spec, 2026-12-25): a function with exactly ONE
call to a KNOWN callee on EVERY path, an acyclic CFG with internal-only
branches, a single return, and an accounted literal pool.

First instance: `__cxa_begin_cleanup` (0x2ca195, Thumb, 60 B).

Scope name: single_known_callee_branched_v1.

Unlike the straight-line mould (`semantic_single_call_contract.py`),
this contract does NOT do a linear sweep: the pool would be read as
code (the `bxns` at 0x2ca1ce is data, not code). It walks the CFG from
the entry and accounts the tail (padding + pool) byte by byte.

Like the mould, this never claims certification: the live differential
(stubbed callee, per-path scenarios) and the human review stay outside
this module. Return forms and the PC-write test are the mould's
(`_is_return`, `_writes_pc`, including the D1/D2 corrections).

Conservative rules beyond the spec's letter (fail-closed, documented):
- an `it` (Thumb-2 IT block) rejects: path enumeration assumes
  branch-only control flow, and an IT block would break that
  assumption silently;
- the tail must be a single suffix region (padding, then pool); a hole
  in the middle of the body rejects.
"""
from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB
from capstone.arm import (
    ARM_INS_BL,
    ARM_INS_BLX,
    ARM_OP_IMM,
    ARM_OP_MEM,
    ARM_REG_PC,
)

from semantic_single_call_contract import _is_return, _writes_pc

SCOPE = "single_known_callee_branched_v1"
CONTROL_FLOW_CLAIM = (
    "acyclic CFG, exactly one bl to the declared callee on every path, "
    "branches internal only, single return, literal pool accounted"
)
MAX_INSTRUCTIONS = 128
MAX_PATHS = 16
MAX_CONDITIONAL_BRANCHES = 8

_COND_CODES = {"eq", "ne", "cs", "hs", "cc", "lo", "mi", "pl", "vs",
               "vc", "hi", "ls", "ge", "lt", "gt", "le", "al"}
_TRAPS = {"svc", "bkpt", "udf"}


def _base_mnemonic(insn):
    """Mnemonic without a `.w` suffix (`b.w` -> `b`, `beq.w` -> `beq`)."""
    return insn.mnemonic.split(".")[0]


def _imm_target(insn):
    """Immediate branch target, or None if the instruction has none.
    `b<cond>` takes operands[0]; `cbz`/`cbnz` take operands[1]."""
    ops = insn.operands
    if _base_mnemonic(insn) in ("cbz", "cbnz"):
        if len(ops) != 2 or ops[1].type != ARM_OP_IMM:
            return None
        return ops[1].imm
    if len(ops) != 1 or ops[0].type != ARM_OP_IMM:
        return None
    return ops[0].imm


def _branch_info(insn):
    """(is_branch, is_conditional, target, condition) for branch
    instructions; (False, False, None, None) otherwise. `b`, `b<cond>`,
    `cbz` and `cbnz` are branches here; `bl`/`blx` are calls, not
    branches."""
    base = _base_mnemonic(insn)
    if base == "b":
        return True, False, _imm_target(insn), "b"
    if base.startswith("b") and base[1:] in _COND_CODES:
        return True, True, _imm_target(insn), base
    if base in ("cbz", "cbnz"):
        return True, True, _imm_target(insn), base
    return False, False, None, None


def _is_nop_slot(md, chunk, addr, is_thumb):
    """True if `chunk` (one slot) is a padding NOP: Thumb `mov r8, r8`
    (2 B); ARM `nop` or `mov r0, r0` (4 B)."""
    insns = list(md.disasm(chunk, addr))
    if len(insns) != 1 or insns[0].size != len(chunk):
        return False
    insn = insns[0]
    if is_thumb:
        return insn.mnemonic == "mov" and insn.op_str == "r8, r8"
    return insn.mnemonic == "nop" or (
        insn.mnemonic == "mov" and insn.op_str == "r0, r0")


def _literal_targets(insns, is_thumb):
    """Set of literal addresses referenced by `ldr [pc, #imm]` in the
    reachable set. Thumb: Align(insn+4, 4) + disp; ARM: Align(insn+8, 4)
    + disp."""
    targets = set()
    for insn in insns:
        if insn.mnemonic != "ldr":
            continue
        for op in insn.operands:
            if op.type != ARM_OP_MEM:
                continue
            mem = op.mem
            if mem.base != ARM_REG_PC or mem.index != 0:
                continue
            pc = insn.address + (4 if is_thumb else 8)
            targets.add((pc & ~3) + mem.disp)
    return targets


def _walk(code, entry, is_thumb):
    """CFG walk from `entry` over `code` (the declared window).
    Returns (insns, successors, reason): `insns` maps address ->
    Capstone instruction, `successors` maps address -> ordered list of
    successor addresses ([fall] for straight-line and `bl`, [target]
    for `b`, [fall, target] for conditional branches, [] for the
    return), and `reason` is "" on success. On failure `reason` names
    the violated rule (R6, cycles, is detected later, in enumeration).
    """
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB if is_thumb else CS_MODE_ARM)
    md.detail = True
    end = entry + len(code)
    insns = {}
    successors = {}
    frontier = [entry]
    while frontier:
        addr = frontier.pop()
        if addr in insns:
            continue
        if addr < entry or addr >= end:
            return insns, successors, (
                "R1: successor %#x outside the declared window "
                "[%#x, %#x)" % (addr, entry, end))
        for other_addr, other in insns.items():
            if other_addr < addr < other_addr + other.size:
                return insns, successors, (
                    "R1: %#x lands inside the instruction at %#x"
                    % (addr, other_addr))
        off = addr - entry
        decoded = list(md.disasm(code[off:off + 8], addr))
        if not decoded:
            return insns, successors, "R1: undecodable bytes at %#x" % addr
        insn = decoded[0]
        if addr + insn.size > end:
            return insns, successors, (
                "R1: instruction at %#x overruns the declared window"
                % addr)
        insns[addr] = insn
        base = _base_mnemonic(insn)
        if base in _TRAPS:
            return insns, successors, "R10: trap instruction at %#x" % addr
        if insn.id == ARM_INS_BLX or base in ("tbb", "tbh"):
            return insns, successors, (
                "R4: indirect or table branch at %#x" % addr)
        if base == "it":
            return insns, successors, (
                "R-IT: IT block at %#x (path enumeration assumes "
                "branch-only control flow)" % addr)
        fall = addr + insn.size
        if insn.id == ARM_INS_BL:
            # The callee is outside the window: the call is not
            # followed; its target is checked by R2, not walked.
            successors[addr] = [fall]
        elif _is_return(insn):
            successors[addr] = []
        else:
            is_branch, is_cond, target, _cond = _branch_info(insn)
            if is_branch:
                if target is None:
                    return insns, successors, (
                        "R5: branch at %#x without an immediate target"
                        % addr)
                if is_cond:
                    # Conditional: both edges (fall-through first).
                    successors[addr] = (
                        [fall, target] if target != fall else [fall])
                else:
                    # Unconditional `b`: the target only -- the
                    # fall-through is NOT an edge (this is what keeps
                    # the pool bytes out of the walk).
                    successors[addr] = [target]
            elif _writes_pc(insn):
                return insns, successors, (
                    "R4: direct PC write at %#x" % addr)
            else:
                successors[addr] = [fall]
        for succ in successors[addr]:
            if succ not in insns:
                frontier.append(succ)
    return insns, successors, ""


def _enumerate_paths(entry, return_site, successors):
    """All entry->return paths as instruction-address lists.
    Returns (paths, reason); reason is "" on success. A successor
    already on the current path is a cycle (R6); more than MAX_PATHS
    paths rejects (R11). Fall-through is visited before the branch
    target (deterministic DFS order); consumers must compare paths as
    sets, not as ordered lists."""
    paths = []

    def dfs(addr, path):
        if addr == return_site:
            paths.append(list(path))
            if len(paths) > MAX_PATHS:
                return "R11: more than %d entry->return paths" % MAX_PATHS
            return ""
        if not successors[addr]:
            return "R8: non-return sink at %#x" % addr
        for succ in successors[addr]:
            if succ in path:
                return "R6: cycle involving %#x" % succ
            err = dfs(succ, path + [succ])
            if err:
                return err
        return ""

    err = dfs(entry, [entry])
    if err:
        return [], err
    return paths, ""


def _check_tail(code, entry, insns, is_thumb):
    """Tail accounting (R9). Returns (padding_bytes, pool_words,
    pool_literals, reason). The tail is the single suffix of the
    window outside the reachable set: 0+ NOP slots, then pool words
    each referenced by an `ldr [pc, #imm]` (strict pool, Q-D5).
    `pool_words` holds the pool word addresses."""
    covered = bytearray(len(code))
    for addr, insn in insns.items():
        off = addr - entry
        for i in range(insn.size):
            covered[off + i] = 1
    try:
        first_free = covered.index(0)
    except ValueError:
        return 0, [], {}, ""
    if any(covered[first_free:]):
        return 0, [], {}, "R9: unexplained bytes inside the reachable body"
    tail_off = first_free
    tail_addr = entry + tail_off
    tail = code[tail_off:]
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB if is_thumb else CS_MODE_ARM)
    md.detail = True
    slot = 2 if is_thumb else 4
    pos = 0
    padding = 0
    while pos + slot <= len(tail):
        if _is_nop_slot(md, tail[pos:pos + slot], tail_addr + pos, is_thumb):
            pos += slot
            padding += slot
        else:
            break
    pool = tail[pos:]
    if len(pool) % 4:
        return 0, [], {}, (
            "R9: pool region is %d bytes (not a whole number of words)"
            % len(pool))
    pool_start = tail_addr + pos
    if pool and pool_start % 4:
        return 0, [], {}, (
            "R9: pool starts at %#x (not 4-byte aligned)" % pool_start)
    pool_words = []
    pool_literals = {}
    for i in range(0, len(pool), 4):
        word = int.from_bytes(pool[i:i + 4], "little")
        pool_words.append(pool_start + i)
        pool_literals[pool_start + i] = word
    referenced = _literal_targets(insns.values(), is_thumb)
    for addr in sorted(referenced):
        if addr not in pool_literals:
            return 0, [], {}, (
                "R9: literal at %#x is not in the pool region" % addr)
    for addr in sorted(pool_literals):
        if addr not in referenced:
            return 0, [], {}, (
                "R9: pool word at %#x is never referenced" % addr)
    return padding, pool_words, pool_literals, ""


def analyze_branched_body(code, address, callee, is_thumb=False):
    """Full branched-class analysis of `code` (the declared window
    starting at `address`; for Thumb, `address` may be the marked
    (odd) or the physical (even) entry -- both normalise to the
    physical entry). Returns a dict with `ok`, `reason`, `paths`,
    `branch_sites`, `pool_literals`, `return_site`, `path_count`,
    `instruction_count`, `reachable` and `tail`."""
    entry = address & ~1 if is_thumb else address
    result = {
        "ok": False, "reason": "",
        "paths": [], "branch_sites": [], "pool_literals": {},
        "return_site": None, "path_count": 0, "instruction_count": 0,
        "reachable": [], "tail": {"padding_bytes": 0, "pool_words": []},
    }
    if not code:
        result["reason"] = "R1: empty body"
        return result
    insns, successors, reason = _walk(code, entry, is_thumb)
    if reason:
        result["reason"] = reason
        return result
    result["instruction_count"] = len(insns)
    result["reachable"] = sorted(insns)
    if len(insns) > MAX_INSTRUCTIONS:
        result["reason"] = (
            "R11: %d reachable instructions (limit %d)"
            % (len(insns), MAX_INSTRUCTIONS))
        return result
    bl_sites = [a for a, i in insns.items() if i.id == ARM_INS_BL]
    if len(bl_sites) != 1:
        result["reason"] = (
            "R2: expected exactly one bl, found %d" % len(bl_sites))
        return result
    bl_site = bl_sites[0]
    bl_insn = insns[bl_site]
    if len(bl_insn.operands) != 1 or bl_insn.operands[0].type != ARM_OP_IMM:
        result["reason"] = "R2: bl at %#x has no immediate target" % bl_site
        return result
    if bl_insn.operands[0].imm != callee:
        result["reason"] = (
            "R2: bl at %#x targets %#x, not the declared callee %#x"
            % (bl_site, bl_insn.operands[0].imm, callee))
        return result
    branch_sites = []
    cond_count = 0
    for addr in sorted(insns):
        is_branch, is_cond, target, cond = _branch_info(insns[addr])
        if is_branch:
            branch_sites.append(
                {"site": addr, "target": target, "condition": cond})
            if is_cond:
                cond_count += 1
    if cond_count > MAX_CONDITIONAL_BRANCHES:
        result["reason"] = (
            "R11: %d conditional branches (limit %d)"
            % (cond_count, MAX_CONDITIONAL_BRANCHES))
        return result
    result["branch_sites"] = branch_sites
    returns = [a for a, i in insns.items() if _is_return(i)]
    if len(returns) != 1:
        result["reason"] = (
            "R8: expected exactly one return, found %d" % len(returns))
        return result
    return_site = returns[0]
    if successors[return_site]:
        result["reason"] = "R8: return at %#x has successors" % return_site
        return result
    for addr, succs in successors.items():
        if not succs and addr != return_site:
            result["reason"] = "R8: non-return sink at %#x" % addr
            return result
    result["return_site"] = return_site
    paths, reason = _enumerate_paths(entry, return_site, successors)
    if reason:
        result["reason"] = reason
        return result
    for path in paths:
        if bl_site not in path:
            result["reason"] = (
                "R3: path %s does not include the bl at %#x"
                % (path, bl_site))
            return result
    result["paths"] = paths
    result["path_count"] = len(paths)
    padding, pool_words, pool_literals, reason = _check_tail(
        code, entry, insns, is_thumb)
    if reason:
        result["reason"] = reason
        return result
    result["tail"] = {"padding_bytes": padding, "pool_words": pool_words}
    result["pool_literals"] = pool_literals
    result["ok"] = True
    return result


def is_single_known_callee_branched(code, address, callee,
                                    is_thumb=False):
    """Structural check for the branched single-known-callee class."""
    return analyze_branched_body(code, address, callee, is_thumb)["ok"]
