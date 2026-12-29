"""Nomes de estado e avisos da batalha em PT-BR: resto da folha 138 do g2d.dat.

O jogo recorta cada palavra por uma tabela; a palavra nova
começa no mesmo ponto e nunca passa do fim da original. As letras são recortes da própria
folha: duas famílias, a fina (estados) e a serifada (rótulos). "Oil" e "KO" têm 20 e 22
pontos: "Óleo" e "Caiu" usam letras estreitas, desenhadas aqui. A tabela de recortes fica em 0x374694 na
libgl2jni.so (x, y, largura e altura pela metade); os recortes dela conferem com as áreas abaixo.
"""
W = 512
CELL, BASE = 18, 13  # altura do recorte e linha da última tinta das letras sem perna

# letra: (x inicial da tinta, x final, última linha de tinta)
THIN = {
    "P": (1, 10, 177), "o": (11, 19, 177), "n": (43, 51, 177), "T": (56, 66, 177), "r": (67, 74, 177),
    "a": (75, 83, 177), "i": (84, 87, 177), "t": (88, 94, 177), "B": (118, 126, 177), "l": (127, 130, 177),
    "d": (143, 150, 177), "C": (155, 164, 177), "u": (190, 197, 177), "s": (198, 206, 177), "e": (207, 215, 177),
    "V": (217, 226, 177), "m": (235, 247, 177), "p": (248, 256, 177), "S": (1, 9, 193), "F": (121, 128, 193),
    "A": (160, 169, 193), "I": (107, 111, 209), "z": (168, 175, 209), "v": (200, 207, 209), "D": (316, 324, 222),
    "R": (153, 162, 225), "g": (171, 178, 225), "M": (378, 387, 157), "c": (452, 460, 157), "f": (183, 189, 177), "b": (146, 153, 209),
}
# original: (x inicial e final com o contorno, linha de cima e de baixo da área, última linha de tinta), novo
STATES = {
    "Poison": ((0, 52, 164, 181, 177), "Veneno"), "Traitor": ((55, 113, 164, 181, 177), "Traidor"),
    "Blind": ((117, 151, 164, 181, 177), "Cego"), "Confuse": ((154, 216, 164, 181, 177), "Confuso"),
    "Vampire": ((216, 278, 164, 181, 177), "Vampiro"), "Shell": ((0, 35, 181, 195, 193), "Barr."),
    "Haste": ((36, 79, 181, 195, 193), "Veloz"), "Slow": ((81, 117, 181, 195, 193), "Lento"),
    "Faith": ((120, 157, 181, 195, 193), "Fé"), "Atheist": ((159, 214, 181, 195, 193), "Ateu"),
    "Reraise": ((0, 55, 196, 212, 209), "Reergue"), "Charm": ((56, 103, 196, 212, 209), "Encant."),
    "Immobilize": ((106, 184, 196, 212, 209), "Imóvel"), "Invisible": ((186, 246, 196, 212, 209), "Invisível"),
    "Stone": ((291, 335, 169, 186, 182), "Pedra"), "Death": ((338, 382, 169, 186, 182), "Morte"),
    "Berserk": ((248, 307, 188, 207, 201), "Fúria"), "Sleep": ((308, 348, 188, 207, 201), "Sono"),
    "Reflect": ((349, 403, 188, 203, 201), "Reflete"), "Undead": ((256, 308, 209, 224, 221), "M.Vivo"),
    "Dual Wield": ((315, 387, 209, 224, 221), "Dupla"), "Stop": ((116, 151, 213, 231, 225), "Parar"),
    "Regen": ((152, 195, 213, 231, 225), "Regen."), "Caught": ((196, 247, 213, 231, 225), "Pego"),
    "Stolen": ((1, 49, 219, 236, 231), "Roubo"), "Rent": ((79, 113, 219, 236, 233), "Roto"),
    "Doom": ((249, 292, 224, 240, 237), "Ruína"), "Toad": ((391, 428, 203, 220, 215), "Sapo"),
    "Disable": ((392, 446, 222, 238, 235), "Incapaz"), "Quick": ((456, 496, 222, 238, 235), "Agora"),
    "Float": ((92, 131, 240, 256, 253), "Flutua"), "Protect": ((136, 197, 240, 256, 253), "Protege"),
    "Missed": ((377, 426, 144, 160, 157), "Errou"), "Blocked": ((428, 486, 144, 160, 157), "Aparou"),
    "Silence": ((441, 495, 466, 482, 479), "Silêncio"), "Target": ((68, 117, 440, 458, 450), "Alvo"),
    "Depth": ((0, 42, 436, 455, 449), "Prof."),
}
SMALL = {
    "Óleo": ((300, 320, 224, 240, 237), {
        "Ó": "...22 ..22. ..... .222. 22.22 2...2 2...2 2...2 2...2 2...2 2...2 22.22 .222.",
        "l": "22 22 22 22 22 22 22 22 22 22 22 22", "e": ".22. 2..2 2..2 2222 2... 2... 2..2 .22.",
        "o": ".22. 2..2 2..2 2..2 2..2 2..2 2..2 .22."}),
    "Caiu": ((364, 386, 224, 240, 237), {
        "C": ".222. 22.22 2...2 2.... 2.... 2.... 2.... 2.... 2.... 2...2 22.22 .222.",
        "a": ".222. 2...2 ....2 .2222 2...2 2...2 2..22 .22.2", "i": "22 22 .. .. 22 22 22 22 22 22 22 22",
        "u": "2...2 2...2 2...2 2...2 2...2 2...2 2..22 .22.2"}),
}
ACCENTS = {"é": "e", "ó": "o", "í": "i", "ú": "u"}


def ink(value):
    return 2 <= value <= 8


def thin_letters(px):
    letters = {}
    for letter, (x0, x1, base) in THIN.items():
        letters[letter] = {(x - x0, y): px[(base - BASE + y) * W + x] for x in range(x0, x1) for y in range(CELL)
                           if ink(px[(base - BASE + y) * W + x])
                           and (letter in "pg" or y <= BASE) and (letter not in "zv" or y > BASE - 8)}
    top = min(y for _, y in letters["F"])
    bar = {(x, BASE - (y - top)): v for (x, y), v in letters["F"].items() if y < top + 2}
    letters["E"] = {**letters["F"], **bar}
    letters["L"] = {**{(x, y): v for (x, y), v in letters["F"].items() if x < 4 and y > top + 1}, **bar}
    letters["L"].update({(x, y): v for (x, y), v in letters["F"].items() if x < 4})
    letters["."] = {(x, BASE - y): 2 for x in range(2) for y in range(2)}
    for letter, plain in ACCENTS.items():
        body = {p: v for p, v in letters[plain].items() if plain != "i" or p[1] > BASE - 8}
        high = min(y for _, y in body)
        middle = max(x for x, _ in body) // 2
        body.update({(middle + 2, high - 4): 2, (middle + 1, high - 3): 2, (middle + 2, high - 3): 2,
                     (middle, high - 2): 2, (middle + 1, high - 2): 2})
        letters[letter] = body
    letters["ê"] = dict(letters["e"])
    high, middle = min(y for _, y in letters["e"]), max(x for x, _ in letters["e"]) // 2
    letters["ê"].update({(middle + dx, high + dy): 2 for dx, dy in ((0, -4), (1, -4), (-1, -3), (2, -3))})
    return letters


def compose(text, letters):
    """{(x, y): cor} com o contorno; as letras ficam a um ponto umas das outras."""
    word, pen = {}, 1
    for letter in text:
        word.update({(x + pen, y): v for (x, y), v in letters[letter].items()})
        pen += max(x for x, _ in letters[letter]) + 2
    edge = {(x + i, y + j): 1 for x, y in word for i in (-1, 0, 1) for j in (-1, 0, 1)}
    return {**edge, **word}


def fitted(text, letters, room):
    """Se faltar espaço, tira colunas do meio das letras largas (no máximo duas de cada)."""
    letters, narrowed = dict(letters), {}
    while max(x for x, _ in compose(text, letters)) + 1 > room:
        size = {c: max(x for x, _ in letters[c]) + 1 for c in text if narrowed.get(c, 0) < 2}
        letter = max(size, key=lambda c: (size[c] - narrowed.get(c, 0), text.count(c)), default=None)
        if letter is None or size[letter] < 6:
            raise ValueError(f"{text!r} não cabe em {room} pontos")
        middle = size[letter] // 2
        letters[letter] = {(x - (x > middle), y): v for (x, y), v in letters[letter].items() if x != middle}
        narrowed[letter] = narrowed.get(letter, 0) + 1
    return compose(text, letters)


def translate(px):
    """Troca as palavras na lista de pontos da folha (512 por linha)."""
    letters = thin_letters(px)
    source = list(px)
    for old, ((x0, x1, y0, y1, base), text) in STATES.items():
        paint(px, source, fitted(text, letters, x1 - x0), (x0, x1, y0, y1, base))
    for text, (area, drawn) in SMALL.items():
        small = {}
        for letter, rows in drawn.items():
            rows = rows.split()
            small[letter] = {(x, BASE - len(rows) + 1 + y): int(c) for y, row in enumerate(rows)
                             for x, c in enumerate(row) if c != "."}
        word = compose(text, small)
        if max(x for x, _ in word) >= area[1] - area[0]:
            raise ValueError(f"{text!r} não cabe")
        paint(px, source, word, area)
    return px


def paint(px, source, word, area):
    x0, x1, y0, y1, base = area
    for y in range(y0, y1):
        for x in range(x0, x1):
            if source[y * W + x] <= 8:
                px[y * W + x] = 0
    for (x, y), value in word.items():
        row = base - BASE + y
        if y0 <= row < y1:
            px[row * W + x0 + x] = value
