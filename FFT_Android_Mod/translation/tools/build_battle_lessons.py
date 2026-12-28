"""Gera as oito lições de batalha do tutorial em PT-BR.

Ao abrir uma dessas cenas (411 a 425), o jogo troca o roteiro e o texto lidos do
OBB por cópias que ficam dentro da libgl2jni.so, então a tradução do OBB nunca
aparece. A biblioteca extra leva os textos traduzidos e troca os ponteiros para
eles (native/jni/dat_lessons.c). O jogo copia sempre o tamanho do texto inglês:
cada tradução precisa caber nele e é completada com zeros.

As falas vêm de story.json; battle_lessons.json tem só as que não existem no OBB.
"""
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import patch_story
from fft_text import decode_bytes, encode_string

DATA_DELTA = 0x1000
COUNT = 8
# Endereços virtuais das tabelas de ponteiros e de tamanhos: batalha e mapa.
POINTERS, SIZES = (0x343388, 0x3434D4), (0x2F22C4, 0x2FABAC)


def load():
    extra = json.loads((ROOT / "translation/ptbr/battle_lessons.json").read_text(encoding="utf-8"))["lines"]
    table = patch_story.load()
    if len(dict(extra)) != len(extra) or table.keys() & dict(extra).keys():
        raise ValueError("fala repetida")
    return {**table, **dict(extra)}


def originals(elf):
    """Por tabela, [(endereço, texto em inglês)] das oito lições."""
    found = []
    for pointers, sizes in zip(POINTERS, SIZES):
        addresses = struct.unpack_from(f"<{COUNT}I", elf, pointers - DATA_DELTA)
        lengths = struct.unpack_from(f"<{COUNT}I", elf, sizes)
        found.append([(a, bytes(elf[a:a + n])) for a, n in zip(addresses, lengths)])
    if [text for _, text in found[0]] != [text for _, text in found[1]]:
        raise ValueError("as duas cópias das lições são diferentes")
    return found


def translate(text, table):
    new = b""
    for raw in patch_story.messages(text.rstrip(b"\0")):
        english = decode_bytes(raw)
        if english == "{SP2}":  # fala vazia, só ocupa a posição
            new += raw + bytes([patch_story.END])
        else:
            new += encode_string(table[english], patch_story.END)
    if len(new) > len(text):
        raise ValueError(f"a tradução passa {len(new) - len(text)} bytes do original")
    return new.ljust(len(text), b"\0")


def main(output, elf):
    battle, world = originals(elf.read_bytes())
    table = load()
    lines, entries, at, text = ['#include "dat_lessons.h"', ""], [], 0, b""
    for number, (_, english) in enumerate(battle):
        entries.append(f"    {{{{0x{battle[number][0]:x}, 0x{world[number][0]:x}}}, {at}}},")
        text += translate(english, table)
        at = len(text)
    lines += ["const struct fft_lesson fft_lessons[FFT_LESSONS] = {", *entries, "};",
              "const char fft_lesson_text[] = {",
              *("    " + ", ".join(f"(char){b}" for b in text[i:i + 12]) + ","
                for i in range(0, len(text), 12)), "};", ""]
    (output / "lessons_ptbr.c").write_text("\n".join(lines))
    print(f"lições de batalha: {COUNT} em PT-BR, {len(text)} bytes")


if __name__ == "__main__":
    main(Path(sys.argv[1]), ROOT / "src/lib/armeabi/libgl2jni.so")
