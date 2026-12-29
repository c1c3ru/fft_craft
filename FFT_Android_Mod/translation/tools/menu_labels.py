"""Rótulos dos menus (g2d.dat, registro 138, 512x512 em 4 bits) em PT-BR.

São desenho, não texto. As letras vêm da mesma folha; só os acentos, V, O, z e j são novos.
Os nomes de estado ficam em status_labels.py.
"""
import status_labels

W = 512

# (x inicial, x final, linha do contorno de baixo) de cada letra na folha original.
GLYPHS = {
    ".": (354, 359, 78), "S": (2, 12, 318), "a": (275, 283, 78), "a final": (301, 312, 254), "l": (35, 42, 254), "t": (21, 28, 254),
    "o": (498, 508, 142), "e": (31, 41, 13), "c": (31, 40, 318), "A": (466, 479, 142), "r": (267, 275, 78),
    "m": (210, 223, 46), "H": (160, 174, 78), "b": (11, 21, 79), "i": (21, 27, 79), "P": (193, 206, 14),
    "M": (0, 15, 13), "v": (23, 32, 13), "x": (71, 81, 254), "D": (376, 389, 364), "n": (47, 58, 61), "d": (500, 510, 254),
    "E": (458, 470, 302), "f": (236, 245, 254), "u": (360, 372, 254), "s": (388, 398, 254), "U": (381, 395, 142),
    "G": (236, 250, 46), "C": (129, 141, 61), "T": (313, 325, 366), "L": (199, 211, 78),
}
SQUEEZED = {"Clas.", "Ajuda"}
DRAWN = {
    "V": """#####..####
            .###....##.
            .###....##.
            ..###..##..
            ..###..##..
            ..###..##..
            ...###.#...
            ...#####...
            ....###....
            ....###....
            .....#.....""",
    "O": """...#####...
            .###...###.
            ###.....###
            ###.....###
            ###.....###
            ###.....###
            ###.....###
            ###.....###
            ###.....###
            .###...###.
            ...#####...""",
    "z": """########
            ##...##.
            ....##..
            ...##...
            ..##....
            .##...##
            ########""",
    "j": """..##
            ..##
            ....
            .###
            ..##
            ..##
            ..##
            ..##
            ..##
            ..##
            ..##
            ##.#
            ###.""",
}
DROP = {"j": 3}  # linhas abaixo da base
# Texto: x inicial, x final, linha do contorno de baixo, área apagada (y inicial, y final).
LABELS = {
    "Mov.": (0, 41, 13, 0, 14), "Salto": (1, 42, 28, 15, 32), "Arma": (0, 58, 61, 47, 65),
    "Habil.": (1, 51, 79, 65, 84), "Veloc.": (354, 404, 302, 288, 307), "Próx": (49, 88, 254, 241, 255),
    "Dominado": (433, 510, 254, 240, 255), "Obtida": (433, 504, 430, 416, 431),
    "Valor": (193, 238, 14, 1, 16), "Hora": (193, 233, 46, 32, 48), "Efeito": (217, 270, 254, 240, 255),
    "Vez": (313, 355, 366, 353, 367),  # Turn
    "Clas.": (47, 77, 13, 0, 14), "Ajuda": (159, 199, 78, 64, 83), "Livro": (199, 255, 78, 64, 83),  # Job, Help, Ledger
    "Tem": (0, 52, 318, 303, 320),  # Stock: quantos há no estoque
    "Dias": (376, 417, 364, 350, 370),
    "Aliado": (407, 456, 302, 289, 303), "Hostil": (458, 511, 302, 289, 306), "Unid.": (382, 429, 142, 129, 143),
}


def pixels(record):
    return [v for b in record for v in (b & 15, b >> 4)]


def packed(px):
    return bytes(a | b << 4 for a, b in zip(px[::2], px[1::2]))


def glyph(source, letter):
    """{(x, altura acima do contorno de baixo): cor}"""
    if letter in DRAWN:
        rows = DRAWN[letter].split()
        ink = {(x + 1, len(rows) - DROP.get(letter, 0) - y) for y, row in enumerate(rows) for x, c in enumerate(row) if c == "#"}
        return {(x + i, up + j): 1 if (x + i, up + j) in ink else 4
                for x, up in ink for i in (-1, 0, 1) for j in (-1, 0, 1)}
    x0, x1, base = GLYPHS[letter]
    return {(x - x0, up): source[(base - up) * W + x] for x in range(x0, x1) 
            for up in range(min(base, 9 if letter in "cu" else 14) + 1)}  # acima do c e do u há pedaços das vizinhas


def squeezed(drawings, room):
    """Tira, uma a uma, a coluna mais parecida com a vizinha da letra mais larga, até caber."""
    drawings = [{p: v for p, v in d.items() if v} for d in drawings]
    wide = lambda d: max(x for x, _ in d)
    while sum(map(wide, drawings)) + 1 > room:
        drawing = max(drawings, key=wide)
        cost = {x: sum(abs(v - drawing.get((x + 1, up), 0)) for (gx, up), v in drawing.items() if gx == x)
                for x in range(2, wide(drawing) - 2)}
        gone = min(cost, key=cost.get)
        kept = {(x - (x > gone), up): v for (x, up), v in drawing.items() if x != gone}
        drawing.clear()
        drawing.update(kept)
    return drawings


def translate(record):
    if len(record) != W * W // 2:
        raise ValueError("registro 138 inesperado")
    source, out = pixels(record), pixels(record)

    def clear(x0, y0, x1, y1):
        for y in range(y0, y1):
            out[y * W + x0:y * W + x1] = [0] * (x1 - x0)

    def copy(x0, y0, x1, y1, x, y):
        for row in range(y1 - y0):
            at = (y0 + row) * W
            out[(y + row) * W + x:(y + row) * W + x + x1 - x0] = source[at + x0:at + x1]

    def acute(x, y, fill, border):
        dots = {(x + 2, y), (x + 1, y), (x + 1, y + 1), (x, y + 1)}
        for cx, cy in {(a + i, b + j) for a, b in dots for i in (-1, 0, 1) for j in (-1, 0, 1)} - dots:
            if not out[cy * W + cx]:
                out[cy * W + cx] = border
        for cx, cy in dots:
            out[cy * W + cx] = fill

    # Bravery -> Bravura: "Brav" fica; u de "Status", r e a do próprio "Bravery".
    clear(293, 64, 322, 84)
    copy(130, 64, 140, 80, 293, 64)
    copy(267, 64, 275, 80, 303, 64)
    copy(275, 64, 282, 80, 311, 64)
    for y in range(68, 79):
        out[y * W + 318] = 4
    # Brave -> Brav. (ponto de "Exp.")
    clear(85, 17, 95, 32)
    copy(354, 72, 359, 80, 85, 23)
    # Faith e Fa -> Fé: o "e" vem de "Brave".
    clear(59, 32, 91, 48)
    copy(85, 20, 95, 31, 59, 36)
    acute(63, 33, 1, 4)
    clear(301, 241, 312, 256)
    copy(85, 20, 95, 31, 301, 244)
    acute(305, 241, 1, 4)
    clear(323, 366, 335, 386)  # segundo "Fa", de outro estilo: o "e" vem de "Speed"
    copy(332, 392, 341, 404, 325, 372)
    acute(328, 369, 2, 5)
    for y in range(368, 386):  # contorno escuro por fora; a linha 367 aparece embaixo de "Vez" (visto no Xiaomi)
        for x in range(323, 335):
            if not out[y * W + x] and any(out[(y + j) * W + x + i] in (2, 3, 4, 5)
                                          for i in (-1, 0, 1) for j in (-1, 0, 1)):
                out[y * W + x] = 1
    clear(77, 0, 79, 14)  # resto do "b" de Job: o recorte do jogo acaba perto daqui (visto no Xiaomi)
    clear(255, 64, 256, 80)  # borda do B de Bravura: o recorte de "Livro" pega esta coluna (visto no Xiaomi)
    for text, (x0, x1, base, top, bottom) in LABELS.items():
        clear(x0, top, x1, bottom)
        x = x0
        plain = text.replace("ó", "o")
        drawings = [glyph(source, "a final" if letter == "a" and place == len(text) - 1 else letter)
                    for place, letter in enumerate(plain)]
        for letter, drawing in zip(plain, squeezed(drawings, x1 - x0) if text in SQUEEZED else drawings):
            for (gx, up), value in drawing.items():
                at = (base - up) * W + x + gx
                old = out[at]
                if value and base - up >= top:  # onde os contornos se cruzam, vale a letra
                    out[at] = min(old, value) if old and min(old, value) < 4 else max(old, value)
            x += max(gx for gx, _ in drawing)  # vizinhas dividem uma coluna de contorno
            if "ó" in text and letter == "o":
                acute(x - 5, base - 12, 1, 4)
        if x + 1 > x1:
            raise ValueError(f"{text}: {x + 1 - x0} pontos em {x1 - x0}")
    # O jogo usa a mesma primeira letra em "Funds" e "File" (visto no Xiaomi): War Funds -> Saldo
    # e File -> Slot. "lot" ocupa os 18 pontos de "ile", com um "o" mais estreito.
    clear(312, 240, 398, 255)
    clear(356, 497, 374, 509)
    narrow = {(gx - 3 * (gx > 5), up): v for (gx, up), v in glyph(source, "o").items() if gx not in (3, 4, 5)}
    # "l" e "t" 1 ponto mais baixos, para caber na altura de "ile"
    small = [{(gx, up - (up > cut)): v for (gx, up), v in glyph(source, letter).items() if up != cut}
             for letter, cut in (("l", 5), ("t", 4))]
    small[0] = {(gx, up): v if up < 11 else min(v, 1) * 4 for (gx, up), v in small[0].items() if up <= 11}
    for x, base, letters in ((350, 254, ["S"]), (361, 254, ["a", "l", "d", "o"]), (356, 508, [small[0], narrow, small[1]])):
        end = 374 if base == 508 else 398
        for drawing in (glyph(source, item) if isinstance(item, str) else item for item in letters):
            for (gx, up), value in drawing.items():
                at = (base - up) * W + x + gx
                if value and not (x + gx == end == 374):  # só o último ponto do contorno do "t" fica fora
                    if x + gx >= end:
                        raise ValueError("Saldo/Slot não cabe")
                    out[at] = min(out[at], value) if out[at] and min(out[at], value) < 4 else max(out[at], value)
            x += max(gx for gx, _ in drawing)
    acute(447, 129, 1, 4)  # Max -> Máx
    # Segundo "Speed", em letra clara com contorno escuro: a mesma palavra de cima, com as cores trocadas.
    clear(312, 388, 360, 408)
    x = 312
    for drawing in squeezed([glyph(source, letter) for letter in "Veloc."], 47):
        for (gx, up), value in drawing.items():
            at = (403 - up) * W + x + gx
            value = {0: 0, 1: 2, 2: 2, 3: 2}.get(value, 1)
            out[at] = max(out[at], value)
        x += max(gx for (gx, _), value in drawing.items() if value)
    return packed(status_labels.translate(out))
