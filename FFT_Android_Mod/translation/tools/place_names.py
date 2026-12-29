"""Nomes de lugares em PT-BR: o do mapa-múndi e os cartões das cenas e batalhas.

Mapa: o registro 142 do g2d.dat é uma folha de palavras (512x512, 4 bits) e a
libgl2jni.so tem, para cada lugar, a lista de recortes que monta o nome. A folha
nova guarda os números onde estavam, traduz os signos da data, copia os nomes próprios e troca o
resto pelas palavras em português; as listas novas põem as palavras na nossa ordem. As
duas coisas só servem juntas, então vão ambas no APK (native/jni/dat_places.c).

Cartões: registros 176-302, imagens de 512x80 em 32 bits, gravadas no OBB.

As letras saem da própria folha 142. Depois de mudar algum nome:

    python place_names.py        (precisa do OBB original; refaz native/jni/places)
"""
import struct
import sys
import zlib
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "native/jni/places"
ELF = ROOT / "src/lib/armeabi/libgl2jni.so"
SHEET, SIDE = 142, 512
CELL, BASE = 28, 20  # altura de um recorte e linha de base dentro dele, em pontos

# Quadros 67-110 da tabela da libgl2jni.so, na ordem.
FIRST_FRAME = 67
MAP = [
    "Cidade Real de Lesalia", "Castelo de Riovanes", "Castelo de Eagrose", "Castelo de Lionel",
    "Castelo de Limberry", "Castelo de Zeltennia", "Cidade Mágica de Gariland", "Cidade Murada de Yardrow",
    "Cidade Mineira de Gollund", "Cidade Mercante de Dorter", "Cidade Fortificada de Zaland",
    "Cidade Mecânica de Goug", "Cidade Portuária de Warjilis", "Cidade Livre de Bervenia",
    "Cidade Comercial de Sal Ghidos", "Fortaleza de Ziekden", "Mullonde", "Covil dos Bandidos",
    "Mosteiro de Orbonne", "Forca de Golgollada", "Necrópole de Mullonde", "Forte Besselat",
    "Abismo de Midlight", "Templo de Nelveska", "Planície de Mandalia", "Planícies de Fovoham",
    "Mata de Siedge", "Monte Bervenia", "Deserto de Zeklaus", "Planalto Lenaliano",
    "Pântanos de Tchigolith", "Bosque de Yugue", "Bosque de Araguay", "Colinas de Grogh",
    "Deserto de Beddha", "Quedas de Zeirchele", "Pântano de Dorvauldar", "Rochedo de Balias",
    "Desfiladeiro de Dugeura", "Vale de Balias", "Riacho Finnath", "Lago Poescas", "Monte Germinas",
    "Abismo de Midlight",
]
# Só os cartões que mudam: nomes próprios sozinhos (Gariland, Dorter...) e os vazios ficam.
CARDS = {
    176: "Portão do Castelo de Eagrose", 177: "Portão dos Fundos do Castelo de Lesalia",
    178: "Nave da Catedral de Mullonde", 179: "Gabinete do Castelo de Lesalia",
    180: "Telhado do Castelo de Riovanes", 181: "Portão do Castelo de Riovanes",
    182: "Torreão do Castelo de Riovanes", 183: "Castelo de Riovanes", 184: "Cidadela do Castelo de Eagrose",
    185: "Torreão do Castelo de Eagrose", 186: "Aposentos do Castelo de Eagrose",
    187: "Portão do Castelo de Lionel", 188: "Oratório do Castelo de Lionel", 189: "Salão do Castelo de Lionel",
    190: "Portão do Castelo de Limberry", 191: "Torreão do Castelo de Limberry",
    192: "Cripta do Castelo de Limberry", 193: "Salão do Castelo de Limberry",
    194: "Portão do Castelo de Limberry", 195: "Torreão do Castelo de Zeltennia", 196: "Castelo de Zeltennia",
    198: "Mansão Beoulve", 199: "Academia Militar Real de Gariland", 200: "Arsenal de Yardrow",
    203: "Cume da Mina de Gollund", 204: "Encosta da Mina de Gollund", 205: "Fundo da Mina de Gollund",
    207: "Becos de Dorter", 208: "Enfermaria dos Becos", 209: "Refúgio do Rato da Areia", 211: "Igreja Afastada",
    212: "Ruínas nos Arredores de Zaland", 214: "Poço da Mina de Gollund", 215: "Subúrbio de Goug",
    216: "Residência Bunansa", 218: "Porto de Warjilis", 220: "Castelo de Zeltennia\nRuínas da Capela",
    221: "Túmulo de Barbaneth Beoulve", 223: "Becos de Sal Ghidos", 224: "Fortaleza de Ziekden",
    225: "Catedral de Mullonde", 226: "Catedral de Mullonde", 227: "Santuário da Catedral de Mullonde",
    228: "Portão da Necrópole", 229: "Santuário Perdido", 230: "Cemitério de Aeronaves",
    231: "Mosteiro de Orbonne", 232: "Criptas do Mosteiro\nPrimeiro Nível",
    233: "Criptas do Mosteiro\nSegundo Nível", 234: "Criptas do Mosteiro\nTerceiro Nível",
    235: "Criptas do Mosteiro\nQuarto Nível", 236: "Criptas do Mosteiro\nQuinto Nível",
    237: "Mosteiro de Orbonne", 238: "Forca de Golgollada", 239: "Comporta do Forte Besselat",
    240: "Celeiro do Forte Besselat", 241: "Forte Besselat\nMuralha Sul", 242: "Forte Besselat\nMuralha Norte",
    243: "Forte Besselat", 244: "Necrópole de Mullonde", 245: "Templo de Nelveska",
    246: "Pântano de Dorvauldar", 247: "Planícies de Fovoham", 248: "Interior do Moinho", 249: "Mata de Siedge",
    250: "Monte Bervenia", 251: "Deserto de Zeklaus", 252: "Planalto Lenaliano", 253: "Pântanos de Tchigolith",
    254: "Bosque de Yugue", 255: "Bosque de Araguay", 256: "Colinas de Grogh", 257: "Deserto de Beddha",
    258: "Quedas de Zeirchele", 259: "Rochedo de Balias", 260: "Planície de Mandalia",
    261: "Desfiladeiro de Dugeura", 262: "Vale de Balias", 263: "Riacho Finnath", 264: "Lago Poescas",
    265: "Monte Germinas", 266: "Covil dos Bandidos", 267: "Eagrose - Mansão Beoulve",
    268: "Cabana em Ruínas - Madeira", 269: "Cabana em Ruínas - Pedra", 270: "Igreja", 271: "Taverna",
    272: "Dentro do Portão de Lesalia", 273: "Fora do Portão de Lesalia", 274: "Rua Principal de Lesalia",
    275: "Cemitério", 276: "Tutorial 1", 277: "Tutorial 2", 278: "Moinho das Planícies",
    279: "Mansão Beoulve\nNos últimos dias da Guerra dos Cinquenta Anos...", 280: "Escadaria",
    281: "Cavidade", 282: "Fenda", 283: "Caracol", 284: "Travessia", 285: "Catacumbas", 286: "Masmorra",
    287: "Paliçada", 288: "Interstício", 289: "Término", 290: "Torre de Vigia Abandonada",
    301: "Portão dos Fundos do Castelo de Zeltennia", 302: "Castelo de Limberry\nPátio Interno",
}
CARD_SIZE, CARD_HEAD, CARD_BYTES = (512, 80), 18, 163884
CARD_BASES = {1: (31,), 2: (36, 67)}
CARD_ROOM = 480

# letra: (linha de base na folha, x inicial, x final)
CUTS = {
    "A": (322, 340, 361), "B": (410, 203, 218), "C": (20, 50, 71), "D": (172, 104, 124), "E": (50, 2, 15),
    "F": (142, 68, 80), "G": (80, 2, 22), "I": (230, 215, 220), "L": (50, 88, 101), "M": (80, 278, 305),
    "N": (230, 180, 201), "O": (172, 156, 177), "P": (260, 110, 125), "R": (20, 358, 375), "S": (260, 379, 392),
    "T": (410, 271, 290), "V": (472, 43, 63), "W": (170, 376, 401), "Y": (80, 181, 198), "Z": (50, 255, 274),
    "a": (20, 256, 268), "b": (472, 135, 146), "c": (350, 474, 484),
    "d": (230, 411, 423), "e": (20, 33, 43), "f": (20, 119, 127), "g": (142, 47, 60), "h": (230, 392, 404),
    "i": (20, 72, 77), "j": (170, 421, 426), "k": (50, 432, 444), "l": (20, 190, 195), "m": (350, 371, 390), "n": (50, 120, 132),
    "o": (20, 107, 118), "p": (230, 161, 172), "q": (504, 143, 154), "r": (80, 211, 219), "s": (202, 196, 206),
    "t": (202, 249, 258), "u": (142, 36, 47), "v": (230, 220, 232), "w": (80, 252, 270), "y": (20, 243, 256),
    "1": (502, 338, 345), "2": (502, 353, 364),
}
ACCENTED = {"á": "a´", "é": "e´", "í": "i´", "ó": "o´", "ú": "u´", "â": "a^", "ê": "e^", "ã": "a~", "õ": "o~",
            "ç": "c,"}


def sheet_image(data):
    return Image.frombytes("L", (SIDE, SIDE), bytes(v * 17 for b in data for v in (b & 15, b >> 4)))


def sheet_bytes(picture):
    pixels = [v // 17 for v in picture.tobytes()]
    return bytes(a | b << 4 for a, b in zip(pixels[::2], pixels[1::2]))


def without_glow(picture):
    return picture.point(lambda v: 0 if v <= 34 else v)


def with_glow(picture):
    """O halo quase preto que as palavras da folha têm em volta."""
    halo = picture.point(lambda v: 17 if v >= 100 else 0).filter(ImageFilter.MaxFilter(5))
    return ImageChops.lighter(picture, halo)


def without_leftovers(glyph, letter):
    """Apaga pontas das letras vizinhas: fica só a maior parte ligada (e o pingo do i e do j)."""
    data, parts, seen = glyph.load(), [], set()
    for start in ((x, y) for x in range(glyph.width) for y in range(CELL) if data[x, y]):
        if start in seen:
            continue
        seen.add(start)
        part = [start]
        for x, y in part:
            for near in ((x + i, y + j) for i in (-1, 0, 1) for j in (-1, 0, 1)):
                if 0 <= near[0] < glyph.width and 0 <= near[1] < CELL and near not in seen and data[near]:
                    seen.add(near)
                    part.append(near)
        parts.append(part)
    parts.sort(key=len, reverse=True)
    clean = Image.new("L", glyph.size)
    for x, y in sum(parts[:2 if letter in "ij" else 1], []):
        clean.putpixel((x, y), data[x, y])
    return clean


def stroke(size, points, width):
    big = Image.new("L", (size[0] * 8, size[1] * 8))
    ImageDraw.Draw(big).line([(x * 8, y * 8) for x, y in points], 255, round(width * 8), "curve")
    return big.resize(size, Image.LANCZOS)


def accent(glyph, mark):
    out = Image.new("L", (max(glyph.width, 11), CELL))
    left = (out.width - glyph.width) // 2
    out.paste(glyph, (left, 0))
    box = glyph.crop((0, BASE - 11, glyph.width, BASE)).getbbox()
    middle = left + (box[0] + box[2]) / 2
    if mark == ",":
        lines, width = [(middle, BASE - 1), (middle + 1.5, BASE + 2), (middle - 1.5, BASE + 4.5)], 1.6
    else:
        if glyph.width <= 6:  # i: o acento fica no lugar do pingo
            out.paste(0, (0, 0, out.width, BASE - 12))
        shape = {"´": [(-1.5, 6), (2.5, 2)], "^": [(-3.5, 6), (0, 2.5), (3.5, 6)],
                 "~": [(-4, 5.5), (-2, 3.8), (1.5, 5.4), (4, 3.6)]}[mark]
        lines, width = [(middle + x, y) for x, y in shape], 1.9 if mark == "´" else 1.7
    out = ImageChops.lighter(out, stroke(out.size, lines, width))
    return out.crop((out.getbbox()[0], 0, out.getbbox()[2], CELL))


def alphabet(sheet):
    sheet, letters = without_glow(sheet), {}
    for letter, (base, x0, x1) in CUTS.items():
        glyph = Image.new("L", (x1 - x0, CELL))
        glyph.paste(sheet.crop((x0, max(base - BASE, 0), x1, base - BASE + CELL)), (0, max(BASE - base, 0)))
        glyph = without_leftovers(glyph, letter)
        letters[letter] = glyph.crop((glyph.getbbox()[0], 0, glyph.getbbox()[2], CELL))
    for letter, (plain, mark) in ACCENTED.items():
        letters[letter] = accent(letters[plain], mark)
    capital = letters["Z"].crop((0, 0, letters["Z"].width, BASE))  # não há z minúsculo na folha
    small = capital.crop(capital.getbbox()).resize((11, 11), Image.LANCZOS)
    letters["z"] = Image.new("L", (11, CELL))
    letters["z"].paste(small.point(lambda v: min(255, v * 3 // 2)), (0, BASE - 11))
    tail = stroke((26, CELL), [(11, BASE - 2), (17, BASE + 1), (24, BASE + 2.5)], 2)
    tail.paste(ImageChops.lighter(tail.crop((0, 0, letters["O"].width, CELL)), letters["O"]), (0, 0))
    letters["Q"] = tail.crop((0, 0, tail.getbbox()[2], CELL))
    letters["."] = stroke((4, CELL), [(.6, BASE - 1.5), (3.4, BASE - 1.5)], 2.8)
    letters["x"] = ImageChops.lighter(  # nem x: um traço grosso e um fino, como no resto da letra
        stroke((12, CELL), [(1.5, BASE - 10), (9.8, BASE - .8)], 2.3),
        stroke((12, CELL), [(9.6, BASE - 10), (1.2, BASE - .8)], 1.3))
    letters["-"] = stroke((8, CELL), [(1, BASE - 6), (7, BASE - 6)], 1.8)
    return letters


def edges(glyph, right):
    data, found = glyph.load(), []
    for y in range(CELL):
        ink = [x for x in range(glyph.width) if data[x, y] >= 80]
        found.append((max(ink) if right else min(ink)) if ink else None)
    pick = max if right else min
    return [pick((e for e in found[max(y - 1, 0):y + 2] if e is not None), default=None) for y in range(CELL)]


def word(text, letters):
    out, previous, at = Image.new("L", (400, CELL)), None, 0
    for letter in text:
        glyph = letters[letter]
        x = 0
        if previous is not None:
            old = letters[previous]
            near = [at + a - b for a, b in zip(edges(old, True), edges(glyph, False)) if None not in (a, b)]
            x = max(max(near, default=at + old.width) + 2, at + old.width - 4)
        layer = Image.new("L", out.size)
        layer.paste(glyph, (x, 0))
        out, previous, at = ImageChops.lighter(out, layer), letter, x
    return out.crop((0, 0, out.getbbox()[2], CELL))


def phrase(text, letters, space=7):
    words = [word(w, letters) for w in text.split(" ")]
    out, at = Image.new("L", (sum(w.width + space for w in words) - space, CELL)), 0
    for piece in words:
        out.paste(piece, (at, 0))
        at += piece.width + space
    return out


# ---------------------------------------------------------------- cartões

def card_image(data):
    raw = data[CARD_HEAD:CARD_HEAD + CARD_SIZE[0] * CARD_SIZE[1] * 4]
    return Image.frombytes("RGBA", CARD_SIZE, raw, "raw", "BGRA").transpose(Image.FLIP_TOP_BOTTOM).convert("L")


def card(data, text, letters):
    if len(data) != CARD_BYTES or data[2] != 2 or data[12:18] != struct.pack("<HHBB", *CARD_SIZE, 32, 8):
        raise ValueError("cartão em formato inesperado")
    grey, lines = Image.new("L", CARD_SIZE), text.split("\n")
    for line, base in zip(lines, CARD_BASES[len(lines)]):
        picture = phrase(line, letters)
        if picture.width > CARD_ROOM / .85:
            raise ValueError(f"cartão largo demais: {line!r}, {picture.width} pontos")
        if picture.width > CARD_ROOM:
            picture = picture.resize((CARD_ROOM, CELL), Image.LANCZOS)
        grey.paste(picture, ((CARD_SIZE[0] - picture.width) // 2, base - BASE))
    # 8 tons (o original tem 16): sem isso, os nomes longos não cabem no espaço do OBB.
    grey = grey.point(lambda v: round(round(v / 255 * 7) * 255 / 7)).transpose(Image.FLIP_TOP_BOTTOM)
    pixels = Image.merge("RGBA", (grey, grey, grey, Image.new("L", CARD_SIZE, 255))).tobytes()
    return data[:CARD_HEAD] + pixels + data[CARD_HEAD + len(pixels):]


def cards(records, sheet):
    """records: {índice: bytes originais}; sheet: registro 142 original."""
    letters = alphabet(sheet_image(sheet))
    return {i: card(records[i], text, letters) for i, text in CARDS.items()}


# ---------------------------------------------------------------- mapa

FRAMES, DATA_DELTA = 0x3DDB78, 0x1000
PAGE, CLUT, SHADOW = 0x01000180, 0x01E60000, 0x6000
# Nomes próprios copiados da folha original: (quadro, número do recorte sem sombra).
KEPT = {"Lesalia": (67, 4), "Riovanes": (68, 0), "Eagrose": (69, 0), "Lionel": (70, 0), "Limberry": (71, 0),
        "Zeltennia": (72, 0), "Gariland": (73, 4), "Yardrow": (74, 4), "Gollund": (75, 4), "Dorter": (76, 4),
        "Zaland": (77, 4), "Goug": (78, 4), "Warjilis": (79, 4), "Bervenia": (80, 4), "Sal": (81, 4),
        "Ghidos": (81, 5), "Ziekden": (82, 0), "Mullonde": (83, 0), "Orbonne": (85, 0), "Golgollada": (86, 0),
        "Besselat": (88, 1), "Nelveska": (90, 0), "Mandalia": (91, 0), "Fovoham": (92, 0), "Siedge": (93, 1),
        "Zeklaus": (95, 0), "Tchigolith": (97, 0), "Araguay": (99, 0), "Grogh": (100, 0), "Beddha": (101, 0),
        "Zeirchele": (102, 0), "Dorvauldar": (103, 0), "Balias": (104, 0), "Dugeura": (105, 0),
        "Finnath": (107, 0), "Poescas": (108, 1), "Germinas": (109, 1)}
# Signos da data (quadros 44-55); "Aries" e "Libra" ficam como estão.
SIGNS = {45: "Touro", 46: "Gêmeos", 47: "Câncer", 48: "Leão", 49: "Virgem", 51: "Escorpião", 52: "Sagitário",
         53: "Capricórnio", 54: "Aquário", 55: "Peixes"}
SIGN_DROP = 1  # a base dos números ao lado fica 2 pontos abaixo da base dos nomes
OTHERS = (44, 50, *range(56, 67))  # dois signos, números e a barra da data: não mudam


def frame(elf, number):
    """(endereço, [(x, y, largura, altura, u, v, sombra?)]) de um quadro da libgl2jni.so."""
    read = lambda address, count: struct.unpack_from(f"<{count}I", elf, address - DATA_DELTA)
    address = read(FRAMES + 4 * number, 1)[0]
    count, page, clut = read(address, 3)
    if (page, clut) != (PAGE, CLUT) or not 2 <= count <= 12:
        raise ValueError(f"quadro {number} inesperado")
    pieces = []
    for a, b in struct.iter_unpack("<2I", elf[address - DATA_DELTA + 12:address - DATA_DELTA + 12 + 8 * count]):
        pieces.append(((a & 255) - 128, (a >> 8 & 255) - 128, b >> 8 & 255, b & 255, b >> 24, b >> 16 & 255,
                       a >> 16 == SHADOW))
    return address, pieces


def pack(pieces):
    data = struct.pack("<3I", len(pieces), PAGE, CLUT)
    for x, y, w, h, u, v, shadow in pieces:
        if not (-128 <= x <= 127 and -128 <= y <= 127):
            raise ValueError("nome largo demais")
        data += struct.pack("<2I", x + 128 | y + 128 << 8 | (SHADOW if shadow else 0) << 16,
                            h | w << 8 | v << 16 | u << 24)
    return data


def build_sheet(old, elf):
    """Folha nova e o lugar de cada palavra: {palavra: (u, v, largura)}, em unidades de 2 pontos."""
    letters, pieces = alphabet(old), {}
    for name, (number, index) in KEPT.items():
        _, _, w, h, u, v, _ = [p for p in frame(elf, number)[1] if not p[6]][index]
        pieces[name] = old.crop((2 * u, 2 * v, 2 * (u + w), 2 * v + CELL))
    for text in sorted({w for name in MAP for w in name.split(" ")} - pieces.keys() | set(SIGNS.values())):
        ink = word(text, letters)
        cell = Image.new("L", ((ink.width + 5) // 2 * 2, CELL))
        cell.paste(ink, (2, 0))
        pieces[text] = with_glow(cell)
    new, places = Image.new("L", old.size), {}
    taken = {(u, v, w, h) for n in OTHERS for _, _, w, h, u, v, _ in frame(elf, n)[1]}
    for u, v, w, h in taken:
        box = (2 * u, 2 * v, min(2 * (u + w), SIDE), min(2 * (v + h), SIDE))
        new.paste(old.crop(box), box[:2])
    for text, piece in sorted(pieces.items(), key=lambda item: (-item[1].width, item[0])):
        width = piece.width // 2
        spots = ((u, v) for v in range(0, 256 - 14, 14) for u in range(256 - width)
                 if all(u > a + w or a > u + width or v >= b + h or b >= v + 14 for a, b, w, h in taken))
        spot = next(spots, None)
        if spot is None:
            raise ValueError(f"a folha não tem espaço para {text!r}")
        places[text] = (*spot, width)
        new.paste(piece, (2 * spot[0], 2 * spot[1]))
        taken.add((*spot, width, 14))
    return new, places


def layout(text, sheet, places, space=7):
    """Recortes que montam o nome, centralizados em x = 0, com a sombra das originais."""
    pieces, pen = [], 0
    for name in text.split(" "):
        u, v, w = places[name]
        ink = without_glow(sheet.crop((2 * u, 2 * v, 2 * (u + w), 2 * v + CELL))).getbbox()
        x = (pen - ink[0] + 1) // 2
        pieces.append((x, u, v, w))
        pen = 2 * x + ink[2] + space
    middle = (pen - space) // 4
    return [(x - middle + d, d, w, 14, u, v, bool(d)) for d in (2, 0) for x, u, v, w in pieces]


def map_files(old_data, elf):
    old = sheet_image(old_data)
    sheet, places = build_sheet(old, elf)
    words, table = [], []
    for number, text in [*SIGNS.items(), *enumerate(MAP, FIRST_FRAME)]:
        table.append((number, frame(elf, number)[0], len(words), text))
        if number in SIGNS:  # começa em x = 0, depois do dia
            u, v, w = places[text]
            data = pack([(d, d + SIGN_DROP, w, 14, u, v, bool(d)) for d in (2, 0)])
        else:
            data = pack(layout(text, sheet, places))
        words += struct.unpack(f"<{len(data) // 4}I", data)
    code = ["/* Gerado por translation/tools/place_names.py; não edite. */", '#include "dat_places.h"', "",
            f"const struct fft_place fft_places[FFT_PLACES] = {{"]
    code += [f"    {{{number}, 0x{address:x}, {offset}}}, /* {text} */" for number, address, offset, text in table]
    code += ["};", "", "const uint32_t fft_place_frames[] = {"]
    code += ["    " + " ".join(f"0x{w:08x}," for w in words[i:i + 8]) for i in range(0, len(words), 8)]
    return {"places_ptbr.c": ("\n".join(code + ["};", ""])).encode(),
            "places_sheet.z": zlib.compress(sheet_bytes(sheet), 9)}


def main():
    import patch_images
    dat = patch_images.g2d.read_g2d(patch_images.fat.OBB)
    old = patch_images.unpacked(dat, patch_images.rows(dat)[1][SHEET])
    OUTPUT.mkdir(exist_ok=True)
    for name, data in map_files(old, ELF.read_bytes()).items():
        (OUTPUT / name).write_bytes(data)
        print(f"{name}: {len(data)} bytes")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    main()
