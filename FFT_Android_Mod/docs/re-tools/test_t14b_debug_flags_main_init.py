"""T14 (boot slice, continuação de #704/R03): teste diferencial de dois
setters de flag de debug chamados por Main_Init() (NOTES sec. 64):
Debug_SetDebugDirectBtn(int) (0x2bf32c, 56 B) e Debug_SetMapPolyCheck(int)
(0x2bf364, 132 B) contra o modelo C independente
(c-models/t14b_debug_flags_main_init.c).

0xb546c (setter indexado real: `*((base*)[0] + idx*0x84 + 0x10) = value`,
confirmado lendo os próprios bytes) e 0x2b9cac (setter de array plano por
id fixo) são tratados como caixa-preta nos dois lados, via callables que
registram os argumentos exatos -- mesmo padrão de
test_t14_boot_framemove.py para CTHREAD::Sync/ClearBackdrop/onGotoNextMode.

O ponteiro-base é lido do MESMO slot GOT (0x346738) pelas duas funções
(resolvido por cálculo byte a byte da cadeia pc-relative + offset, não
inferido) -- confirmando que os dois setters operam sobre a mesma tabela.
"""
import ctypes
import subprocess
import tempfile
import unittest
from pathlib import Path

import differential_harness as dh

DIR = Path(__file__).resolve().parent
SO = DIR.parents[1] / "src/lib/armeabi/libgl2jni.so"

DIRECT_BTN_START, DIRECT_BTN_END = 0x2bf32c, 0x2bf32c + 56
MAP_POLY_START, MAP_POLY_END = 0x2bf364, 0x2bf364 + 132

# Slot comum às duas funções, resolvido byte a byte pela cadeia
# ldr r,[pc,#imm] -> offset; ldr r,[pc,r] -> ponteiro real (ver docstring).
GOT_PAGE = 0x346000
TABLE_SLOT = 0x346738
TABLE_BASE = 0x660000  # sentinela: nunca desreferenciado pelos stubs

SET_FIELD_ADDR = 0xb546c
SET_DEBUG_ADDR = 0x2b9cac


def _pack32(value: int) -> bytes:
    return (value & 0xffffffff).to_bytes(4, "little")


def build_model(output: Path):
    subprocess.run(
        ["cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic",
         "-shared", "-fPIC", str(DIR / "c-models/t14b_debug_flags_main_init.c"),
         "-o", str(output)],
        check=True, capture_output=True,
    )
    lib = ctypes.CDLL(str(output))
    direct_btn = lib.Debug_SetDebugDirectBtn_model
    direct_btn.argtypes = [ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p]
    direct_btn.restype = None
    map_poly = lib.Debug_SetMapPolyCheck_model
    map_poly.argtypes = [ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    map_poly.restype = None
    return lib, direct_btn, map_poly


def _got_buffer():
    page = bytearray(0x1000)
    page[TABLE_SLOT - GOT_PAGE:TABLE_SLOT - GOT_PAGE + 4] = _pack32(TABLE_BASE)
    return dh.MemoryBuffer("got_page", GOT_PAGE, bytes(page))


def run_original_direct_btn(val):
    calls = []

    def set_field_stub(uc):
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
        calls.append(tuple(uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2)))
        return 0

    res = dh.run_original(
        SO, DIRECT_BTN_START, DIRECT_BTN_END, {"r0": val & 0xffffffff},
        buffers=[_got_buffer()],
        stub_calls={SET_FIELD_ADDR: set_field_stub},
    )
    return res, calls


def run_original_map_poly(val):
    calls, debug_calls = [], []

    def set_field_stub(uc):
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
        calls.append(tuple(uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2)))
        return 0

    def set_debug_stub(uc):
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1
        debug_calls.append(tuple(uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1)))
        return 0

    res = dh.run_original(
        SO, MAP_POLY_START, MAP_POLY_END, {"r0": val & 0xffffffff},
        buffers=[_got_buffer()],
        stub_calls={SET_FIELD_ADDR: set_field_stub, SET_DEBUG_ADDR: set_debug_stub},
    )
    return res, calls, debug_calls


def run_model_direct_btn(fn, val):
    calls = []
    cb = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_int32, ctypes.c_int32)(
        lambda base, idx, value: calls.append((base, idx, value)))
    fn(val, ctypes.c_void_p(TABLE_BASE), cb)
    return calls


def run_model_map_poly(fn, val):
    calls, debug_calls = [], []
    field_cb = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_int32, ctypes.c_int32)(
        lambda base, idx, value: calls.append((base, idx, value)))
    debug_cb = ctypes.CFUNCTYPE(None, ctypes.c_int32, ctypes.c_int32)(
        lambda id_, value: debug_calls.append((id_, value)))
    fn(val, ctypes.c_void_p(TABLE_BASE), field_cb, debug_cb)
    return calls, debug_calls


class DebugFlagsMainInitDifferentialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.lib, cls.direct_btn, cls.map_poly = build_model(Path(cls.temp.name) / "model.so")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_debug_set_debug_direct_btn_indices_15_to_18(self):
        for val in (0, 1, 0x7fffffff, -1):
            with self.subTest(val=val):
                res, orig_calls = run_original_direct_btn(val)
                self.assertTrue(res.ok, res.error)
                model_calls = run_model_direct_btn(self.direct_btn, val)
                expected = [(TABLE_BASE, idx, val & 0xffffffff) for idx in range(0xf, 0x13)]
                self.assertEqual(orig_calls, expected)
                self.assertEqual(
                    [(b, i, v & 0xffffffff) for b, i, v in model_calls], expected)

    def test_debug_set_map_poly_check_indices_19_to_24_plus_fixed_id(self):
        for val in (0, 1, 0x7fffffff, -1):
            with self.subTest(val=val):
                res, orig_calls, orig_debug = run_original_map_poly(val)
                self.assertTrue(res.ok, res.error)
                model_calls, model_debug = run_model_map_poly(self.map_poly, val)

                expected_field = [(TABLE_BASE, idx, val & 0xffffffff) for idx in range(0x13, 0x19)]
                expected_debug = [(0xa4, val & 0xffffffff)]

                self.assertEqual(orig_debug, expected_debug)
                self.assertEqual([(i, v & 0xffffffff) for i, v in model_debug], expected_debug)
                self.assertEqual(orig_calls, expected_field)
                self.assertEqual(
                    [(b, i, v & 0xffffffff) for b, i, v in model_calls], expected_field)

    def test_both_functions_share_the_same_table_pointer(self):
        """Confirma, por execução real, que as duas funções resolvem o
        mesmo slot GOT para o mesmo ponteiro-base -- não inferido do nome."""
        res_a, calls_a = run_original_direct_btn(1)
        res_b, calls_b, _ = run_original_map_poly(1)
        self.assertTrue(res_a.ok and res_b.ok)
        self.assertEqual(calls_a[0][0], TABLE_BASE)
        self.assertEqual(calls_b[0][0], TABLE_BASE)

    def test_fault_injection_wrong_index_range_would_diverge(self):
        """Um modelo que usasse os índices errados (p.ex. 0-3 em vez de
        15-18) divergiria do ELF real -- confirma que os índices lidos
        dos bytes reais (15-18 / 19-24) não são intercambiáveis."""
        res, orig_calls = run_original_direct_btn(1)
        self.assertTrue(res.ok, res.error)
        wrong_indices = [(TABLE_BASE, idx, 1) for idx in range(0, 4)]
        self.assertNotEqual(orig_calls, wrong_indices)


if __name__ == "__main__":
    unittest.main()
