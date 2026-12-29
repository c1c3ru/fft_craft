"""Prólogo e títulos dos capítulos em PT-BR: registros 145, 146 e 137 do g2d.dat
(512x512, 4 bits por ponto).

O prólogo usa as letras da folha 142 (a mesma família); H, vírgula e interrogação são
recortados do próprio prólogo. Cada linha fica na altura da original e não passa da
largura dela, porque não sabemos o recorte que o jogo usa. Os capítulos usam as letras
dos títulos originais; o D e as maiúsculas grandes que faltavam são montados com elas.
"""
from PIL import Image, ImageChops, ImageDraw

import place_names
from ui_sheets import parts, stroke

SIDE, CELL, BASE = 512, place_names.CELL, place_names.BASE
PROLOGUE = {
    145: """Sou Arazlam, e estudo a Idade Média de Ivalice.
Decerto conhece a Guerra dos Leões, não?
Foi uma guerra de sucessão
que partiu Ivalice em duas.
Nela surge pela primeira vez Delita Heiral,
um jovem até então desconhecido,
o herói que faria cair o pano
sobre esse ato sombrio.
Seu heroísmo é célebre: uma história
que todos em nossa terra conhecem.
Mas o que os olhos veem costuma ser
só um pedaço da verdade.
Havia um outro jovem,
o caçula da Casa Beoulve, famosa
por formar líderes de cavaleiros.""",
    146: """Não há registro oficial do papel
que ele teve na história.
Contudo, segundo os Papéis de Durai,
cuja existência só veio
a público no ano passado, depois de
muito tempo ocultos pela Igreja, esse
jovem esquecido é o verdadeiro herói.
A Igreja afirma que era um herege,
um agitador que perturbou a paz.
Em qual versão acreditar?
Venha comigo em busca da resposta.
Mas, antes de começar,
poderia me dizer seu nome
e a data em que nasceu?""",
}
# Recortes do prólogo original: x inicial, x final, última linha de tinta.
PLACES = {"H": (390, 412, 151), ",": (148, 156, 23), "?": (332, 341, 311)}
CHAPTERS = 137
ROW, FIRST_BASE = 32, 23  # distância entre as linhas e última linha de tinta da primeira


def image(record):
    if len(record) != SIDE * SIDE // 2:
        raise ValueError("folha em formato inesperado")
    return Image.frombytes("L", (SIDE, SIDE), bytes(v * 17 for b in record for v in (b & 15, b >> 4)))


def packed(picture):
    values = [(v + 8) // 17 for v in picture.tobytes()]
    return bytes(a | b << 4 for a, b in zip(values[::2], values[1::2]))


def cut(ink, x0, x1, base, pieces=1):
    """Recorte de uma letra, sem os pedaços das vizinhas."""
    glyph = Image.new("L", (x1 - x0, CELL))
    glyph.paste(ink.crop((x0, base - BASE + 1, x1, base - BASE + 1 + CELL)), (0, 0))
    kept = {near for part in sorted(parts(glyph), key=len)[-pieces:] for x, y in part
            for near in ((x + i, y + j) for i in (-1, 0, 1) for j in (-1, 0, 1))}
    for x in range(glyph.width):
        for y in range(CELL):
            if (x, y) not in kept:
                glyph.putpixel((x, y), 0)
    box = glyph.getbbox()
    return glyph.crop((box[0], 0, box[2], CELL))


def prologue_letters(records, sheet):
    letters = place_names.alphabet(place_names.sheet_image(sheet))
    first, second = (ImageChops.invert(image(records[i])) for i in (145, 146))
    letters["H"] = cut(first, *PLACES["H"])
    letters[","] = cut(first, *PLACES[","])
    letters["?"] = cut(second, *PLACES["?"], 2)
    letters["x"] = ImageChops.lighter(stroke((12, CELL), [(1.2, BASE - 10), (10.4, BASE - 1)], 2.3),
                                      stroke((12, CELL), [(10, BASE - 10), (1.4, BASE - 1)], 1.3))
    letters[":"] = ImageChops.lighter(letters["."], ImageChops.offset(letters["."], 0, -7))
    return letters


def width(picture, line):
    box = picture.crop((0, line * ROW, SIDE, (line + 1) * ROW)).getbbox()
    return box[2] if box else 0


def prologue(record, text, letters):
    old, new = ImageChops.invert(image(record)), Image.new("L", (SIDE, SIDE))
    lines = text.split("\n")
    for number, line in enumerate(lines):
        ink = place_names.phrase(line, letters, 8)
        if ink.width + 3 > width(old, number):
            raise ValueError(f"linha larga demais: {line!r}, {ink.width} pontos em {width(old, number)}")
        # O jogo centraliza cada linha pela largura da original (visto no Xiaomi).
        new.paste(ink, ((width(old, number) + 3 - ink.width) // 2, FIRST_BASE + number * ROW - BASE + 1))
    if width(old, len(lines) - 1) == 0 or (len(lines) < 16 and width(old, len(lines))):
        raise ValueError("o número de linhas mudou")
    return packed(ImageChops.invert(new))


# ---------------------------------------------------------------- capítulos
SMALL = {  # letra: x inicial, x final, última linha de tinta
    "E": (432, 447, 66), "R": (447, 466, 66), "M": (347, 374, 66), "H": (306, 325, 66), "S": (281, 294, 221),
    "U": (297, 315, 221), "V": (381, 401, 221), "N": (425, 447, 221), "T": (448, 468, 221), "P": (327, 342, 195),
    "I": (320, 327, 195), "B": (318, 334, 221), "L": (382, 396, 322), "A": (359, 382, 322), "O": (355, 376, 450),
}
BIG = {"C": (50, 82), "A": (114, 146), "P": (146, 168), "T": (168, 197)}
TITLES = (  # linha de base do último ponto, texto
    (66, "OS HUMILDES"), (195, "OS MANIPULADORES"), (221, "E OS SUBMISSOS"), (322, "OS VALENTES"),
    (450, "EM NOME DO AMOR"))
RIGHT, LEFT, NUMBER = 467, 50, 243
CAP = 30  # linha de base dentro das letras grandes


def chapters(record):
    old = image(record)
    small = {letter: cut(old, *place) for letter, place in SMALL.items()}
    bowl = small["O"].crop((small["O"].width // 2 - 2, 0, small["O"].width, CELL))
    small["D"] = Image.new("L", (bowl.width + 5, CELL))
    small["D"].paste(bowl, (5, 0))
    small["D"].paste(ImageChops.lighter(small["D"].crop((0, 0, small["I"].width, CELL)), small["I"]), (0, 0))
    big = {}
    for letter, (x0, x1) in BIG.items():
        big[letter] = old.crop((x0, 33 - CAP, x1, 33 - CAP + 34))
    for letter in "IULO":
        glyph = small[letter].crop((0, BASE - 19, small[letter].width, BASE))
        big[letter] = Image.new("L", (round(glyph.width * 1.4), 34))
        big[letter].paste(glyph.resize((big[letter].width, 27), Image.LANCZOS), (0, CAP - 26))
    accent = stroke((big["I"].width + 6, 34), [(5, 4), (10, .8)], 2.4)
    accent.paste(ImageChops.lighter(accent.crop((3, 0, 3 + big["I"].width, 34)), big["I"].point(lambda v: v)), (3, 0))
    big["Í"] = accent
    word, pen = Image.new("L", (400, 34)), 0
    for letter in "CAPÍTULO":
        layer = Image.new("L", word.size)
        layer.paste(big[letter], (pen, 0))
        word, pen = ImageChops.lighter(word, layer), pen + big[letter].width + (-1 if letter in "AÍ" else 1)
    word = word.crop((0, 0, word.getbbox()[2], 34))
    if word.width > NUMBER - LEFT:
        word = word.resize((NUMBER - LEFT, 34), Image.LANCZOS)
    new = old.copy()
    for number in range(4):
        top = number * 128
        new.paste(0, (44, top, NUMBER + 4, top + 38))
        new.paste(word, (LEFT, top + 33 - CAP))
    for base, _ in TITLES:
        new.paste(0, (44, base - 20, 480, base + 5))
    for base, text in TITLES:
        ink = place_names.phrase(text, small, 9)
        new.paste(ink, (RIGHT - ink.width, base - BASE + 1))
    return packed(new)


def translate(records, sheet):
    letters = prologue_letters(records, sheet)
    images = {i: prologue(records[i], text, letters) for i, text in PROLOGUE.items()}
    images[CHAPTERS] = chapters(records[CHAPTERS])
    return images
