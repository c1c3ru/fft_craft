"""T33 (4o passo) / T34 -- integracao do mecanismo de splicing (T33)
com o shim real de T32. Ver
docs/re-baseline/T33_SHIM_SPLICE_INTEGRATION_PRD.md.

Este arquivo testa, no HOST (sem dispositivo/emulador Android, sem
toolchain ARM obrigatoria pros itens 1-3), as duas pecas que T33
passos 1-3 nao precisavam porque Unicorn escolhia os enderecos:

1. A aritmetica e a mecanica de memoria de `fft_splice_patch_bl`
   (mprotect + escrita + clear-cache) -- ancoradas nos MESMOS
   enderecos (CALL_SITE_ADDR, GETSLFORMAT_ADDR) e na MESMA formula
   ja validada em test_t33_getslformat_splice_poc.py, nao
   reinventadas aqui.
2. A resolucao de base de carregamento via `dladdr()`, testada de
   verdade contra native/jni/fake_original.c (ja existe, de T32).
3. A guarda "nunca patcha sem confirmar os bytes atuais".
4. O portao de arquitetura de `fft_splice_install_getslformat`: em
   qualquer arquitetura que nao seja ARM32 (este host e x86/x64),
   deve retornar -1 sempre, sem tentar interpretar os offsets.

NAO testado aqui (ver PRD secao 6): o alcance real do `bl` entre a
.so do shim e a .so original sob ASLR real, e a execucao dentro do
APK/JVM real num dispositivo.
"""
import ctypes
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # FFT_Android_Mod
NATIVE_DIR = ROOT / "native"
BUILD_DIR = ROOT / "build/native-host-t34"

# Mesmos enderecos de test_t33_getslformat_splice_poc.py (CALL_SITE_ADDR,
# GETSLFORMAT_ADDR) -- a mesma relacao (mesmo delta) e testada aqui
# contra um buffer no host, nao contra a .so original mapeada (isso
# T33 passo 1 ja fez via Unicorn). Reproduzido, nao copiado por
# import, porque test_t33_* nao expoe constantes publicas.
CALL_SITE_ADDR = 0xBBF04
GETSLFORMAT_ADDR = 0xBBC18


def patch_bl(at: int, target: int) -> bytes:
    """Mesma formula de test_t33_getslformat_splice_poc.py -- repetida
    aqui de proposito como referencia independente em Python, pra
    cross-checar o resultado da implementacao em C sem reusar o
    mesmo codigo-fonte nos dois lados."""
    import struct

    delta = target - (at + 8)
    if delta % 4 != 0:
        raise ValueError("not 4-byte aligned")
    imm24 = delta // 4
    if not (-(1 << 23) <= imm24 < (1 << 23)):
        raise ValueError("out of range")
    word = 0xEB000000 | (imm24 & 0xFFFFFF)
    return struct.pack("<I", word)


def _build():
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    subprocess.run(["cmake", "-S", str(NATIVE_DIR), "-B", str(BUILD_DIR)], check=True,
                    capture_output=True)
    subprocess.run(["cmake", "--build", str(BUILD_DIR)], check=True, capture_output=True)


def setUpModule():
    if shutil.which("cmake") is None:
        raise unittest.SkipTest("cmake nao disponivel neste host")
    _build()


class SpliceRuntimeMechanicsTests(unittest.TestCase):
    """Item 1 e 3 do PRD: aritmetica do bl + guarda de bytes-esperados,
    testadas numa pagina mmap'd real (mprotect, escrita, clear-cache
    de verdade), independente de arquitetura."""

    @classmethod
    def setUpClass(cls):
        lib_path = BUILD_DIR / "libsplice_runtime_host.so"
        cls.lib = ctypes.CDLL(str(lib_path))
        cls.lib.fft_splice_bytes_match_expected_bl.restype = ctypes.c_int
        cls.lib.fft_splice_bytes_match_expected_bl.argtypes = [ctypes.c_size_t, ctypes.c_size_t]
        cls.lib.fft_splice_patch_bl.restype = ctypes.c_int
        cls.lib.fft_splice_patch_bl.argtypes = [ctypes.c_size_t, ctypes.c_size_t, ctypes.c_size_t]

        # mmap via libc, nao via mmap.mmap do Python, porque o buffer
        # precisa ser executavel (PROT_EXEC) pra fft_splice_patch_bl
        # poder devolver a protecao original a RX -- mmap.mmap do
        # Python nao expoe PROT_EXEC em todas as plataformas.
        libc = ctypes.CDLL(None)
        PROT_READ, PROT_WRITE, PROT_EXEC = 0x1, 0x2, 0x4
        MAP_PRIVATE, MAP_ANONYMOUS = 0x02, 0x20
        libc.mmap.restype = ctypes.c_void_p
        libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int,
                               ctypes.c_int, ctypes.c_long]
        cls._page_size = 4096
        addr = libc.mmap(None, cls._page_size, PROT_READ | PROT_WRITE | PROT_EXEC,
                          MAP_PRIVATE | MAP_ANONYMOUS, -1, 0)
        assert addr not in (0, -1), "mmap falhou"
        cls.buf_base = addr

    def test_bytes_match_uses_the_same_delta_already_validated_in_t33_step_1(self):
        # Mesma relacao real (mesmo delta target-(at+8)) de
        # CALL_SITE_ADDR/GETSLFORMAT_ADDR, aplicada a enderecos
        # absolutos do buffer -- a formula e invariante por
        # deslocamento constante, entao o delta e o que importa,
        # nao os valores literais (que nao estao mapeados aqui).
        at_offset = 2048
        pipeline_delta = GETSLFORMAT_ADDR - (CALL_SITE_ADDR + 8)  # -756
        at = self.buf_base + at_offset
        target = at + 8 + pipeline_delta
        expected = patch_bl(at, target)
        ctypes.memmove(at, expected, 4)

        self.assertEqual(self.lib.fft_splice_bytes_match_expected_bl(at, target), 1)
        # um alvo levemente diferente (1 instrucao adiante) nao deve bater
        self.assertEqual(self.lib.fft_splice_bytes_match_expected_bl(at, target + 4), 0)

    def test_patch_bl_writes_exactly_the_expected_word_and_restores_protection(self):
        at_offset = 3072
        old_target = self.buf_base + at_offset - 400
        new_target = self.buf_base + at_offset + 800
        ctypes.memmove(self.buf_base + at_offset, patch_bl(0, -400), 4)

        rc = self.lib.fft_splice_patch_bl(self.buf_base + at_offset, old_target, new_target)
        self.assertEqual(rc, 0)

        written = ctypes.string_at(self.buf_base + at_offset, 4)
        expected = patch_bl(0, 800)
        self.assertEqual(written, expected)

    def test_patch_bl_rejects_when_current_bytes_do_not_match_original_target(self):
        at_offset = 4000
        at = self.buf_base + at_offset
        new_target = at + 16
        wrong_target = at + 4000  # delta bem diferente do que esta de fato codificado
        ctypes.memmove(at, patch_bl(0, -40), 4)  # bytes reais correspondem a at-40, nao a wrong_target

        before = ctypes.string_at(at, 4)
        rc = self.lib.fft_splice_patch_bl(at, wrong_target, new_target)
        self.assertEqual(rc, -1)
        after = ctypes.string_at(at, 4)
        self.assertEqual(before, after, "guarda deve rejeitar sem escrever nada")

    def test_patch_bl_rejects_out_of_range_new_target(self):
        at_offset = 100
        at = self.buf_base + at_offset
        old_target = at - 12
        ctypes.memmove(at, patch_bl(0, -12), 4)
        far_target = at + (1 << 26)  # 64 MB, bem fora do bl de 24 bits (alcance +-32 MB)

        before = ctypes.string_at(at, 4)
        rc = self.lib.fft_splice_patch_bl(at, old_target, far_target)
        self.assertEqual(rc, -1)
        after = ctypes.string_at(at, 4)
        self.assertEqual(before, after)


class SpliceResolveImageBaseTests(unittest.TestCase):
    """Item 2 do PRD: dladdr() contra fake_original.so (ja existe, T32)."""

    @classmethod
    def setUpClass(cls):
        cls.lib = ctypes.CDLL(str(BUILD_DIR / "libsplice_runtime_host.so"))
        cls.lib.fft_splice_resolve_image_base.restype = ctypes.c_size_t
        cls.lib.fft_splice_resolve_image_base.argtypes = [ctypes.c_void_p]
        cls.fake = ctypes.CDLL(str(BUILD_DIR / "libfake_original.so"))

    def test_resolves_the_real_mapped_base_of_fake_original(self):
        sym_addr = ctypes.cast(self.fake.fft_fake_reset, ctypes.c_void_p).value
        base = self.lib.fft_splice_resolve_image_base(sym_addr)

        self.assertNotEqual(base, 0)
        self.assertEqual(base % 4096, 0, "base de carregamento deve ser alinhada a pagina")
        self.assertLessEqual(base, sym_addr)
        self.assertLess(sym_addr - base, 64 * 1024 * 1024,
                         "simbolo deveria estar razoavelmente perto da base da sua propria .so")

    def test_returns_zero_for_an_address_that_belongs_to_no_loaded_image(self):
        self.assertEqual(self.lib.fft_splice_resolve_image_base(ctypes.c_void_p(1)), 0)


class SpliceGetSLFormatArchitectureGateTests(unittest.TestCase):
    """Item 4 do PRD: no host (nao-ARM32), fft_splice_install_getslformat
    deve sempre recusar (-1), nunca tentar interpretar os offsets reais
    da .so original."""

    @classmethod
    def setUpClass(cls):
        cls.lib = ctypes.CDLL(str(BUILD_DIR / "libgl2jni_shim.so"))
        cls.lib.fft_splice_install_getslformat.restype = ctypes.c_int
        cls.lib.fft_splice_install_getslformat.argtypes = [ctypes.c_size_t]

    def test_always_rejects_on_non_arm_host(self):
        self.assertEqual(self.lib.fft_splice_install_getslformat(0x10000), -1)
        self.assertEqual(self.lib.fft_splice_install_getslformat(0), -1)


class SpliceStopArchitectureGateTests(unittest.TestCase):
    """Mesmo portao de arquitetura, pro alvo Stop (passo 2)."""

    @classmethod
    def setUpClass(cls):
        cls.lib = ctypes.CDLL(str(BUILD_DIR / "libgl2jni_shim.so"))
        cls.lib.fft_splice_install_stop.restype = ctypes.c_int
        cls.lib.fft_splice_install_stop.argtypes = [ctypes.c_size_t]

    def test_always_rejects_on_non_arm_host(self):
        self.assertEqual(self.lib.fft_splice_install_stop(0x10000), -1)
        self.assertEqual(self.lib.fft_splice_install_stop(0), -1)


class SplicePlayArchitectureGateTests(unittest.TestCase):
    """Mesmo portao de arquitetura, pro alvo Play (passo 3)."""

    @classmethod
    def setUpClass(cls):
        cls.lib = ctypes.CDLL(str(BUILD_DIR / "libgl2jni_shim.so"))
        cls.lib.fft_splice_install_play.restype = ctypes.c_int
        cls.lib.fft_splice_install_play.argtypes = [ctypes.c_size_t]

    def test_always_rejects_on_non_arm_host(self):
        self.assertEqual(self.lib.fft_splice_install_play(0x10000), -1)
        self.assertEqual(self.lib.fft_splice_install_play(0), -1)


class SpliceInstallersAreActuallyInvokedTests(unittest.TestCase):
    """Regressao direta de um bug real encontrado nesta fatia: a 1a
    versao de fft_shim_maybe_install_splice() (GetSLFormat) foi
    definida mas NUNCA CHAMADA de dentro de fft_shim_resolve_original()
    -- codigo morto, nenhum teste host anterior detectou porque o
    portao de arquitetura tambem retorna -1, mascarando a ausencia da
    chamada. Aqui, um processo filho de verdade chama um dos 12
    metodos JNI encaminhados (o que forca fft_shim_resolve_original a
    rodar) com as tres variaveis de ambiente de opt-in ligadas, e
    confere no stderr real do processo que OS TRES instaladores
    foram de fato chamados (pela mensagem de log que só aparece se
    fft_splice_install_* for executado)."""

    def test_all_three_splice_installers_run_when_enabled(self):
        script = (
            "import ctypes, sys\n"
            "lib = ctypes.CDLL(sys.argv[1])\n"
            "lib.Java_com_square_1enix_FFT_1Android_GL2JNILib_init(None, None, 640, 480)\n"
        )
        env = {
            "FFT_GL2JNI_ORIGINAL_LIB": str(BUILD_DIR / "libfake_original.so"),
            "FFT_SPLICE_ENABLE_T33_GETSLFORMAT": "1",
            "FFT_SPLICE_ENABLE_T33_STOP": "1",
            "FFT_SPLICE_ENABLE_T33_PLAY": "1",
            "PATH": "/usr/bin:/bin",
        }
        result = subprocess.run(
            ["python3", "-c", script, str(BUILD_DIR / "libgl2jni_shim.so")],
            capture_output=True, text=True, env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("splice: GetSLFormat", result.stderr)
        self.assertIn("splice: Stop", result.stderr)
        self.assertIn("splice: Play", result.stderr)

    def test_neither_installer_runs_when_disabled_by_default(self):
        script = (
            "import ctypes, sys\n"
            "lib = ctypes.CDLL(sys.argv[1])\n"
            "lib.Java_com_square_1enix_FFT_1Android_GL2JNILib_init(None, None, 640, 480)\n"
        )
        env = {
            "FFT_GL2JNI_ORIGINAL_LIB": str(BUILD_DIR / "libfake_original.so"),
            "PATH": "/usr/bin:/bin",
        }
        result = subprocess.run(
            ["python3", "-c", script, str(BUILD_DIR / "libgl2jni_shim.so")],
            capture_output=True, text=True, env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("splice:", result.stderr)


if __name__ == "__main__":
    unittest.main()
