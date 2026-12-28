"""Grava em um OBB de trabalho as lições do tutorial (mestre Darlavon) e os
textos da taverna (rumores e descrições das tarefas) em PT-BR.

São nove textos no OBB, fora dos blocos da história: 15 zeros e as mensagens
terminadas em FE, na ordem que o jogo usa. Cada tradução ocupa no máximo o
tamanho do original; o resto vira zeros. Mensagens vazias no fim são mantidas.

Uso: patch_tutorial.py COPIA.obb
(tutorial.json e tavern.json: pares [inglês, português])
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fft_text import decode_bytes, encode_string
from patch_story import END, messages

TABLES = Path(__file__).resolve().parents[1] / "ptbr"
HEADER, ROOM = 15, 0x8000


def load(name="tutorial.json"):
    return json.loads((TABLES / name).read_text(encoding="utf-8"))["lessons"]


def patch(data, lines):
    """`data` começa na lição; devolve só o trecho a gravar."""
    size = data.index(bytes(32), HEADER) - HEADER
    old = messages(data[HEADER:HEADER + size])
    lines = lines + [["", ""]] * (len(old) - len(lines))
    if any(data[:HEADER]) or [decode_bytes(raw) for raw in old] != [line[0] for line in lines]:
        raise ValueError("texto em inglês inesperado")
    new = b"".join(encode_string(line[1], END) for line in lines)
    if len(new) > size:
        raise ValueError(f"a tradução passa {len(new) - size} bytes do original")
    return bytes(HEADER) + new.ljust(size, b"\0")


def main(obb):
    with obb.open("r+b") as stream:
        ready = []
        for lesson in load() + load("tavern.json"):
            stream.seek(lesson["offset"])
            ready.append((lesson["offset"], patch(stream.read(ROOM), lesson["lines"])))
        for offset, data in ready:
            stream.seek(offset)
            stream.write(data)
    print(f"{len(ready)} textos (tutorial e taverna) gravados em {obb}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
