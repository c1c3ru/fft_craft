"""Grava as falas da história em PT-BR no OBB, sem mudar o tamanho do arquivo.

As cenas são blocos fixos de 10240 bytes. O primeiro inteiro de cada bloco é a
posição do texto dentro dele (F2F2F2F2 = cena sem texto); do texto até o fim do
bloco há zeros. Só esse trecho é reescrito: os comandos da cena não mudam.

A mesma fala se repete em várias cenas, então story.json é uma lista única de
pares [inglês, português] aplicada a todas. A comparação é feita com o texto
decodificado, porque o jogo usa mais de um código para o mesmo caractere; falas
sem tradução ficam com os bytes originais.

Uso: patch_story.py ORIGINAL.obb NOVO.obb
"""
import hashlib
import json
import shutil
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fft_text import TWO_BYTE_LEAD, decode_bytes, encode_string

STORY = Path(__file__).resolve().parents[1] / "ptbr/story.json"
# Saída de docs/re-tools/fix_opening_messages.py desde #917 (6289a31e). Antes: cf53f32b… (ccf05ceb).
OBB_SHA = "6c782e688d266364a2adbded1b333555a56cbe5465a76b64be9b39a956312400"
BASE, SIZE, COUNT = 0x45E800, 0x2800, 744
NO_TEXT = 0xF2F2F2F2
END = 0xFE


def load():
    lines = json.loads(STORY.read_text(encoding="utf-8"))["lines"]
    table = dict(lines)
    if len(table) != len(lines):
        raise ValueError("fala repetida em story.json")
    return table


def messages(text):
    """Separa as falas; FE só é fim quando não é o segundo byte de um código."""
    found, start, at = [], 0, 0
    while at < len(text):
        if text[at] == END:
            found.append(text[start:at])
            start = at + 1
        at += 2 if text[at] in TWO_BYTE_LEAD else 1
    if start != len(text):
        raise ValueError("fala sem fim")
    return found


def patch(block, table):
    """(bloco com as falas trocadas, falas em inglês encontradas)."""
    at = struct.unpack_from("<I", block)[0]
    if at == NO_TEXT:
        return block, set()
    if len(block) != SIZE or not 4 <= at < SIZE:
        raise ValueError("bloco inesperado")
    text, used = b"", set()
    for raw in messages(block[at:].rstrip(b"\0")):
        english = decode_bytes(raw)
        if english in table:
            used.add(english)
            text += encode_string(table[english], END)
        else:
            text += raw + bytes([END])
    if len(text) >= SIZE - at:
        raise ValueError("a tradução não cabe na cena")
    return block[:at] + text.ljust(SIZE - at, b"\0"), used


def main(source, target):
    if target.exists():
        raise SystemExit(f"{target} já existe")
    table, used, blocks = load(), set(), []
    with source.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != OBB_SHA:
            raise SystemExit("OBB original inesperado")
        stream.seek(BASE)
        for number in range(COUNT):
            try:
                block, found = patch(stream.read(SIZE), table)
            except ValueError as error:
                raise SystemExit(f"cena {number}: {error}")
            blocks.append(block)
            used |= found
    if used != table.keys():
        raise SystemExit(f"falas que não existem no OBB: {sorted(table.keys() - used)[:3]}")
    shutil.copyfile(source, target)
    with target.open("r+b") as stream:
        stream.seek(BASE)
        stream.write(b"".join(blocks))
    with target.open("rb") as stream:
        print(hashlib.file_digest(stream, "sha256").hexdigest(), target)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:3]))
