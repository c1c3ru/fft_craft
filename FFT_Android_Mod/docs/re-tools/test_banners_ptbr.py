"""Avisos grandes da batalha em PT-BR (native/jni/dat_banners.c).

Roda o remendo compilado num emulador, sobre a biblioteca do jogo, e lê a lista
de recortes do mesmo jeito que a rotina 0x1483ac. Não prova o uso no aparelho.
"""
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

import test_system_messages_ptbr as emulator

ROOT = Path(__file__).resolve().parents[2]
BOUNDS, PIECES = 0x385924, 0x385930
ENGLISH = {0: "COMMENCE!", 1: "THE BATTLE IS WON!", 2: "BONUS COIN", 4: "BATTLE TROPHIES", 5: "DESERTION THREAT",
           6: "DESERTION", 8: "DESERTED", 9: "DESERTED", 10: "JOINED"}
PORTUGUESE = {0: "LUTEM!", 1: "BATALHA VENCIDA!", 2: "GIL EXTRA", 4: "RECOMPENSAS", 5: "PODE DESERTAR",
              6: "ABANDONO", 8: "DESERTOU", 9: "DESERTOU", 10: "ENTROU"}
# Alfabeto da folha, na ordem do desenho: fim de cada letra em meia escala (medido no registro 303).
ROWS = {0: ("BCDEFGHIJKLNOPR", (2, 17.5, 34.5, 51, 66.5, 81, 97.5, 117, 130, 145.5, 163, 178, 193, 210.5, 226.5),
            (14.5, 31, 48, 63, 78, 95, 111, 121, 140, 159, 174, 190.5, 207.5, 223, 240)),
        24: ("STUVWXYZ?!QAMW", (2, 17, 33, 49, 65.5, 83.5, 98.5, 116, 135, 149, 160, 177.5, 197, 216.5),
             (14, 29, 46.5, 63, 81.5, 97, 112, 128, 142.5, 153, 174.5, 192.5, 212, 233.5))}


@unittest.skipUnless(emulator.unicorn and emulator.CLANG.exists(), "sem unicorn ou NDK")
class Banners(unittest.TestCase):
    GAME = emulator.Arm.GAME

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            library = Path(directory) / "banners.so"
            subprocess.run([emulator.CLANG, "-std=gnu11", "-marm", "-fPIC", "-shared", "-O2", "-Wall", "-Wextra",
                            "-Werror", "-I", ROOT / "native/jni", ROOT / "native/jni/dat_banners.c",
                            "-Wl,--hash-style=sysv", "-o", library], check=True)
            cls.library = library.read_bytes()

    def machine(self):
        helper = emulator.Arm("test_same_message_as_the_original_code")
        helper.library = self.library
        uc = helper.machine()
        return helper, uc, helper.load(uc)

    def banner(self, uc, number):
        first, last = uc.mem_read(self.GAME + BOUNDS + number, 2)
        return [struct.unpack("<6h", uc.mem_read(self.GAME + PIECES + 12 * i, 12)) for i in range(first, last)]

    def read(self, pieces):
        text = ""
        for u, v, w, _, _, _ in pieces:
            if v == 48:
                text += " "
                continue
            names, starts, ends = ROWS[v]
            inside = [n for n, a, z in zip(names, starts, ends) if u <= a and z <= u + w]
            touched = [n for n, a, z in zip(names, starts, ends) if u < z and a < u + w]
            self.assertEqual(inside, touched, "letra cortada ou pedaço da vizinha")
            self.assertEqual(len(inside), 1)
            text += inside[0]
        return text

    def test_the_words_the_game_will_draw(self):
        self.assertTrue(all(len(PORTUGUESE[n]) <= len(ENGLISH[n]) for n in ENGLISH))
        helper, uc, names = self.machine()
        self.assertEqual({n: self.read(self.banner(uc, n)) for n in ENGLISH}, ENGLISH)
        old = {n: self.banner(uc, n) for n in range(11)}
        before = bytes(uc.mem_read(self.GAME, 0x4424E4))
        self.assertEqual(helper.call(uc, names["fft_banners_install"], self.GAME), 0)
        for number, text in PORTUGUESE.items():
            new = self.banner(uc, number)
            self.assertEqual(self.read(new), text.ljust(len(ENGLISH[number])))
            self.assertEqual({p[5] for p in new}, {old[number][0][5]})  # mesma altura na tela
            word = new[:len(text)]
            self.assertLessEqual(abs(word[0][4] + word[-1][4] + word[-1][2]), 1)  # no centro
            self.assertTrue(all(a[4] + a[2] == b[4] for a, b in zip(word, word[1:])))
            self.assertGreaterEqual(word[0][4], -120)
        self.assertEqual(self.banner(uc, 3), old[3])  # valor em gil: o jogo escreve os algarismos
        after = bytes(uc.mem_read(self.GAME, 0x4424E4))
        changed = [i for i in range(len(before)) if before[i] != after[i]]
        self.assertTrue(PIECES <= changed[0] and changed[-1] < PIECES + 12 * 108)

    def test_unexpected_library_is_left_alone(self):
        helper, uc, names = self.machine()
        uc.mem_write(self.GAME + PIECES + 12 * 107, b"\0")
        before = bytes(uc.mem_read(self.GAME, 0x4424E4))
        self.assertEqual(helper.call(uc, names["fft_banners_install"], self.GAME), 0xFFFFFFFF)
        self.assertEqual(bytes(uc.mem_read(self.GAME, 0x4424E4)), before)


if __name__ == "__main__":
    unittest.main()
