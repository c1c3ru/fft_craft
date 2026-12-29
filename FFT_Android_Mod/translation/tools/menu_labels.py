"""Rótulos Bravery/Faith dos menus (g2d.dat, registro 138, 512x512 em 4 bits) em PT-BR.

São desenho, não texto. As letras vêm da mesma folha; só o acento de "Fé" é novo.
O resto da folha (War Funds, Mastered, nomes de estado...) fica como está.
"""
W = 512


def pixels(record):
    return [v for b in record for v in (b & 15, b >> 4)]


def packed(px):
    return bytes(a | b << 4 for a, b in zip(px[::2], px[1::2]))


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
    for y in range(367, 386):  # contorno escuro por fora
        for x in range(323, 335):
            if not out[y * W + x] and any(out[(y + j) * W + x + i] in (2, 3, 4, 5)
                                          for i in (-1, 0, 1) for j in (-1, 0, 1)):
                out[y * W + x] = 1
    return packed(out)
