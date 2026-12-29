"""Gera as mensagens PT-BR de sistema (system.json: salvar, carregar, nome,
aniversário), de batalha (battle_ui.json: avisos, menus, opções e classes) e das
cidades e telas do grupo (town_ui.json: loja, guilda, covil, equipar, habilidades),
além dos nomes de itens, habilidades, estados, terrenos e monstros (names.json) e
das descrições de classes da tela de trocar de classe (job_help.json).

Elas ficam em blocos dentro da libgl2jni.so, com várias cópias de cada frase.
Os blocos não mudam: a biblioteca extra leva uma tabela (endereço da mensagem em
inglês, posição da tradução) e as funções que localizam mensagens passam a
devolver a tradução (native/jni/dat_messages.c).

Signos, "Level" e "Empty" da lista de saves (rotina em 0x18385c) só montam o texto da
tela, em 80 bytes por linha; o save guarda números. Por isso "Nv.", mais curto.
Os dois blocos de ajuda ficam de fora: já são trocados inteiros em build_help_blocks.py.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fft_text import decode_bytes, encode_string

DATA_DELTA = 0x1000
# Endereços virtuais, do início de uma mensagem ao fim da última.
BLOCKS = {"battle": (0x36D96C, 0x3742A0), "card": (0x3C5D88, 0x3C6B7E),
          "card2": (0x3C7D08, 0x3C81F1), "shared": (0x3EB6B4, 0x3EDAC0),
          # Descrições das classes, com os requisitos, na tela de trocar de classe.
          "jobs": (0x3EDAC0, 0x3EF6B7),
          # Cópias dos nomes de classes e avisos usadas no mapa e nas telas do grupo.
          "world": (0x37A1AD, 0x37FA30), "names": (0x34AE89, 0x34D681),
          "names2": (0x386C61, 0x38A48E), "names3": (0x38AFA9, 0x38D7A9),
          # Loja, guilda e covil: menus e falas; menus das telas de unidade; nome.
          "shop_menu": (0x3C9C30, 0x3C9D0C), "shop": (0x3EF71D, 0x3F0624),
          "unit": (0x3CD110, 0x3CD329), "name_menu": (0x3CA000, 0x3CA00C)}
FILES = ("system.json", "battle_ui.json", "town_ui.json", "names.json",
         "job_help.json")


def load(files=FILES):
    pairs = [pair for name in files for pair in
             json.loads((ROOT / "translation/ptbr" / name).read_text(encoding="utf-8"))["strings"]]
    def expand(text):
        return re.sub(r"\{(\d+) x F7\}", lambda found: "{0xF7}" * int(found[1]), text)

    table = {expand(a): expand(b) for a, b in pairs}
    if len(table) != len(pairs):
        raise ValueError("frase repetida")
    return table


def text_of(raw):
    try:
        return decode_bytes(raw)
    except (IndexError, ValueError):  # dados que não são texto, no fim do bloco
        return None


def find(elf, table):
    """[(endereço, inglês em bytes)] de todas as cópias, em ordem."""
    found = []
    for first, last in sorted(BLOCKS.values()):
        at = first - DATA_DELTA
        while at < last - DATA_DELTA:
            end = at
            while elf[end] < 0xFE:
                end += 1
            if end > at and text_of(elf[at:end]) in table:
                found.append((at + DATA_DELTA, bytes(elf[at:end + 1])))
            at = end + 1
    return found


def build(elf, table):
    """(texto traduzido, [(endereço original, posição no texto)])."""
    # Cada cópia tem o seu texto: a partir dele, dat_messages.c volta ao bloco certo.
    text, entries = b"", []
    for address, raw in find(elf, table):
        entries.append((address, len(text)))
        text += encode_string(table[decode_bytes(raw[:-1])], raw[-1])
    return text, entries


def main(output, elf):
    text, entries = build(elf.read_bytes(), load())
    lines = ['#include "dat_messages.h"', "",
             "const struct fft_message fft_messages[] = {",
             *(f"    {{0x{a:x}, {at}}}," for a, at in entries), "};",
             f"const unsigned fft_message_count = {len(entries)};",
             "char fft_message_text[] = {",
             *("    " + ", ".join(f"(char){b}" for b in text[i:i + 12]) + ","
               for i in range(0, len(text), 12)), "};",
             "const unsigned fft_message_text_size = sizeof fft_message_text;", ""]
    (output / "messages_ptbr.c").write_text("\n".join(lines))
    print(f"mensagens de sistema: {len(entries)} cópias, {len(text)} bytes")


if __name__ == "__main__":
    main(Path(sys.argv[1]), ROOT / "src/lib/armeabi/libgl2jni.so")
