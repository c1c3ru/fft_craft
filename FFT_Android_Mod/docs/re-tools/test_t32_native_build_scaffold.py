"""T32 (RE_COMPLETUDE_TASKS.md) vertical slice: "fronteira zero" do
esqueleto de build nativo em native/. Não reconstrói nenhuma lógica
do jogo; prova só duas coisas mais estreitas:

1. No host (sem toolchain Android), o projeto CMake em native/
   compila gl2jni_shim.c e encaminha cada um dos 12 exports JNI reais
   que ele declara para uma biblioteca independente com os mesmos 12
   símbolos (fake_original.c), passando argumentos e valores de
   retorno corretamente em todos os casos, incluindo os dois com
   retorno; e que uma falha de resolução de símbolo é explícita
   (abort), não silenciosa.
2. Cross-compilada para uma ABI Android real via o NDK já instalado
   neste ambiente (native/build_ndk.sh), a .so resultante exporta
   exatamente os mesmos 12 símbolos JNI que o smali de
   src/smali/.../GL2JNILib.smali declara -- reverificado aqui de
   forma independente com pyelftools, não confiando só na checagem
   via readelf do próprio script de build.

Nenhum dos dois roda o shim dentro do APK/JVM real, nem troca um
único byte de libgl2jni.so; ver
docs/re-baseline/T32_NATIVE_BUILD_SCAFFOLD.md pro que segue aberto.
"""
import ctypes
import os
import subprocess
import unittest
from pathlib import Path

from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[2]  # FFT_Android_Mod
NATIVE_DIR = ROOT / "native"
SMALI_PATH = ROOT / "src/smali/com/square_enix/FFT_Android/GL2JNILib.smali"
NDK_TOOLCHAIN = Path(
    "/home/c1c3ru/Android/Sdk/ndk/26.1.10909125/build/cmake/android.toolchain.cmake"
)

EXPECTED_SYMBOLS = {
    "Java_com_square_1enix_FFT_1Android_GL2JNILib_" + name
    for name in (
        "dialogOnClose", "getCommand", "init", "isExit", "onDestroy",
        "onKeyEvent", "onPause", "onResume", "onTouchEvent",
        "setAccelerometerValue", "setBatteryLevel", "step",
    )
}

FAKE_GET_COMMAND_SENTINEL = 777
FAKE_IS_EXIT_SENTINEL = 555


class FftFakeSnapshot(ctypes.Structure):
    _fields_ = [
        ("call_count_dialogOnClose", ctypes.c_int),
        ("last_dialogOnClose_which", ctypes.c_int),
        ("call_count_getCommand", ctypes.c_int),
        ("call_count_init", ctypes.c_int),
        ("last_init_width", ctypes.c_int),
        ("last_init_height", ctypes.c_int),
        ("call_count_isExit", ctypes.c_int),
        ("call_count_onDestroy", ctypes.c_int),
        ("call_count_onKeyEvent", ctypes.c_int),
        ("last_onKeyEvent_key", ctypes.c_int),
        ("call_count_onPause", ctypes.c_int),
        ("call_count_onResume", ctypes.c_int),
        ("call_count_onTouchEvent", ctypes.c_int),
        ("last_onTouchEvent_action", ctypes.c_int),
        ("last_onTouchEvent_id", ctypes.c_int),
        ("last_onTouchEvent_x", ctypes.c_float),
        ("last_onTouchEvent_y", ctypes.c_float),
        ("last_onTouchEvent_pointerCount", ctypes.c_int),
        ("call_count_setAccelerometerValue", ctypes.c_int),
        ("last_accel_x", ctypes.c_float),
        ("last_accel_y", ctypes.c_float),
        ("last_accel_z", ctypes.c_float),
        ("call_count_setBatteryLevel", ctypes.c_int),
        ("last_battery_level", ctypes.c_int),
        ("call_count_step", ctypes.c_int),
    ]


def _parse_native_methods_from_smali(path):
    names = set()
    for line in path.read_text().splitlines():
        line = line.strip()
        if line.startswith(".method") and " native " in line:
            # ".method public static native dialogOnClose(I)V"
            after = line.split(" native ", 1)[1]
            names.add(after.split("(", 1)[0])
    return names


def build_host_variant(build_dir):
    subprocess.run(
        ["cmake", "-S", str(NATIVE_DIR), "-B", str(build_dir)],
        check=True, capture_output=True,
    )
    subprocess.run(
        ["cmake", "--build", str(build_dir)],
        check=True, capture_output=True,
    )
    return build_dir / "libgl2jni_shim.so", build_dir / "libfake_original.so"


def dynsym_exports(so_path):
    with so_path.open("rb") as f:
        elf = ELFFile(f)
        table = elf.get_section_by_name(".dynsym")
        if table is None:
            raise ValueError(f"{so_path} has no .dynsym section")
        return {
            sym.name
            for sym in table.iter_symbols()
            if sym.name and sym["st_shndx"] != "SHN_UNDEF"
        }


class NativeBuildScaffoldHostTests(unittest.TestCase):
    """Compila o esqueleto de build de native/ no host e confirma o
    encaminhamento real do shim contra a biblioteca falsa."""

    @classmethod
    def setUpClass(cls):
        cls.build_dir = NATIVE_DIR.parent / "build" / "native-host-test"
        cls.shim_so, cls.fake_so = build_host_variant(cls.build_dir)
        os.environ["FFT_GL2JNI_ORIGINAL_LIB"] = str(cls.fake_so)
        cls.shim = ctypes.CDLL(str(cls.shim_so))
        cls.fake = ctypes.CDLL(str(cls.fake_so))
        cls.fake.fft_fake_snapshot.argtypes = [ctypes.POINTER(FftFakeSnapshot)]
        cls.fake.fft_fake_reset.argtypes = []

    def setUp(self):
        self.fake.fft_fake_reset()

    def _snapshot(self):
        snap = FftFakeSnapshot()
        self.fake.fft_fake_snapshot(ctypes.byref(snap))
        return snap

    def _shim_fn(self, name, *extra_argtypes, restype=None):
        fn = getattr(self.shim, "Java_com_square_1enix_FFT_1Android_GL2JNILib_" + name)
        fn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, *extra_argtypes]
        if restype is not None:
            fn.restype = restype
        return fn

    def test_smali_declares_exactly_the_12_methods_this_shim_covers(self):
        declared = _parse_native_methods_from_smali(SMALI_PATH)
        shim_methods = {
            name.split("_")[-1]
            for name in EXPECTED_SYMBOLS
        }
        self.assertEqual(declared, shim_methods)

    def test_host_shim_exports_exactly_the_expected_symbol_set(self):
        self.assertEqual(dynsym_exports(self.shim_so) & EXPECTED_SYMBOLS, EXPECTED_SYMBOLS)

    def test_dialogOnClose_forwards_argument(self):
        fn = self._shim_fn("dialogOnClose", ctypes.c_int32)
        fn(None, None, 42)
        snap = self._snapshot()
        self.assertEqual(snap.call_count_dialogOnClose, 1)
        self.assertEqual(snap.last_dialogOnClose_which, 42)

    def test_getCommand_forwards_return_value(self):
        fn = self._shim_fn("getCommand", restype=ctypes.c_int32)
        self.assertEqual(fn(None, None), FAKE_GET_COMMAND_SENTINEL)
        self.assertEqual(self._snapshot().call_count_getCommand, 1)

    def test_init_forwards_both_arguments(self):
        fn = self._shim_fn("init", ctypes.c_int32, ctypes.c_int32)
        fn(None, None, 800, 480)
        snap = self._snapshot()
        self.assertEqual((snap.last_init_width, snap.last_init_height), (800, 480))

    def test_isExit_forwards_return_value(self):
        fn = self._shim_fn("isExit", restype=ctypes.c_int32)
        self.assertEqual(fn(None, None), FAKE_IS_EXIT_SENTINEL)

    def test_onDestroy_forwards_with_no_arguments(self):
        fn = self._shim_fn("onDestroy")
        fn(None, None)
        self.assertEqual(self._snapshot().call_count_onDestroy, 1)

    def test_onKeyEvent_forwards_argument(self):
        fn = self._shim_fn("onKeyEvent", ctypes.c_int32)
        fn(None, None, 7)
        self.assertEqual(self._snapshot().last_onKeyEvent_key, 7)

    def test_onPause_and_onResume_forward_with_no_arguments(self):
        self._shim_fn("onPause")(None, None)
        self._shim_fn("onResume")(None, None)
        snap = self._snapshot()
        self.assertEqual(snap.call_count_onPause, 1)
        self.assertEqual(snap.call_count_onResume, 1)

    def test_onTouchEvent_forwards_all_five_arguments(self):
        fn = self._shim_fn(
            "onTouchEvent", ctypes.c_int32, ctypes.c_int32, ctypes.c_float,
            ctypes.c_float, ctypes.c_int32,
        )
        fn(None, None, 1, 2, 3.5, 4.5, 2)
        snap = self._snapshot()
        self.assertEqual(snap.last_onTouchEvent_action, 1)
        self.assertEqual(snap.last_onTouchEvent_id, 2)
        self.assertAlmostEqual(snap.last_onTouchEvent_x, 3.5, places=5)
        self.assertAlmostEqual(snap.last_onTouchEvent_y, 4.5, places=5)
        self.assertEqual(snap.last_onTouchEvent_pointerCount, 2)

    def test_setAccelerometerValue_forwards_three_floats(self):
        fn = self._shim_fn(
            "setAccelerometerValue", ctypes.c_float, ctypes.c_float, ctypes.c_float
        )
        fn(None, None, 0.1, 0.2, 0.3)
        snap = self._snapshot()
        self.assertAlmostEqual(snap.last_accel_x, 0.1, places=5)
        self.assertAlmostEqual(snap.last_accel_y, 0.2, places=5)
        self.assertAlmostEqual(snap.last_accel_z, 0.3, places=5)

    def test_setBatteryLevel_forwards_argument(self):
        fn = self._shim_fn("setBatteryLevel", ctypes.c_int32)
        fn(None, None, 55)
        self.assertEqual(self._snapshot().last_battery_level, 55)

    def test_step_forwards_with_no_arguments(self):
        fn = self._shim_fn("step")
        fn(None, None)
        self.assertEqual(self._snapshot().call_count_step, 1)

    def test_missing_symbol_in_original_aborts_instead_of_silently_passing(self):
        # Processo novo: a resolução do shim é feita uma vez e fica
        # em cache no processo, então isto não pode rodar no mesmo
        # processo das outras checagens (já resolvidas contra o fake).
        env = dict(os.environ)
        env["FFT_GL2JNI_ORIGINAL_LIB"] = "libc.so.6"
        script = (
            "import ctypes; "
            f"lib = ctypes.CDLL({str(self.shim_so)!r}); "
            "lib.Java_com_square_1enix_FFT_1Android_GL2JNILib_step(None, None)"
        )
        result = subprocess.run(
            ["python3", "-c", script], env=env, capture_output=True
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"missing symbol", result.stderr)


@unittest.skipUnless(
    NDK_TOOLCHAIN.exists(),
    f"NDK toolchain não encontrado em {NDK_TOOLCHAIN} neste ambiente",
)
class NativeBuildScaffoldAndroidCrossCompileTests(unittest.TestCase):
    """Cross-compila de verdade para uma ABI Android real via o NDK
    já instalado e confere a superfície JNI exportada."""

    def test_build_ndk_produces_so_with_expected_jni_symbols_for_armeabi_v7a(self):
        result = subprocess.run(
            [str(NATIVE_DIR / "build_ndk.sh"), "armeabi-v7a"],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        so_path = Path(result.stdout.strip().splitlines()[-1])
        self.assertTrue(so_path.is_file())
        self.assertEqual(dynsym_exports(so_path) & EXPECTED_SYMBOLS, EXPECTED_SYMBOLS)

    def test_build_ndk_produces_so_with_expected_jni_symbols_for_x86(self):
        result = subprocess.run(
            [str(NATIVE_DIR / "build_ndk.sh"), "x86"],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        so_path = Path(result.stdout.strip().splitlines()[-1])
        self.assertTrue(so_path.is_file())
        self.assertEqual(dynsym_exports(so_path) & EXPECTED_SYMBOLS, EXPECTED_SYMBOLS)


if __name__ == "__main__":
    unittest.main()
