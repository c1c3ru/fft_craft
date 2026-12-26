"""#827 (M1 - dificuldade da IA, "teste local" permitido pelo criterio de
aceite sem depender de dispositivo/estabilidade de #725): teste
diferencial do laco de 7 elementos dentro de EvaluationFunction()
(0x277720, ja `read_full`, NOTES AI SS6.4) que soma o bonus de fraqueza
elemental, contra o modelo C independente
(c-models/m1_elemental_bonus_loop.c).

Intervalo real confirmado por disassembly direto do .so pinado
(armeabi), nao inferido:

    277c74: ldrh ip, [r1, #0x1a]
    277c78: ldrh r0, [r2, #0x36]
    277c7c: add  r1, r1, #2
    277c80: add  r2, r2, #2
    277c84: cmp  ip, r0
    277c88: addeq r6, r6, #0x33        <- imm real = 0x33 (51)
    277c8c: subs r3, r3, #1
    277c90: bne  277c74

r3 entra com 7 (mov r3,#7 em 0x277c70, imediatamente antes do intervalo
testado) -- confirmado lendo o word em 0x277c88 diretamente do arquivo:
bytes LE "33 60 86 02" = 0x02866033, rotate=0/imm8=0x33 no encoding ARM
ADD-imediato, i.e. o byte baixo do word E o imediato (sem rotacao) --
por isso o "patch hipotetico" 51->102 citado em
docs/AI_DIFFICULTY_RESEARCH.md SS6 e aplicado aqui trocando SOMENTE esse
byte (0x33 -> 0x66) em uma COPIA temporaria do .so (nunca no arquivo do
repositorio), para produzir a comparacao repetivel 51x102 que o criterio
de aceite de M1 pede.

Verificacao direta desta sessao: os dois `.so` do repositorio (armeabi e
x86) ainda tem o byte 0x33 nos offsets citados pela doc -- o "patch
aplicado" descrito em uma subsecao da SS6 do AI_DIFFICULTY_RESEARCH.md
NUNCA foi commitado; a SS8 da propria doc ja dizia isso
("Nenhum arquivo .so foi modificado"). Nenhum teste aqui altera o .so do
repositorio.
"""
import ctypes
import subprocess
import tempfile
import unittest
from pathlib import Path

import differential_harness as dh

DIR = Path(__file__).resolve().parent
SO = DIR.parents[1] / "src/lib/armeabi/libgl2jni.so"

LOOP_START, LOOP_END = 0x277c74, 0x277c94
PATCH_VA = 0x277c88  # addeq r6, r6, #imm -- low byte is the bare imm8 (rotate=0)
ORIGINAL_IMM_BYTE = 0x33  # 51
DOUBLED_IMM_BYTE = 0x66   # 102

ABILITY_BASE = 0x800000  # synthetic "ability" struct; loop reads [r1+0x1a..+0x26]
TARGET_BASE = 0x810000   # synthetic "target unit" struct; loop reads [r2+0x36..+0x42]
ABILITY_FIELD_OFF = 0x1a
TARGET_FIELD_OFF = 0x36
INITIAL_BONUS = 1000


def _va_to_file_offset(so_path: Path, va: int) -> int:
    from elftools.elf.elffile import ELFFile
    with open(so_path, "rb") as f:
        elf = ELFFile(f)
        for s in elf.iter_sections():
            addr, size, off = s["sh_addr"], s["sh_size"], s["sh_offset"]
            if addr and addr <= va < addr + size:
                return off + (va - addr)
    raise ValueError(f"VA {hex(va)} not found in any section of {so_path}")


def build_model(output: Path):
    subprocess.run(
        ["cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
         "-shared", "-fPIC", str(DIR / "c-models/m1_elemental_bonus_loop.c"),
         "-o", str(output)],
        check=True, capture_output=True,
    )
    lib = ctypes.CDLL(str(output))
    fn = lib.elemental_bonus_loop_model
    fn.argtypes = [ctypes.POINTER(ctypes.c_uint16), ctypes.POINTER(ctypes.c_uint16),
                   ctypes.c_uint32, ctypes.c_uint32]
    fn.restype = ctypes.c_uint32
    return lib, fn


def build_patched_so(tmp_dir: Path) -> Path:
    """Copy of the real .so with ONLY the one addeq immediate byte changed
    (0x33 -> 0x66). Verifies the current byte before writing, so this
    fails loudly instead of silently patching the wrong location if the
    pinned ELF ever changes."""
    off = _va_to_file_offset(SO, PATCH_VA)
    data = bytearray(SO.read_bytes())
    if data[off] != ORIGINAL_IMM_BYTE:
        raise AssertionError(
            f"expected byte {hex(ORIGINAL_IMM_BYTE)} at file offset {hex(off)} "
            f"(VA {hex(PATCH_VA)}), found {hex(data[off])} -- immediate "
            "location may have shifted, refusing to patch blindly")
    data[off] = DOUBLED_IMM_BYTE
    patched = tmp_dir / "libgl2jni_elemental_bonus_doubled.so"
    patched.write_bytes(bytes(data))
    return patched


def _affinity_buffers(ability_values, target_values):
    assert len(ability_values) == 7 and len(target_values) == 7
    ability_bytes = b"\x00" * ABILITY_FIELD_OFF + b"".join(
        v.to_bytes(2, "little") for v in ability_values)
    target_bytes = b"\x00" * TARGET_FIELD_OFF + b"".join(
        v.to_bytes(2, "little") for v in target_values)
    return [
        dh.MemoryBuffer("ability", ABILITY_BASE, ability_bytes),
        dh.MemoryBuffer("target", TARGET_BASE, target_bytes),
    ]


def run_loop(so_path: Path, ability_values, target_values):
    # LOOP_END is not a real return site (it is just the first real
    # instruction after the loop, still inside EvaluationFunction); the
    # harness only recognizes a normal stop via the LR sentinel, so the
    # loop's own exit point is registered as a stub that immediately
    # "returns" instead of letting control fall into the rest of the
    # (much larger, unrelated) enclosing function.
    return dh.run_original(
        so_path, LOOP_START, LOOP_END,
        {"r1": ABILITY_BASE, "r2": TARGET_BASE, "r3": 7, "r6": INITIAL_BONUS},
        buffers=_affinity_buffers(ability_values, target_values),
        stub_calls={LOOP_END: 0},
    )


def run_model(fn, ability_values, target_values, per_match_bonus):
    AbilityArr = ctypes.c_uint16 * 7
    TargetArr = ctypes.c_uint16 * 7
    return fn(AbilityArr(*ability_values), TargetArr(*target_values),
              INITIAL_BONUS, per_match_bonus)


# (ability, target, expected_match_count)
SCENARIOS = [
    ("no_matches", [1, 2, 3, 4, 5, 6, 7], [10, 20, 30, 40, 50, 60, 70], 0),
    ("one_match", [1, 2, 3, 4, 5, 6, 7], [1, 20, 30, 40, 50, 60, 70], 1),
    ("three_matches", [1, 2, 3, 4, 5, 6, 7], [1, 2, 3, 40, 50, 60, 70], 3),
    ("all_seven_match", [1, 2, 3, 4, 5, 6, 7], [1, 2, 3, 4, 5, 6, 7], 7),
    ("zero_value_match", [0, 2, 3, 4, 5, 6, 7], [0, 20, 30, 40, 50, 60, 70], 1),
]


class ElementalBonusLoopDifferentialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.lib, cls.model_fn = build_model(Path(cls.temp.name) / "model.so")
        cls.patched_so = build_patched_so(Path(cls.temp.name))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_real_so_adds_51_per_match(self):
        for name, ability, target, matches in SCENARIOS:
            with self.subTest(scenario=name):
                res = run_loop(SO, ability, target)
                self.assertTrue(res.ok, res.error)
                self.assertEqual(res.registers["r6"], INITIAL_BONUS + matches * 51)
                self.assertEqual(res.registers["r3"], 0)
                self.assertEqual(res.registers["r1"], ABILITY_BASE + 14)
                self.assertEqual(res.registers["r2"], TARGET_BASE + 14)
                # read-only: the synthetic buffers must come back unchanged
                self.assertEqual(res.final_buffers["ability"],
                                  _affinity_buffers(ability, target)[0].data)
                self.assertEqual(res.final_buffers["target"],
                                  _affinity_buffers(ability, target)[1].data)

    def test_patched_so_adds_102_per_match(self):
        for name, ability, target, matches in SCENARIOS:
            with self.subTest(scenario=name):
                res = run_loop(self.patched_so, ability, target)
                self.assertTrue(res.ok, res.error)
                self.assertEqual(res.registers["r6"], INITIAL_BONUS + matches * 102)

    def test_c_model_matches_real_so_at_51(self):
        for name, ability, target, matches in SCENARIOS:
            with self.subTest(scenario=name):
                res = run_loop(SO, ability, target)
                model_result = run_model(self.model_fn, ability, target, 51)
                self.assertEqual(res.registers["r6"], model_result)

    def test_c_model_matches_patched_so_at_102(self):
        for name, ability, target, matches in SCENARIOS:
            with self.subTest(scenario=name):
                res = run_loop(self.patched_so, ability, target)
                model_result = run_model(self.model_fn, ability, target, 102)
                self.assertEqual(res.registers["r6"], model_result)

    def test_repo_so_files_are_unpatched(self):
        """Guards against the exact stale-doc mismatch found this session:
        AI_DIFFICULTY_RESEARCH.md SS6 claims a committed 51->102 patch that
        the live bytes do not show. This fails loudly if that ever
        changes without the doc/tracker being updated to match."""
        off_arm = _va_to_file_offset(SO, PATCH_VA)
        self.assertEqual(SO.read_bytes()[off_arm], ORIGINAL_IMM_BYTE)
        so_x86 = DIR.parents[1] / "src/lib/x86/libgl2jni.so"
        off_x86 = _va_to_file_offset(so_x86, 0x283582)
        self.assertEqual(so_x86.read_bytes()[off_x86], ORIGINAL_IMM_BYTE)


if __name__ == "__main__":
    unittest.main()
