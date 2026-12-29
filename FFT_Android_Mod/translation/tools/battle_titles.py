"""Objetivos do início das batalhas (g2d.dat, registros 303-373) em PT-BR.

São imagens de 512x400 em 4 bits, não texto. As letras saem das próprias imagens
originais, então a fonte é a do jogo. requireprinfv (0x1506ec) recorta x 32-496,
y 256-318 (título) e y 320-382 (objetivo); os dois ficam alinhados à direita.
"""
from PIL import Image, ImageChops

W, H, LEFT, RIGHT = 512, 400, 32, 496
TITLE, LINE = (256, 318), (320, 382)
OBJECTIVE = {
    303: "Defeat all enemies!", 304: "Defeat Elidibus!", 305: "Protect Argath!", 306: "Defeat Argath!",
    307: "Defeat Milleuda!", 308: "Defeat Wiegraf!", 309: "Protect the chocobo!", 310: "Protect Ovelia!",
    311: "Protect Mustadio!", 312: "Protect Agrias!", 313: "Defeat Cúchulainn!", 314: "Protect Orran!",
    315: "Protect Cloud!", 316: "Defeat Zalmour!", 317: "Defeat Isilud!", 318: "Defeat Wiegraf!",
    319: "Protect Rapha!", 320: "Protect Rapha!", 321: "Defeat Loffrey!", 322: "Defeat Cletienne!",
    323: "Defeat Barich!", 324: "Defeat Meliadoul!", 325: "Defeat Folmarv!", 326: "Defeat Ultima!",
    327: "Defeat Adrammelech!", 328: "Open the sluice!", 329: "Defeat Marquis Elmdore!", 330: "Defeat Hashmal!",
    331: "", 332: "Defeat Belias!", 333: "Defeat Zalera!", 334: "Defeat Dycedarg!", 335: "Defeat Zalbaag!",
    336: "Protect Reis!", 337: "Defeat Construct 7!", 338: "", 339: "Protect Ovelia!", 340: "Defeat Argath!",
    341: "Defeat Aliste!", 342: "Defeat Bremondt!", 343: "Protect Luso!", 344: "Secure the treasure!",
    345: "Defeat Teioh!", 347: "Protect Govis!", 348: "Defeat the Lucavi!", 349: "Protect the chocobos!",
    373: "Defeat the Lucavi!",
}
TRIAL = {350: "First Trial", 351: "Second Battle", 352: "Third Battle", 353: "Final Trial", 354: "First Battle",
         355: "Second Battle", 356: "Third Battle", 357: "Fourth Battle", 358: "Fifth Battle", 359: "Sixth Battle",
         360: "Seventh Battle", 361: "Eighth Battle", 362: "Ninth Battle", 372: "Final Battle"}
ENGLISH = {**{i: ("Objective", text) for i, text in OBJECTIVE.items()},
           **{i: (text, "" if i == 372 else "Defeat all enemies!") for i, text in TRIAL.items()}}
# "Fulano DESERTED", na faixa de cima; as folhas 363-371 (japonesas, sem uso) não têm a palavra.
RECORDS = tuple(i for i in range(303, 374) if not 363 <= i <= 371)
DESERTED = (186, 226, 342, 252)
WHOLE = {
    "": "", "Objective": "Objetivo", "Defeat all enemies!": "Derrote todos os inimigos!",
    "Protect the chocobo!": "Proteja o chocobo!", "Protect the chocobos!": "Proteja os chocobos!",
    "Open the sluice!": "Abra a comporta!", "Secure the treasure!": "Garanta o tesouro!",
    "Defeat the Lucavi!": "Derrote os Lucavi!", "Defeat Marquis Elmdore!": "Derrote Elmdore!",
    "First Trial": "1ª Prova", "Final Trial": "Prova Final", "Final Battle": "Batalha Final",
    **{f"{name} Battle": f"{n}ª Batalha" for n, name in enumerate(
        "First Second Third Fourth Fifth Sixth Seventh Eighth Ninth".split(), 1)},
}


def portuguese(text):
    if text in WHOLE:
        return WHOLE[text]
    verb, name = text.split(" ", 1)
    return {"Defeat": "Derrote ", "Protect": "Proteja "}[verb] + name


def image(record):
    return Image.frombytes("L", (W, H), bytes(v * 17 for b in record for v in (b & 15, b >> 4)))


def record(picture):
    pixels = [(v + 8) // 17 for v in picture.tobytes()]
    return bytes(a | b << 4 for a, b in zip(pixels[::2], pixels[1::2]))


# (registro, x inicial, x final) de cada letra; as da linha têm 27 pontos de altura, as do título, 38.
CUTS = {
    "D": (303, 105, 136), "e": (303, 329, 350), "!": (303, 487, 498), "s": (303, 464, 486), "i": (303, 432, 440),
    "m": (303, 401, 432), "a": (303, 253, 280), "t": (313, 211, 235), "d": (324, 389, 413), "P": (349, 31, 59),
    "r": (349, 59, 83), "o": (349, 389, 415), "b": (349, 415, 438), "p": (328, 198, 222), "n": (328, 245, 272),
    "u": (344, 135, 161), "G": (347, 372, 404), "A": (312, 350, 381), "g": (334, 462, 488), "c": (349, 283, 311),
}
TITLE_CUTS = {
    "O": (303, 205, 251), "b": (303, 252, 285), "j": (303, 286, 313), "e": (303, 313, 346), "v": (303, 425, 461),
    "i": (359, 173, 186), "t": (350, 299, 332), "o": (351, 165, 205), "B": (351, 293, 334), "a": (351, 333, 372),
    "l": (353, 300, 333), "h": (359, 248, 284), "F": (353, 176, 214), "n": (353, 226, 265), "r": (353, 377, 412),
}
DIGITS = {"1": (30, 42), "2": (53, 75), "3": (81, 102), "4": (106, 128), "5": (132, 154), "6": (157, 179),
          "7": (185, 207), "8": (209, 231), "9": (235, 257)}


def cut(picture, x0, x1, y0, y1, whole=False):
    """Recorta a letra e apaga as pontas das vizinhas (tudo que não toca a maior parte ligada)."""
    part = picture.crop((x0, y0, x1, y1))
    if whole:
        return part
    data, w, h = part.load(), x1 - x0, y1 - y0
    seen, best = set(), []
    for start in ((x, y) for x in range(w) for y in range(h) if data[x, y] >= 100):
        if start in seen:
            continue
        seen.add(start)
        cells, at = [start], 0
        while at < len(cells):
            cx, cy = cells[at]
            at += 1
            for near in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                if 0 <= near[0] < w and 0 <= near[1] < h and near not in seen and data[near] >= 100:
                    seen.add(near)
                    cells.append(near)
        best = max(best, cells, key=len)
    keep = {(x + i, y + j) for x, y in best for i in (-1, 0, 1) for j in (-1, 0, 1)}
    clean = Image.new("L", part.size)
    for x, y in keep:
        if 0 <= x < w and 0 <= y < h:
            clean.putpixel((x, y), data[x, y])
    return clean


def scaled(glyph, factor, base):
    """Muda o tamanho mantendo a linha de base (base = distância do topo do recorte)."""
    out = Image.new("L", (round(glyph.width * factor), glyph.height))
    small = glyph.resize((out.width, round(glyph.height * factor)), Image.LANCZOS)
    out.paste(small, (0, base - round(base * factor)))
    return out


def alphabets(pictures):
    """Letras da linha e do título, cada uma na altura inteira da sua faixa."""
    line = {c: cut(pictures[i], a, b, *LINE, whole=c == "!") for c, (i, a, b) in CUTS.items()}
    title = {c: cut(pictures[i], a, b, *TITLE) for c, (i, a, b) in TITLE_CUTS.items()}
    line_base, title_base = foot(line["D"]), foot(title["B"])
    line["j"] = shifted(scaled(title["j"], 22 / 31, title_base), line_base - title_base)
    title["P"] = shifted(scaled(line["P"], 38 / 27, line_base), title_base - line_base)
    for c, (a, b) in DIGITS.items():
        digit = cut(pictures[303], a, b, 100, 146)
        base = foot(digit)
        band = Image.new("L", (digit.width, TITLE[1] - TITLE[0]))
        band.paste(digit, (0, title_base - base))
        title[c] = scaled(band, 38 / 35, title_base)
    small = scaled(title["a"], .55, title_base)
    title["ª"] = shifted(small, head(title["B"]) - head(small))
    return line, title


def ink(glyph):
    return glyph.point(lambda v: 255 if v >= 100 else 0).getbbox()


def head(glyph):
    return ink(glyph)[1]


def foot(glyph):
    return ink(glyph)[3]


def shifted(glyph, dy):
    out = Image.new("L", glyph.size)
    out.paste(glyph, (0, dy))
    return out


def edge(glyph, right):
    """Última (ou primeira) coluna com tinta em cada altura, folgada em 1 ponto."""
    w, h = glyph.size
    data = glyph.load()
    rows = [[x for x in range(w) if data[x, y] >= 60] for y in range(h)]
    ends = [(max(r) if right else min(r)) if r else None for r in rows]
    pick = max if right else min
    return [pick((e for e in ends[max(y - 1, 0):y + 2] if e is not None), default=None) for y in range(h)]


def compose(pieces, space):
    """Junta letras e blocos; None é espaço. As letras quase se tocam, como nas originais."""
    height = next(p for p in pieces if p).height
    out, pen, gap = Image.new("L", (900, height)), 0, None
    previous = None
    for piece in pieces:
        if piece is None:
            gap = space
            continue
        piece = piece.crop((piece.getbbox()[0], 0, piece.getbbox()[2], height))
        if previous is None:
            x = 0
        elif gap:
            x = pen + gap
        else:
            a, b = edge(previous[0], True), edge(piece, False)
            near = [previous[1] + p - q for p, q in zip(a, b) if p is not None and q is not None]
            x = max(max(near, default=pen) + 2, pen - 6)
        layer = Image.new("L", out.size)
        layer.paste(piece, (x, 0))
        out = ImageChops.lighter(out, layer)
        previous, pen, gap = (piece, x), x + piece.width, None
    return out.crop((0, 0, pen, height))


def name_block(picture, verb_width):
    """O nome no fim da linha original, com o "!"."""
    band = picture.crop((0, LINE[0], W, LINE[1]))
    columns = [x for x in range(W) if band.crop((x, 0, x + 1, band.height)).getextrema()[1] >= 60]
    start = next(x for x, before in zip(columns[1:], columns)
                 if x - columns[0] >= verb_width and x - before > 2)
    return band.crop((start - 1, 0, W, band.height))


# x do nome quando a linha inglesa tem palavra no meio ou o nome cola no verbo.
BLOCKS = {"Proteja o chocobo!": 301, "Proteja os chocobos!": 283, "Derrote os Lucavi!": 353,
          "Derrote Elmdore!": 328, "Derrote Wiegraf!": 322}


def draw(picture, english, line, title):
    head_text, text = english
    out = picture.copy()
    if portuguese(head_text) != head_text:
        words_ = [None if c == " " else title[c] for c in portuguese(head_text)]
        place(out, compose(words_, 14), TITLE)
    if text:
        wanted = portuguese(text)
        verb, name = text.split(" ", 1)
        if wanted in BLOCKS:
            start = BLOCKS[wanted]
            tail = picture.crop((start, LINE[0], W, LINE[1]))
            wanted = wanted.rsplit(" ", 1)[0] + " "
        elif text in WHOLE:
            tail = None
        else:
            tail = name_block(picture, {"Defeat": 138, "Protect": 162}[verb])
            wanted = wanted[:-len(name)]
        pieces = [None if c == " " else line[c] for c in wanted]
        place(out, compose(pieces + ([tail] if tail else []), 9), LINE)
    return out


def place(out, picture, band):
    room = RIGHT + 1 - LEFT
    if picture.width > room / .85:
        raise ValueError(f"linha com {picture.width} pontos")
    if picture.width > room:  # estreita só na horizontal, até 15%
        picture = picture.resize((room, picture.height), Image.LANCZOS)
    out.paste(0, (0, band[0], W, band[1]))
    out.paste(picture, (RIGHT + 1 - picture.width, band[0]))


def deserted(picture, line):
    """DESERTED -> DESERTOU: "DESERT" fica; o O e o U são os da linha do objetivo, menores."""
    x0, y0, x1, y1 = DESERTED
    out, pen, top, bottom = picture.copy(), 300, 230, 249
    out.paste(0, (pen, y0, x1, y1))
    for letter in (line["o"], line["u"]):
        letter = letter.crop(letter.getbbox()).resize((20, bottom - top), Image.LANCZOS)
        out.paste(letter, (pen, top))
        pen += 20
    return out


def translate(records):
    """records: {índice: 102400 bytes originais} -> {índice: bytes em PT-BR}."""
    pictures = {i: image(records[i]) for i in RECORDS}
    line, title = alphabets(pictures)
    return {i: record(deserted(draw(pictures[i], ENGLISH[i], line, title) if i in ENGLISH else pictures[i], line))
            for i in RECORDS}
