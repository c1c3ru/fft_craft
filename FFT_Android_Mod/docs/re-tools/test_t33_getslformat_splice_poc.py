"""T33 (RE_COMPLETUDE_TASKS.md) primeiro passo: prova de splicing
binário de UM call site real dentro do próprio libgl2jni.so.

Ver docs/re-baseline/T33_SPLICE_POC_PRD.md e
docs/re-baseline/T33_SPLICE_POC_SPEC.md pro raciocínio completo. Em
resumo: CSOUND_IF_SL::GetSLFormat(int) (0xbbc18, 20 B) é pura
(0 chamadas, 0 branches) e tem 3 call sites reais confirmados por
varredura de bytes + desmontagem manual (não por uma ferramenta só --
o xref do Ghidra pra este endereço aponta um falso positivo
não relacionado, ver PRD). Este teste executa, via Unicorn, a
instrução `bl` REAL de um desses call sites (0xbbf04) -- primeiro sem
alteração (baseline), depois com os 4 bytes dessa instrução
sobrescritos pra apontar pra uma região de scratch contendo o corpo
de t33_getslformat_replacement.c cross-compilado de verdade pra ARM
(NDK, não host/ctypes) -- e confirma que o resultado é idêntico ao
original pros valores testados, e que uma versão deliberadamente
quebrada da substituição diverge exatamente no valor injetado.

Não reaproveita differential_harness.run_original: esse módulo não
expõe um gancho pra sobrescrever bytes antes de rodar, e estender a
API pública usada por ~30 testes existentes só pra este PoC isolado
não é a menor mudança testável (ver PRD, seção "Harness reutilizável
existente"). O harness aqui é deliberadamente próprio e pequeno.
"""
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_PROT_ALL, UC_HOOK_MEM_UNMAPPED
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1

ROOT = Path(__file__).resolve().parents[2]  # FFT_Android_Mod
SO = ROOT / "src/lib/armeabi/libgl2jni.so"
SPLICE_DIR = ROOT / "native/splice"
NDK_CLANG = Path(
    "/home/c1c3ru/Android/Sdk/ndk/26.1.10909125/toolchains/llvm/prebuilt/"
    "linux-x86_64/bin/armv7a-linux-androideabi21-clang"
)

GETSLFORMAT_ADDR = 0xBBC18
CALL_SITE_ADDR = 0xBBF04  # real "bl 0xbbc18" instruction, confirmed by byte scan
SCRATCH_ADDR = 0x650000
PAGE = 0x1000
STACK = 0x700000
RETURN_SENTINEL = 0x6FFFF0

MOV_R0_R1 = 0xE1A00001  # ARM "mov r0, r1" prologue glueing the call site's
                        # real r1 argument into the C replacement's r0


def compile_arm_function(source_path: Path) -> bytes:
    """Cross-compiles source_path for real ARM (NDK), returns the raw
    .text bytes of its single function, with sanity checks that this
    is genuinely relocation-free leaf machine code, not an assumption."""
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
                                  "not the leaf/relocation-free body this PoC assumes")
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
        base = text["sh_addr"]
        data = text.data()
    return base, data


# CALL_SITE_ADDR and GETSLFORMAT_ADDR both fall inside the same one
# .text page (0xbb000-0xbbfff) -- confirmed by the addresses
# themselves, not assumed. Mapping only this window (instead of every
# ALLOC section of the ~4.46 MB .so, as a first attempt did) avoids
# both the real cost of mapping thousands of pages per call AND a
# real UC_ERR_MAP collision that attempt hit: the .so's own sections
# already extend past the STACK/SCRATCH addresses chosen below, so
# mapping the whole image and then trying to also map those pages
# separately double-mapped them.
_WINDOW_LOW = min(CALL_SITE_ADDR, GETSLFORMAT_ADDR) & ~(PAGE - 1)
_WINDOW_HIGH = (max(CALL_SITE_ADDR + 4, GETSLFORMAT_ADDR + 20) + PAGE - 1) & ~(PAGE - 1)
assert _WINDOW_HIGH - _WINDOW_LOW == PAGE, "call site and GetSLFormat were expected to share one page"


def run_call_site(r1_value: int, r0_value: int = 0, byte_override: dict[int, bytes] | None = None,
                   scratch: bytes | None = None, max_instructions: int = 1000) -> int:
    """Runs the real `bl` instruction at CALL_SITE_ADDR (patched or
    not, per byte_override) plus whatever it calls, and returns the
    final r0. The callee's LR is forced to a sentinel right after the
    `bl` itself executes (which is the one instruction that legitimately
    sets LR to the real return address) so execution never continues
    into the rest of the real, unmapped-beyond-this-scope caller."""
    text_base, text_data = _load_text_section()
    byte_override = byte_override or {}

    uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    uc.mem_map(_WINDOW_LOW, _WINDOW_HIGH - _WINDOW_LOW, UC_PROT_ALL)
    window_off_in_text = _WINDOW_LOW - text_base
    assert window_off_in_text >= 0, "window is expected to fall inside .text"
    uc.mem_write(_WINDOW_LOW, text_data[window_off_in_text:window_off_in_text + PAGE])
    for addr, data in byte_override.items():
        uc.mem_write(addr, data)

    if scratch is not None:
        page = SCRATCH_ADDR & ~(PAGE - 1)
        uc.mem_map(page, PAGE, UC_PROT_ALL)
        uc.mem_write(SCRATCH_ADDR, scratch)

    uc.mem_map(STACK, 0x4000, UC_PROT_ALL)
    uc.mem_map(RETURN_SENTINEL & ~(PAGE - 1), PAGE, UC_PROT_ALL)

    error = {"msg": None}

    def on_unmapped(u, access, address, size, value, user):
        error["msg"] = f"unmapped memory access at {hex(address)} -- FAIL"
        return False

    uc.hook_add(UC_HOOK_MEM_UNMAPPED, on_unmapped)

    uc.reg_write(UC_ARM_REG_R0, r0_value)
    uc.reg_write(UC_ARM_REG_R1, r1_value)
    uc.reg_write(UC_ARM_REG_SP, STACK + 0x2000)
    uc.reg_write(UC_ARM_REG_LR, RETURN_SENTINEL)  # overwritten by the bl itself; restored below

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
        uc.emu_start(pc, pc + 4, count=1)
        if error["msg"]:
            raise RuntimeError(error["msg"])
        pc = uc.reg_read(UC_ARM_REG_PC) & ~1

    return uc.reg_read(UC_ARM_REG_R0)


def _splice_scratch_bytes(source_path: Path) -> bytes:
    body = compile_arm_function(source_path)
    return struct.pack("<I", MOV_R0_R1) + body


class T33SpliceProofOfConceptTests(unittest.TestCase):
    def test_getslformat_body_reads_r1_not_r0(self):
        same_r1_different_r0 = [
            run_call_site(r1_value=1, r0_value=0),
            run_call_site(r1_value=1, r0_value=0xDEAD),
        ]
        self.assertEqual(same_r1_different_r0[0], same_r1_different_r0[1])

    def test_baseline_matches_known_semantics(self):
        expected = {-1: -1 & 0xFFFFFFFF, 0: -1 & 0xFFFFFFFF, 1: 0, 2: 0, 3: -1 & 0xFFFFFFFF}
        for value, want in expected.items():
            with self.subTest(channelCount=value):
                self.assertEqual(run_call_site(r1_value=value), want)

    @unittest.skipUnless(
        NDK_CLANG.exists(),
        f"NDK clang não encontrado em {NDK_CLANG} neste ambiente",
    )
    def test_spliced_call_site_matches_baseline_for_every_tested_value(self):
        scratch = _splice_scratch_bytes(SPLICE_DIR / "t33_getslformat_replacement.c")
        override = {CALL_SITE_ADDR: patch_bl(CALL_SITE_ADDR, SCRATCH_ADDR)}
        for value in (-1, 0, 1, 2, 3):
            with self.subTest(channelCount=value):
                baseline = run_call_site(r1_value=value)
                spliced = run_call_site(r1_value=value, byte_override=override, scratch=scratch)
                self.assertEqual(spliced, baseline)

    @unittest.skipUnless(
        NDK_CLANG.exists(),
        f"NDK clang não encontrado em {NDK_CLANG} neste ambiente",
    )
    def test_faulty_replacement_diverges_at_the_injected_value(self):
        scratch = _splice_scratch_bytes(SPLICE_DIR / "t33_getslformat_replacement_faulty.c")
        override = {CALL_SITE_ADDR: patch_bl(CALL_SITE_ADDR, SCRATCH_ADDR)}
        # Still correct where the fault wasn't injected:
        for value in (-1, 0, 1, 2):
            with self.subTest(channelCount=value):
                baseline = run_call_site(r1_value=value)
                spliced = run_call_site(r1_value=value, byte_override=override, scratch=scratch)
                self.assertEqual(spliced, baseline)
        # Diverges exactly at the injected value -- proves the splice is live:
        baseline_3 = run_call_site(r1_value=3)
        spliced_3 = run_call_site(r1_value=3, byte_override=override, scratch=scratch)
        self.assertNotEqual(spliced_3, baseline_3)
        self.assertEqual(spliced_3, 0)
        self.assertEqual(baseline_3, -1 & 0xFFFFFFFF)

    def test_patch_bl_rejects_out_of_range_target(self):
        with self.assertRaises(ValueError):
            patch_bl(CALL_SITE_ADDR, CALL_SITE_ADDR + 0x8000000)


if __name__ == "__main__":
    unittest.main()
