#!/usr/bin/env python3
"""T06.570: bounded direct microexecution of the original callees.

Callees (issue #570):
  0x002ce07c -- Thumb->ARM veneer called by _ZdlPv (operator delete);
               resolves through PLT stub 8 to the imported `free`.
  0x002c99b4 -- _Znwj (operator new, 76 bytes), called by _Znaj;
               calls the malloc veneer 0x2ce06c, the new-handler getter
               0x2c99a0, the throw helper 0x2c8ee4, and __cxa helpers.

Method (same discipline as PR #569): execute the ORIGINAL bytes of the
callee in Unicorn, with every external transfer replaced by an explicit,
recorded stub (BX LR + argument/return recording). No real heap, no real
libc, no real unwinder is executed. What is NOT executed is stated per
case; a path that needs a real allocator/unwinder stops at the limit and
is reported as a gap, never simulated as proof.

Cases:
  V-free      -- veneer 0x2ce07c with the free GOT slot stubbed: R0 is
                 forwarded unchanged to free; control returns to the
                 wrapper's LR; SP/R3 untouched.
  N-malloc-ok -- _Znwj with the malloc GOT slot stubbed to return a fixed
                 scratch pointer: malloc is called once with the exact
                 requested size; _Znwj returns the stub pointer; R4/SP
                 restored; the new-handler/throw path is not taken.
  N-malloc-0  -- _Znwj with the malloc GOT slot stubbed to return 0 and
                 the new-handler getter stubbed to return 0: _Znwj calls
                 the throw helper 0x2c8ee4 with R0 == 4, and the run stops
                 deliberately at that call (the real throw never returns).
                 The throw helper itself is NOT executed; real allocation
                 of the exception object, memset, __cxa_throw and
                 unwinding are runtime limits, see report.

The new-handler getter 0x2c99a0 is stubbed, not executed: its literal
pool computation (word 0x01714b1e at 0x2c99b0, ADD R0,PC) yields
0x019de4c6, which is not file-backed in the ELF; resolving that
computation is a separate open question, not a premise of this proof.
"""
import argparse
import json
import struct
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB
from capstone.arm import ARM_INS_BL, ARM_INS_BLX, ARM_OP_IMM
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_PROT_ALL
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
    UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_SP,
)

import b01_overlap_elf_evidence as original

PINNED_ELF_SHA = original.PINNED_ELF_SHA
PAGE = 0x1000
STACK_BASE = 0x70000000
STACK_INIT = STACK_BASE + 0x800
RETURN_PC = 0x00300000
SCRATCH_PTR = 0x60000000
SAVED_R3 = 0x13579BDF
SAVED_R4 = 0x2468ACE0

FREE_VENEER = 0x002CE07C
FREE_PLT = 0x000714DC
FREE_GOT = 0x00347D84
MALLOC_VENEER = 0x002CE06C
MALLOC_PLT = 0x000714E8
MALLOC_GOT = 0x00347D88
NEW = 0x002C99B4
NEW_SIZE = 76
GETTER = 0x002C99A0
THROW_HELPER = 0x002C8EE4
END_CLEANUP = 0x002CA114
CALL_UNEXPECTED = 0x002CA214

BX_LR = bytes.fromhex("7047")
ARM_BX_LR = bytes.fromhex("1eff2fe1")  # PLT/GOT targets run in ARM state
THUMB_NOP = bytes.fromhex("00bf")


def fmt(value):
    return "0x%08x" % value


def plt_stub_index(elf, stub_addr):
    """Resolve a PLT stub address to its imported symbol via .rel.plt order."""
    dynsym = elf.get_section_by_name(".dynsym")
    rels = list(elf.get_section_by_name(".rel.plt").iter_relocations())
    plt_base = elf.get_section_by_name(".plt")["sh_addr"]
    index = (stub_addr - (plt_base + 20)) // 12
    if (stub_addr - (plt_base + 20)) % 12 or not 0 <= index < len(rels):
        raise ValueError("PLT stub address is not on the 12-byte grid")
    return dynsym.get_symbol(rels[index]["r_info_sym"]).name, index


def resolve_veneer(elf, stream, addr):
    """A bx-pc veneer: Thumb `bx pc; mov r8,r8`, ARM ldr/add, word -> target."""
    code, _ = original.read_executable(elf, stream, addr, 16)
    if code is None or len(code) != 16 or code[:4] != bytes.fromhex("7847c046"):
        raise ValueError("Veneer does not start with bx pc; mov r8,r8")
    if code[4:12] != bytes.fromhex("00c09fe50ff08ce0"):
        raise ValueError("Veneer ARM stub is not ldr ip,[pc]; add pc,ip,pc")
    word = struct.unpack_from("<i", code, 12)[0]
    return (addr + 16) + word


def verify_veneer_chain(elf, stream, veneer, expect_plt, expect_symbol):
    target = resolve_veneer(elf, stream, veneer)
    if target != expect_plt:
        raise ValueError("Veneer 0x%08x resolves to 0x%08x, not 0x%08x"
                         % (veneer, target, expect_plt))
    name, _ = plt_stub_index(elf, target)
    if name != expect_symbol:
        raise ValueError("PLT stub 0x%08x is %s, not %s"
                         % (target, name, expect_symbol))
    stub, _ = original.read_executable(elf, stream, expect_plt, 12)
    if stub is None or len(stub) != 12:
        raise ValueError("PLT stub bytes are not file-backed")
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    insns = list(md.disasm(stub, expect_plt))
    if [i.mnemonic for i in insns] != ["add", "add", "ldr"]:
        raise ValueError("PLT stub is not add; add; ldr pc")
    return {"veneer": fmt(veneer), "plt_stub": fmt(target),
            "imported_symbol": name, "stub_bytes": stub.hex()}


def verify_new_body(elf, stream):
    code, _ = original.read_executable(elf, stream, NEW, NEW_SIZE)
    if code is None or len(code) != NEW_SIZE:
        raise ValueError("operator new body is not file-backed")
    # The last 4 bytes are the literal pool tail (B01_THUMB_PARTIAL_CFG_730:
    # gap 0x2c99fc-0x2c9a00, literal_pool_tail); only the first 72 bytes
    # are code. The pool word is pinned, not interpreted here.
    pool_word = struct.unpack_from("<I", code, NEW_SIZE - 4)[0]
    if pool_word != 0xFFFFFF17:
        raise ValueError("operator new literal pool word changed: 0x%08x"
                         % pool_word)
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    md.detail = True
    insns = list(md.disasm(code[:NEW_SIZE - 4], NEW))
    if sum(i.size for i in insns) != NEW_SIZE - 4:
        raise ValueError("operator new code does not decode to 72 bytes")
    by_addr = {i.address: i for i in insns}
    if (by_addr[NEW].mnemonic != "push"
            or by_addr[NEW].op_str.replace(" ", "") != "{r4,lr}"):
        raise ValueError("operator new prologue changed")
    if (by_addr[0x2C99CE].mnemonic != "pop"
            or by_addr[0x2C99CE].op_str.replace(" ", "") != "{r4,pc}"):
        raise ValueError("operator new success-path return changed")
    direct = {}
    for insn in insns:
        if insn.id in (ARM_INS_BL, ARM_INS_BLX) and len(insn.operands) == 1 \
                and insn.operands[0].type == ARM_OP_IMM:
            direct[insn.address] = int(insn.operands[0].imm) & 0xFFFFFFFF
    expect = {
        0x2C99BA: 0x2C99A0, 0x2C99C6: MALLOC_VENEER, 0x2C99D2: THROW_HELPER,
        0x2C99D8: 0x2C9954, 0x2C99E6: 0x2C8F60, 0x2C99EE: END_CLEANUP,
        0x2C99F2: CALL_UNEXPECTED,
    }
    if direct != expect:
        raise ValueError("operator new direct-call set changed: %s" % direct)
    return {"start": fmt(NEW), "size": NEW_SIZE,
            "direct_calls": {fmt(k): fmt(v) for k, v in sorted(direct.items())},
            "indirect_call": "blx r0 at 0x002c99c2 (new-handler, unresolved target)"}


class BoundedRun:
    """One bounded Unicorn run over original bytes + explicit stubs.

    code_stubs: {address: handler} -- BX LR is written AT the address
        (direct BL targets such as the new-handler getter).
    got_stubs: {got_slot_address: handler} -- the slot must hold a
        POINTER to stub code (that is what the PLT stub loads), so BX LR
        is written at a dedicated code address and the slot is filled
        with that address.
    """

    GOT_CODE_BASE = 0x50000000

    def __init__(self, code_stubs=None, got_stubs=None):
        self.u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        self.stubs = dict(code_stubs or {})
        self.events = []
        self.unexpected_pc = False
        self.returned = False
        pages = {RETURN_PC, STACK_BASE}
        for address in self.stubs:
            pages.add(address & ~(PAGE - 1))
        for i, slot in enumerate(got_stubs or {}):
            code_addr = self.GOT_CODE_BASE + i * PAGE
            self.stubs[code_addr] = got_stubs[slot]
            pages.add(code_addr & ~(PAGE - 1))
            pages.add(slot & ~(PAGE - 1))
        for page in pages:
            try:
                self.u.mem_map(page, PAGE, UC_PROT_ALL)
            except Exception:
                pass
        for address in (code_stubs or {}):
            self.u.mem_write(address, BX_LR)
        for i, slot in enumerate(got_stubs or {}):
            code_addr = self.GOT_CODE_BASE + i * PAGE
            # The PLT stub jumps here in ARM state, so BX LR must be an
            # ARM encoding, not the Thumb one used for direct BL targets.
            self.u.mem_write(code_addr, ARM_BX_LR)
            self.u.mem_write(slot, struct.pack("<I", code_addr))
        self.u.mem_write(RETURN_PC, THUMB_NOP)
        self.u.hook_add(UC_HOOK_CODE, self._on_code)

    def map_original(self, address, data):
        page = address & ~(PAGE - 1)
        try:
            self.u.mem_map(page, PAGE, UC_PROT_ALL)
        except Exception:
            pass
        self.u.mem_write(address, data)

    def _on_code(self, uc, addr, size, user):
        if addr == RETURN_PC:
            self.returned = True
            uc.emu_stop()
            return
        if addr in self.stubs:
            self.events.append({"stub": fmt(addr),
                                "r0": uc.reg_read(UC_ARM_REG_R0),
                                "lr": fmt(uc.reg_read(UC_ARM_REG_LR))})
            self.stubs[addr](uc)
            return
        if addr & 0xFFFFF000 in (0x002C9000, 0x002CE000, 0x00071000,
                                 0x00347000, 0x50000000):
            return  # original code page: observe silently
        self.unexpected_pc = True
        uc.emu_stop()

    def run(self, entry, r0, r1=0, r3=SAVED_R3, r4=SAVED_R4):
        if not 0 <= r0 <= 0xFFFFFFFF or not 0 <= r1 <= 0xFFFFFFFF:
            raise ValueError("Expected explicit uint32_t arguments")
        self.u.reg_write(UC_ARM_REG_CPSR, 0x30)
        self.u.reg_write(UC_ARM_REG_R0, r0)
        self.u.reg_write(UC_ARM_REG_R3, r3)
        self.u.reg_write(UC_ARM_REG_R4, r4)
        self.u.reg_write(UC_ARM_REG_SP, STACK_INIT)
        self.u.reg_write(UC_ARM_REG_LR, RETURN_PC | 1)
        self.u.emu_start(entry | 1, 0xFFFFFFFF, timeout=2_000_000, count=200)
        return {
            "returned": self.returned,
            "unexpected_pc": self.unexpected_pc,
            "events": self.events,
            "final_r0": self.u.reg_read(UC_ARM_REG_R0),
            "final_r3": self.u.reg_read(UC_ARM_REG_R3),
            "final_r4": self.u.reg_read(UC_ARM_REG_R4),
            "final_sp": self.u.reg_read(UC_ARM_REG_SP),
            "final_pc": fmt(self.u.reg_read(UC_ARM_REG_PC) & ~1),
        }


def case_free_veneer(elf, stream, input_r0):
    """Execute the original delete veneer + PLT stub; free itself is stubbed."""
    chain = verify_veneer_chain(elf, stream, FREE_VENEER, FREE_PLT, "free")
    veneer, _ = original.read_executable(elf, stream, FREE_VENEER, 16)
    stub, _ = original.read_executable(elf, stream, FREE_PLT, 12)
    got_page = FREE_GOT & ~(PAGE - 1)
    calls = []

    def on_free(uc):
        calls.append(uc.reg_read(UC_ARM_REG_R0))
        uc.reg_write(UC_ARM_REG_R0, 0)

    run = BoundedRun(got_stubs={FREE_GOT: on_free})
    run.map_original(FREE_VENEER, veneer)
    run.map_original(FREE_PLT, stub)
    run.u.mem_map(SCRATCH_PTR & ~(PAGE - 1), PAGE, UC_PROT_ALL)
    result = run.run(FREE_VENEER, input_r0)
    if not result["returned"] or result["unexpected_pc"]:
        raise AssertionError("free veneer run did not return to sentinel")
    if len(calls) != 1 or calls[0] != input_r0:
        raise AssertionError("free was not called once with the input pointer")
    if result["final_sp"] != STACK_INIT or result["final_r3"] != SAVED_R3:
        raise AssertionError("free veneer disturbed SP/R3")
    return {"case": "V-free", "input_r0": fmt(input_r0),
            "veneer_chain": chain, "free_calls": len(calls),
            "free_arg_r0": fmt(calls[0]),
            "returned_to_sentinel": result["returned"],
            "sp_r3_preserved": True,
            "real_free_executed": False,
            "limit": "libc free heap semantics NOT executed; GOT slot stubbed"}


def case_new_malloc_ok(elf, stream, size):
    """Execute the original _Znwj success path; malloc is stubbed."""
    body = verify_new_body(elf, stream)
    veneer, _ = original.read_executable(elf, stream, MALLOC_VENEER, 16)
    stub, _ = original.read_executable(elf, stream, MALLOC_PLT, 12)
    code, _ = original.read_executable(elf, stream, NEW, NEW_SIZE)
    malloc_calls = []

    def on_malloc(uc):
        malloc_calls.append(uc.reg_read(UC_ARM_REG_R0))
        uc.reg_write(UC_ARM_REG_R0, SCRATCH_PTR)

    run = BoundedRun(got_stubs={MALLOC_GOT: on_malloc})
    run.map_original(NEW, code)
    run.map_original(MALLOC_VENEER, veneer)
    run.map_original(MALLOC_PLT, stub)
    run.u.mem_map(SCRATCH_PTR & ~(PAGE - 1), PAGE, UC_PROT_ALL)
    result = run.run(NEW, size)
    if not result["returned"] or result["unexpected_pc"]:
        raise AssertionError("operator new run did not return to sentinel")
    if len(malloc_calls) != 1 or malloc_calls[0] != size:
        raise AssertionError("malloc was not called once with the size")
    if result["final_r0"] != SCRATCH_PTR:
        raise AssertionError("operator new did not forward the malloc result")
    if result["final_sp"] != STACK_INIT or result["final_r4"] != SAVED_R4:
        raise AssertionError("operator new disturbed SP/R4")
    return {"case": "N-malloc-ok", "input_size": size, "body": body,
            "malloc_calls": len(malloc_calls),
            "malloc_arg_r0": malloc_calls[0],
            "returned_r0": fmt(result["final_r0"]),
            "returned_to_sentinel": result["returned"],
            "sp_r4_preserved": True,
            "new_handler_path_taken": False,
            "real_malloc_executed": False,
            "limit": "libc malloc heap semantics NOT executed; GOT slot stubbed"}


def case_new_malloc_fail(elf, stream):
    """Execute the original _Znwj failure path up to the throw helper call.

    The run stops deliberately AT the throw-helper call: the real throw
    never returns (it allocates an exception object, constructs
    std::bad_alloc and unwinds), so there is no sentinel return on this
    path. The observable is the call sequence and arguments up to the
    throw; everything after it is the runtime limit.
    """
    body = verify_new_body(elf, stream)
    veneer, _ = original.read_executable(elf, stream, MALLOC_VENEER, 16)
    stub, _ = original.read_executable(elf, stream, MALLOC_PLT, 12)
    code, _ = original.read_executable(elf, stream, NEW, NEW_SIZE)
    malloc_calls = []
    getter_calls = []
    throw_calls = []

    def on_malloc(uc):
        malloc_calls.append(uc.reg_read(UC_ARM_REG_R0))
        uc.reg_write(UC_ARM_REG_R0, 0)

    def on_getter(uc):
        getter_calls.append(uc.reg_read(UC_ARM_REG_R0))
        uc.reg_write(UC_ARM_REG_R0, 0)  # no new-handler installed

    def on_throw(uc):
        throw_calls.append(uc.reg_read(UC_ARM_REG_R0))
        uc.emu_stop()  # deliberate stop: the real throw never returns

    run = BoundedRun(code_stubs={GETTER: on_getter, THROW_HELPER: on_throw},
                     got_stubs={MALLOC_GOT: on_malloc})
    run.map_original(NEW, code)
    run.map_original(MALLOC_VENEER, veneer)
    run.map_original(MALLOC_PLT, stub)
    result = run.run(NEW, 64)
    if result["unexpected_pc"]:
        raise AssertionError("operator new failure path left the modeled code")
    if len(malloc_calls) != 1 or malloc_calls[0] != 64:
        raise AssertionError("malloc was not called once with size 64")
    if len(getter_calls) != 1:
        raise AssertionError("new-handler getter was not called once")
    if len(throw_calls) != 1 or throw_calls[0] != 4:
        raise AssertionError("throw helper was not called once with R0 == 4")
    if result["returned"]:
        raise AssertionError("failure path unexpectedly returned to sentinel")
    return {"case": "N-malloc-fail", "input_size": 64, "body": body,
            "malloc_calls": len(malloc_calls),
            "getter_calls": len(getter_calls),
            "getter_returned": 0,
            "throw_helper_calls": len(throw_calls),
            "throw_helper_arg_r0": throw_calls[0],
            "stopped_at_throw_helper_call": True,
            "returned_to_sentinel": False,
            "real_throw_executed": False,
            "limit": ("exception object allocation, memset, __cxa_throw and "
                      "unwinding NOT executed; run stops at the throw-helper "
                      "call because the real throw never returns; needs "
                      "runtime (#464/emulator) for a real throw")}


def audit(binary):
    if original.sha256(binary) != PINNED_ELF_SHA:
        raise ValueError("ELF provenance mismatch")
    cases = []
    with binary.open("rb") as stream:
        elf = ELFFile(stream)
        if elf.elfclass != 32 or elf["e_machine"] != "EM_ARM" or not elf.little_endian:
            raise ValueError("Expected original little-endian ARM ELF32")
        for input_r0 in (SCRATCH_PTR, 0):
            cases.append(case_free_veneer(elf, stream, input_r0))
        for size in (0, 1, 64, 0x10000):
            cases.append(case_new_malloc_ok(elf, stream, size))
        cases.append(case_new_malloc_fail(elf, stream))
    return {
        "schema": 1,
        "issue": 570,
        "subtask": "T06.570",
        "original_elf_sha256": PINNED_ELF_SHA,
        "cases_passed": len(cases),
        "cases": cases,
        "direct_proof": {
            "0x002ce07c": ("veneer + PLT stub executed with original bytes; "
                           "R0 forwarded to free; real free NOT executed"),
            "0x002c99b4": ("original _Znwj bytes executed on success path "
                           "(malloc stubbed) and on failure path up to the "
                           "throw-helper call; real malloc/throw NOT executed"),
        },
        "runtime_gaps": [
            "real libc free heap release (needs a real heap/runtime)",
            "real libc malloc backing store (needs a real heap/runtime)",
            "real std::bad_alloc throw + unwind (needs personality/unwinder runtime)",
            "new-handler getter literal computation (0x2c99b0 word 0x01714b1e "
            "-> 0x019de4c6, not file-backed; open question)",
            "indirect new-handler call blx r0 at 0x2c99c2 (no handler installed "
            "in these cases; a real handler needs runtime)",
        ],
        "new_semantic_certificates": 0,
        "new_structural_approvals": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.binary.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
    print("T06_570_CALLEE_CASES_PASSED=%d" % result["cases_passed"])
    print("T06_570_NEW_CERTIFICATES=0")


if __name__ == "__main__":
    main()
