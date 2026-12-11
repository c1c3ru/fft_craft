"""T33 (RE_COMPLETUDE_TASKS.md) segundo passo: prova de splicing de uma
função que faz chamadas EXTERNAS reais (ao contrário do primeiro passo,
GetSLFormat, que é pura).

Ver docs/re-baseline/T33_STOP_SPLICE_POC_PRD.md e
docs/re-baseline/T33_STOP_SPLICE_POC_SPEC.md pro raciocínio completo. Em
resumo: CSOUND_IF::Stop(int) (0xba684, 124 B) faz 2 chamadas `bl` diretas
(endereço fixo, sem vtable) -- CSOUND_IF::GetEnable() (0xba308) e
CSOUND_IF_SL::Stop(int) (0xbb838, condicional a this->mode==4) -- e um
tail call pra memset@plt (0x714c4). Este teste splica o call site real
0x2b2fbc (dentro de musicPlayer_Stop, bem distante do cluster de áudio)
pra um replacement cross-compilado de verdade via NDK que, ele mesmo,
emite essas mesmas chamadas de volta pro binário original via ponteiro
de função pra endereço fixo -- sem assembly inline.

As 3 chamadas de saída (GetEnable, CSOUND_IF_SL::Stop, memset@plt) são
sempre stubadas (nunca executadas de verdade): a 1ª por uniformidade com
o padrão já usado em test_t25_csoundif_suspend_resume.py; a 2ª porque
rodá-la de verdade puxaria a vtable de CSOUND_IF_SL::Stop, deixada como
pendência pelo PoC anterior; a 3ª porque é um thunk PLT real (confirmado
por desmontagem) que precisaria do linker dinâmico pra rodar sob
Unicorn -- stubada com o mesmo padrão de test_t08_makeheader.py:117-120
(escreve os bytes reais, devolve o ponteiro de destino).

Harness dedicado e pequeno, não differential_harness.run_original --
mesmo motivo do PoC anterior (seu modelo de um único intervalo
[start, end) não cobre executar a partir de um call site real fora
desse intervalo), ver PRD seção 4.
"""
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_PROT_ALL, UC_HOOK_MEM_UNMAPPED
from unicorn.arm_const import (
    UC_ARM_REG_PC, UC_ARM_REG_SP, UC_ARM_REG_LR,
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
)

ROOT = Path(__file__).resolve().parents[2]  # FFT_Android_Mod
SO = ROOT / "src/lib/armeabi/libgl2jni.so"
SPLICE_DIR = ROOT / "native/splice"
NDK_CLANG = Path(
    "/home/c1c3ru/Android/Sdk/ndk/26.1.10909125/toolchains/llvm/prebuilt/"
    "linux-x86_64/bin/armv7a-linux-androideabi21-clang"
)

STOP_ADDR = 0xBA684
CALL_SITE_ADDR = 0x2B2FBC  # real "bl 0xba684" inside musicPlayer_Stop
GET_ENABLE_ADDR = 0xBA308
SL_STOP_ADDR = 0xBB838
MEMSET_ADDR = 0x714C4
SCRATCH_ADDR = 0x650000
PAGE = 0x1000
STACK = 0x700000
RETURN_SENTINEL = 0x6FFFF0

THIS_ADDR = 0x600000
ENTRIES_ADDR = 0x601000
ENTRY_ADDR = 0x602000
CHANNEL = 2

# Pages holding REAL .text bytes that any run (baseline or spliced) may
# touch: the call site itself, the real Stop body (same page as
# GetEnable, 0xba000-0xbaFFF), and the two other stub targets -- mapped
# even though a stub always intercepts before the first real
# instruction there runs, because Unicorn's mem-unmapped check fires on
# the *target* page of the blx itself (same quirk already documented in
# test_t25_csoundifsl_stop.py).
REAL_PAGES = sorted({
    CALL_SITE_ADDR & ~(PAGE - 1),
    STOP_ADDR & ~(PAGE - 1),       # also covers GET_ENABLE_ADDR (0xba308)
    SL_STOP_ADDR & ~(PAGE - 1),
    MEMSET_ADDR & ~(PAGE - 1),
})


def compile_arm_function(source_path: Path) -> bytes:
    """Cross-compiles source_path for real ARM (NDK), returns the raw
    .text bytes of its single function, with sanity checks that this
    is genuinely relocation-free leaf-ish machine code (no data
    relocations -- indirect calls through hardcoded function-pointer
    constants are fine and expected), not an assumption."""
    with tempfile.TemporaryDirectory() as tmp:
        obj_path = Path(tmp) / "out.o"
        subprocess.run(
            [str(NDK_CLANG), "-c", "-O2", "-fno-pic", "-fomit-frame-pointer",
             "-o", str(obj_path), str(source_path)],
            check=True, capture_output=True,
        )
        with obj_path.open("rb") as f:
            elf = ELFFile(f)
            if elf.get_section_by_name(".rel.text") is not None:
                raise ValueError(f"{source_path} produced relocations in .text; "
                                  "not the relocation-free body this PoC assumes")
            text = elf.get_section_by_name(".text")
            symtab = elf.get_section_by_name(".symtab")
            func_syms = [
                sym for sym in symtab.iter_symbols()
                if sym.name and not sym.name.startswith("$")
                and sym["st_shndx"] not in ("SHN_UNDEF", "SHN_ABS")
            ]
            if len(func_syms) != 1:
                raise ValueError(f"{source_path} compiled to {len(func_syms)} symbols, "
                                  "expected exactly 1")
            return text.data()


def patch_bl(at: int, target: int) -> bytes:
    """Returns the 4-byte encoding of an unconditional ARM BL at
    address `at` targeting `target`. Raises if the 24-bit signed
    word-offset range can't reach it -- never silently wraps."""
    delta = target - (at + 8)
    if delta % 4 != 0:
        raise ValueError(f"target {hex(target)} is not 4-byte aligned relative to {hex(at)}")
    imm24 = delta // 4
    if not (-(1 << 23) <= imm24 < (1 << 23)):
        raise ValueError(f"target {hex(target)} is out of BL's 24-bit range from {hex(at)}")
    word = 0xEB000000 | (imm24 & 0xFFFFFF)
    return struct.pack("<I", word)


def _load_text_section():
    with SO.open("rb") as f:
        elf = ELFFile(f)
        text = elf.get_section_by_name(".text")
        return text["sh_addr"], text.data()


def _pack32(value: int) -> bytes:
    return (value & 0xFFFFFFFF).to_bytes(4, "little")


def _build_this(mode: int, sl_this: int) -> bytes:
    buf = bytearray(0x200)
    buf[0x0:0x4] = _pack32(mode)
    buf[0x4:0x8] = _pack32(sl_this)
    buf[0x124:0x128] = _pack32(ENTRIES_ADDR)
    return bytes(buf)


def _build_entries(entry_addr_or_zero: int) -> bytes:
    buf = bytearray(PAGE)
    buf[CHANNEL * 4:CHANNEL * 4 + 4] = _pack32(entry_addr_or_zero)
    return bytes(buf)


def _build_entry(field_0x49: int, field_0x4a: int) -> bytes:
    buf = bytearray(0x90)
    buf[0x49] = field_0x49 & 0xFF
    buf[0x4a] = field_0x4a & 0xFF
    return bytes(buf)


def run_call_site(mode: int, has_entry: bool, field_0x49: int, field_0x4a: int,
                   enabled: int, sl_stop_return: int = 0,
                   byte_override: dict[int, bytes] | None = None,
                   scratch: bytes | None = None, max_instructions: int = 1000):
    """Runs the real `bl` instruction at CALL_SITE_ADDR (patched or
    not, per byte_override), stepping through whatever it calls, with
    GetEnable/CSOUND_IF_SL::Stop/memset@plt always intercepted via
    stubs. Returns (r0, sl_stop_calls) where sl_stop_calls is the list
    of (this_sl, channel) tuples the SL_STOP stub was invoked with."""
    text_base, text_data = _load_text_section()
    byte_override = byte_override or {}
    sl_this_marker = 0xAABBCCDD
    this_bytes = _build_this(mode, sl_this_marker)
    entry_addr = ENTRY_ADDR if has_entry else 0
    entries_bytes = _build_entries(entry_addr)
    entry_bytes = _build_entry(field_0x49, field_0x4a)

    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    for page in REAL_PAGES:
        uc.mem_map(page, PAGE, UC_PROT_ALL)
        off_in_text = page - text_base
        if 0 <= off_in_text < len(text_data):
            uc.mem_write(page, text_data[off_in_text:off_in_text + PAGE])
    for addr, data in byte_override.items():
        uc.mem_write(addr, data)

    if scratch is not None:
        page = SCRATCH_ADDR & ~(PAGE - 1)
        if page not in REAL_PAGES:
            uc.mem_map(page, PAGE, UC_PROT_ALL)
        uc.mem_write(SCRATCH_ADDR, scratch)

    uc.mem_map(THIS_ADDR, PAGE, UC_PROT_ALL)
    uc.mem_write(THIS_ADDR, this_bytes)
    uc.mem_map(ENTRIES_ADDR, PAGE, UC_PROT_ALL)
    uc.mem_write(ENTRIES_ADDR, entries_bytes)
    uc.mem_map(ENTRY_ADDR, PAGE, UC_PROT_ALL)
    uc.mem_write(ENTRY_ADDR, entry_bytes)

    uc.mem_map(STACK, 0x4000, UC_PROT_ALL)
    uc.mem_map(RETURN_SENTINEL & ~(PAGE - 1), PAGE, UC_PROT_ALL)

    error = {"msg": None}
    sl_stop_calls = []

    def on_unmapped(u, access, address, size, value, user):
        error["msg"] = f"unmapped memory access at {hex(address)} -- FAIL"
        return False

    uc.hook_add(UC_HOOK_MEM_UNMAPPED, on_unmapped)

    def intercept(addr) -> bool:
        """If `addr` is a stubbed call target, runs the stub (writing
        r0 and jumping to LR) and returns True. Ported from
        differential_harness.run_original's same-purpose check."""
        if addr == GET_ENABLE_ADDR:
            uc.reg_write(UC_ARM_REG_R0, enabled)
        elif addr == SL_STOP_ADDR:
            this_sl = uc.reg_read(UC_ARM_REG_R0)
            channel = uc.reg_read(UC_ARM_REG_R1)
            sl_stop_calls.append((this_sl, channel))
            uc.reg_write(UC_ARM_REG_R0, sl_stop_return)
        elif addr == MEMSET_ADDR:
            dest, val, size = (uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
            uc.mem_write(dest, bytes([val & 0xFF]) * size)
            uc.reg_write(UC_ARM_REG_R0, dest)
        else:
            return False
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
        return True

    uc.reg_write(UC_ARM_REG_R0, THIS_ADDR)
    uc.reg_write(UC_ARM_REG_R1, CHANNEL)
    uc.reg_write(UC_ARM_REG_SP, STACK + 0x2000)
    uc.reg_write(UC_ARM_REG_LR, RETURN_SENTINEL)

    pc = CALL_SITE_ADDR
    uc.emu_start(pc, pc + 4, count=1)
    if error["msg"]:
        raise RuntimeError(error["msg"])
    uc.reg_write(UC_ARM_REG_LR, RETURN_SENTINEL)
    pc = uc.reg_read(UC_ARM_REG_PC) & ~1

    count = 1
    while pc != RETURN_SENTINEL:
        count += 1
        if count > max_instructions:
            raise RuntimeError(f"step limit ({max_instructions}) exceeded -- FAIL")
        if intercept(pc):
            pc = uc.reg_read(UC_ARM_REG_PC) & ~1
            continue
        uc.emu_start(pc, pc + 4, count=1)
        if error["msg"]:
            raise RuntimeError(error["msg"])
        pc = uc.reg_read(UC_ARM_REG_PC) & ~1

    final_entry = bytes(uc.mem_read(ENTRY_ADDR, 0x90)) if has_entry else None
    return uc.reg_read(UC_ARM_REG_R0), sl_stop_calls, final_entry


def _splice_scratch_bytes(source_path: Path) -> bytes:
    return compile_arm_function(source_path)


CALL_SITE_PATCH = {CALL_SITE_ADDR: patch_bl(CALL_SITE_ADDR, SCRATCH_ADDR)}

# (mode, has_entry, field_0x49, field_0x4a, enabled) -> expected
# sl_stop_call_count, taken straight from the disassembly in
# T33_STOP_SPLICE_POC_PRD.md section 2.
CASES = [
    # name,          mode, has_entry, f49,  f4a, enabled, expect_sl_stop_calls, reaches_tail
    ("disabled",       0,  True,      0x03, 2,   0,       0,                   False),
    ("no_entry",       0,  False,     0,    0,   1,       0,                   False),
    ("already_stopped", 0, True,      0x03, 1,   1,       0,                   False),
    ("mode_not_4",     0,  True,      0x03, 2,   1,       0,                   True),
    ("mode_is_4",      4,  True,      0x03, 2,   1,       1,                   True),
]


class T33StopSpliceProofOfConceptTests(unittest.TestCase):
    def test_baseline_matches_known_semantics(self):
        for name, mode, has_entry, f49, f4a, enabled, want_calls, reaches_tail in CASES:
            with self.subTest(case=name):
                r0, sl_calls, final_entry = run_call_site(mode, has_entry, f49, f4a, enabled)
                self.assertEqual(len(sl_calls), want_calls)
                if not reaches_tail:
                    # Early-exit paths return GetEnable's own value untouched.
                    self.assertEqual(r0, enabled)
                else:
                    # Tail path: entry marked stopped, memset'd region zeroed,
                    # r0 == memset's own return (entry+0x54), per real tail call.
                    self.assertEqual(final_entry[0x4a], 1)
                    self.assertEqual(final_entry[0x49], f49 & ~1)
                    self.assertEqual(final_entry[0x54:0x70], b"\x00" * 0x1C)
                    self.assertEqual(r0, ENTRY_ADDR + 0x54)
                if want_calls == 1:
                    this_sl, channel = sl_calls[0]
                    self.assertEqual(this_sl, 0xAABBCCDD)
                    self.assertEqual(channel, CHANNEL)

    @unittest.skipUnless(
        NDK_CLANG.exists(),
        f"NDK clang não encontrado em {NDK_CLANG} neste ambiente",
    )
    def test_spliced_call_site_matches_baseline_for_every_case(self):
        scratch = _splice_scratch_bytes(SPLICE_DIR / "t33_stop_replacement.c")
        for name, mode, has_entry, f49, f4a, enabled, want_calls, _reaches_tail in CASES:
            with self.subTest(case=name):
                baseline_r0, baseline_calls, baseline_entry = run_call_site(
                    mode, has_entry, f49, f4a, enabled)
                spliced_r0, spliced_calls, spliced_entry = run_call_site(
                    mode, has_entry, f49, f4a, enabled,
                    byte_override=CALL_SITE_PATCH, scratch=scratch)
                self.assertEqual(spliced_r0, baseline_r0)
                self.assertEqual(len(spliced_calls), len(baseline_calls))
                self.assertEqual(len(spliced_calls), want_calls)
                self.assertEqual(spliced_entry, baseline_entry)

    @unittest.skipUnless(
        NDK_CLANG.exists(),
        f"NDK clang não encontrado em {NDK_CLANG} neste ambiente",
    )
    def test_faulty_replacement_always_calls_sl_stop_is_detected(self):
        # mode_not_4: real Stop (and the correct replacement) must NOT
        # call SL_STOP. The faulty replacement ignores that guard.
        scratch = _splice_scratch_bytes(SPLICE_DIR / "t33_stop_replacement_faulty.c")
        mode, has_entry, f49, f4a, enabled = 0, True, 0x03, 2, 1

        baseline_r0, baseline_calls, _ = run_call_site(mode, has_entry, f49, f4a, enabled)
        self.assertEqual(len(baseline_calls), 0)

        faulty_r0, faulty_calls, _ = run_call_site(
            mode, has_entry, f49, f4a, enabled,
            byte_override=CALL_SITE_PATCH, scratch=scratch)
        self.assertEqual(len(faulty_calls), 1)
        # The divergence is in the call count, not necessarily r0 (both
        # paths converge on the same tail and can return the same value):
        self.assertNotEqual(len(faulty_calls), len(baseline_calls))

    def test_memset_tail_runs_for_every_terminal_case(self):
        for name, mode, has_entry, f49, f4a, enabled, _want_calls, reaches_tail in CASES:
            if not reaches_tail:
                continue
            with self.subTest(case=name):
                r0, _calls, final_entry = run_call_site(mode, has_entry, f49, f4a, enabled)
                self.assertEqual(final_entry[0x54:0x70], b"\x00" * 0x1C)
                self.assertEqual(r0, ENTRY_ADDR + 0x54)

    def test_patch_bl_rejects_out_of_range_target(self):
        with self.assertRaises(ValueError):
            patch_bl(CALL_SITE_ADDR, CALL_SITE_ADDR + 0x8000000)


if __name__ == "__main__":
    unittest.main()
