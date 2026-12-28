"""Grava em um OBB de trabalho os textos das cidades e da taverna em PT-BR.

Ficam na entrada 41 do fftpack.bin (menus do mapa, rumores, tarefas, falas do
taverneiro), já com os endereços corrigidos por fix_opening_messages.py. As
mensagens mudam de tamanho; a entrada não: a sobra do fim vira zeros e os 32
endereços do cabeçalho são refeitos.

Uso: patch_world_menus.py COPIA.obb      (world_menus.json: pares [atual, novo])
"""
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "docs/re-tools")]
import fix_opening_messages as opening
from fft_text import encode_string

TABLE = ROOT / "translation/ptbr/world_menus.json"
ENTRY, COUNT, HEADER = 41, 5872, 128


def load():
    pairs = json.loads(TABLE.read_text(encoding="utf-8"))["strings"]
    if len({old for old, _ in pairs}) != len(pairs):
        raise ValueError("texto repetido")
    return pairs


def messages(entry):
    body = entry[HEADER:]
    starts = opening.boundaries(body)
    found = [body[a:b] for a, b in zip(starts, starts[1:])]
    if len(found) != COUNT or any(body[starts[-1]:]):
        raise ValueError("entrada inesperada")
    if struct.unpack("<32I", entry[:HEADER]) != tuple(starts[i] for i in opening.GROUPS[ENTRY]):
        raise ValueError("endereços inesperados: rode antes fix_opening_messages.py")
    return found


def patch(entry, pairs):
    table = {encode_string(old, end): encode_string(new, end)
             for old, new in pairs for end in (0xFE, 0xFF)}
    old = messages(entry)
    present = set(old)
    missing = [a for a, _ in pairs if not {encode_string(a, 0xFE), encode_string(a, 0xFF)} & present]
    if missing:
        raise ValueError(f"textos que não estão na entrada: {missing[:3]}")
    new = [table.get(raw, raw) for raw in old]
    body = b"".join(new)
    if len(body) > len(entry) - HEADER:
        raise ValueError(f"a tradução passa {len(body) - len(entry) + HEADER} bytes do espaço")
    starts = opening.boundaries(body)
    header = struct.pack("<32I", *(starts[i] for i in opening.GROUPS[ENTRY]))
    return (header + body).ljust(len(entry), b"\0")


def main(obb):
    with obb.open("r+b") as stream:
        clusters = opening.pack_clusters(stream)
        at, entry = next((a, data) for i, a, data in opening.entries(stream) if i == ENTRY)
        data = patch(entry, load())
        done = 0
        for position, size in opening.spans(clusters, at, len(data)):
            stream.seek(position)
            stream.write(data[done:done + size])
            done += size
        if opening.read(stream, clusters, at, len(data)) != data:
            raise ValueError("a gravação não confere")
    print(f"textos das cidades gravados em {obb}: sobram "
          f"{len(data) - len(data.rstrip(bytes(1)))} bytes")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
