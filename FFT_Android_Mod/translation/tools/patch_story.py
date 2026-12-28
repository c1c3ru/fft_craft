"""Grava as falas da história em PT-BR no OBB, sem mudar o tamanho do arquivo.

As cenas são blocos fixos de 10240 bytes. O primeiro inteiro de cada bloco é a
posição do texto dentro dele (F2F2F2F2 = cena sem texto); do texto até o fim do
bloco há zeros. Só esse trecho é reescrito: os comandos da cena não mudam.

Uso: patch_story.py ORIGINAL.obb NOVO.obb
"""
import hashlib
import json
import shutil
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fft_text import encode_string

STORY = Path(__file__).resolve().parents[1] / "ptbr/story.json"
OBB_SHA = "cf53f32b576ee0e3fa33899ccb28b72b2438705c9aa989d0150a410d01c59207"
BASE, SIZE, COUNT = 0x45E800, 0x2800, 744
END = 0xFE


def load():
    scenes = json.loads(STORY.read_text(encoding="utf-8"))["scenes"]
    return {int(number): pairs for number, pairs in scenes.items()}


def encode(texts):
    return b"".join(encode_string(text, END) for text in texts)


def patch(block, pairs):
    """Bloco da cena com as falas trocadas; recusa se o original não conferir."""
    at = struct.unpack_from("<I", block)[0]
    if len(block) != SIZE or not 4 <= at < SIZE:
        raise ValueError("bloco sem texto")
    if block[at:].rstrip(b"\0") != encode(english for english, _ in pairs):
        raise ValueError("o texto original não é o esperado")
    text = encode(portuguese for _, portuguese in pairs)
    if len(text) >= SIZE - at:
        raise ValueError("a tradução não cabe na cena")
    return block[:at] + text.ljust(SIZE - at, b"\0")


def main(source, target):
    if target.exists():
        raise SystemExit(f"{target} já existe")
    with source.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != OBB_SHA:
            raise SystemExit("OBB original inesperado")
        blocks = {}
        for number, pairs in load().items():
            if not 0 <= number < COUNT:
                raise SystemExit(f"cena {number} não existe")
            stream.seek(BASE + number * SIZE)
            blocks[number] = patch(stream.read(SIZE), pairs)
    shutil.copyfile(source, target)
    with target.open("r+b") as stream:
        for number, block in blocks.items():
            stream.seek(BASE + number * SIZE)
            stream.write(block)
    with target.open("rb") as stream:
        print(hashlib.file_digest(stream, "sha256").hexdigest(), target)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:3]))
