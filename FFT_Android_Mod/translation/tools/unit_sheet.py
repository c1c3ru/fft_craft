"""Palavras da folha de personagens (fftpack.bin, entrada 21, 256x512 em 4 bits) em PT-BR.

São desenho: "Unavailable" na lista do grupo e "1st Squad / Positions / Remaining" na
escolha de unidades. Cada palavra nova fica dentro do espaço da original. As letras saem da própria folha; só as que ela não tem são desenhadas aqui.

    python unit_sheet.py COPIA.obb
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "docs/re-tools")]
import fix_opening_messages as opening

ENTRY, W, SIZE = 21, 256, 0x10000
OUTLINE = 4
# letra: (x inicial, largura, linha de base) na folha original
CUTS = {
    "o": (200, 3, 262), "s": (204, 3, 262), "i": (208, 1, 262), "t": (210, 3, 262), "u": (242, 3, 262),
    "a": (246, 3, 262), "d": (250, 3, 262), "q": (238, 3, 262), "S": (233, 4, 262), "R": (193, 4, 274),
    "e": (198, 3, 274), "m": (202, 5, 274), "n": (214, 3, 274), "g": (224, 3, 274), ":": (229, 1, 274),
    "E": (193, 3, 410), "p": (208, 3, 410),
}
DRAWN = {
    "A": ".f1f. .1.1. 3f.f3 11111 1...1 1...1", "V": "1...1 1...1 f3.3f .1.1. .f3f. ..1..",
    "N": "1...1 11..1 1f1.1 1.1f1 1..11 1...1", "G": "f11f 1..3 1... 1.11 1..1 f11f",
    "r": ".. .. 1f 1. 1. 1.", "1": ".1. 11. .1. .1. .1. 111", "2": "f1f 1.1 ..1 .1f 1.. 111",
    "º": "f1f 1.1 f1f ... 111 ...",
}
# Encostam no fim do espaço, por causa do que o jogo escreve ao lado; "Ausente" fica no meio.
RIGHT, MIDDLE = {"Vagas:", "Restam:", "1º", "2º"}, {"Ausente"}
# original: (x inicial, x final com o contorno, linha de base), novo
WORDS = {
    "Positions:": ((194, 231, 262), "Vagas:"), "Squad": ((232, 254, 262), "Grupo"),
    "Remaining:": ((192, 231, 274), "Restam:"), "2nd": ((232, 247, 274), "2º"), "1st": ((193, 207, 286), "1º"),
    "Unavailable": ((192, 232, 398), "Ausente"), "Equipped": ((192, 224, 410), "Equipado"),
    "Cannot equip": ((192, 238, 422), "Não equipa"), "Missing": ((192, 220, 434), "Sumiu"),
}


def pixels(data):
    return [v for b in data for v in (b & 15, b >> 4)]


def alphabet(px):
    """{letra: {(x, linha acima da base): cor}}; abaixo da base a linha é negativa."""
    letters = {}
    for letter, (x0, width, base) in CUTS.items():
        letters[letter] = {(x, up): px[(base - up) * W + x0 + x] for x in range(width)
                           for up in range(-2 if letter in "qpg" else 0, 6)
                           if px[(base - up) * W + x0 + x] not in (0, OUTLINE)}
    for letter, rows in DRAWN.items():
        letters[letter] = {(x, 5 - y): int(c, 16) for y, row in enumerate(rows.split())
                           for x, c in enumerate(row) if c != "."}
    letters["ã"] = {**letters["a"], (0, 5): 15, (1, 5): 1, (2, 5): 15}  # til de uma linha
    return letters


def compose(text, letters):
    word, pen = {}, 1
    for letter in text:
        if letter == " ":
            pen += 2
            continue
        word.update({(x + pen, up): v for (x, up), v in letters[letter].items()})
        pen += max(x for x, _ in letters[letter]) + 2
    edge = {(x + i, up + j): OUTLINE for x, up in word for i in (-1, 0, 1) for j in (-1, 0, 1)}
    return {**edge, **word}


def translate(data):
    if len(data) != SIZE:
        raise ValueError("folha de personagens inesperada")
    px = pixels(data)
    letters = alphabet(px)
    for (x0, x1, base), text in WORDS.values():
        word = compose(text, letters)
        spare = x1 - x0 - max(x for x, _ in word) - 1
        if spare < 0:
            raise ValueError(f"{text!r} passa {-spare} pontos do espaço")
        shift = spare if text in RIGHT else spare // 2 if text in MIDDLE else 0
        for y in range(base - 6, base + 4):
            px[y * W + x0:y * W + x1] = [0] * (x1 - x0)
        for (x, up), value in word.items():
            px[(base - up) * W + x0 + shift + x] = value
    return bytes(a | b << 4 for a, b in zip(px[::2], px[1::2]))


def place(stream):
    """(setores do pacote, posição, bytes) da folha."""
    clusters = opening.pack_clusters(stream)
    first, last = (int.from_bytes(opening.read(stream, clusters, 8 + 4 * i, 4), "little") for i in (ENTRY, ENTRY + 1))
    return clusters, first, opening.read(stream, clusters, first, last - first)


def main(obb):
    with opening.fat.OBB.open("rb") as source:
        original = place(source)[2]
    data = translate(original)
    with obb.open("r+b") as stream:
        clusters, at, current = place(stream)
        if current != original:
            raise ValueError("a folha de personagens do destino tem outra mudança")
        done = 0
        for position, size in opening.spans(clusters, at, len(data)):
            stream.seek(position)
            stream.write(data[done:done + size])
            done += size
        if place(stream)[2] != data:
            raise ValueError("a gravação não confere")
    print(f"palavras da folha de personagens gravadas em {obb}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
