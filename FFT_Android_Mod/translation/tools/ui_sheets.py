"""Botões, avisos e tela de título em PT-BR: registros 130, 132 e 133 do g2d.dat.

São as folhas de 1024x1024 (TGA de 32 bits) que o jogo usa em telas grandes. As de 512
(127, 128 e 129) e o outro arranjo (134 a 136) ficam como estão.

Botões: letras recortadas dos próprios botões, com o degradê de cada um.
Pergaminho: a fonte do jogo (a mesma da ajuda) esticada 2,8 x 2, como no original.
Título: letras novas em versaletes, no lugar e no tamanho das inglesas.
"""
import struct
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

import build_help_blocks as blocks
from fft_text import PSP_CHARS

SIDE = 1024
SHEETS = (130, 132, 133)
FONTS = Path("/usr/share/fonts/opentype/urw-base35")
WIDE, TALL = 2.8, 2


def picture(data):
    if data[2] != 2 or data[12:18] != struct.pack("<HHBB", SIDE, SIDE, 32, 8):
        raise ValueError("folha em formato inesperado")
    raw = data[18:18 + SIDE * SIDE * 4]
    return Image.frombytes("RGBA", (SIDE, SIDE), raw, "raw", "BGRA").transpose(Image.FLIP_TOP_BOTTOM)


def packed(data, image):
    pixels = image.transpose(Image.FLIP_TOP_BOTTOM).tobytes("raw", "BGRA")
    return data[:18] + pixels + data[18 + len(pixels):]


# ---------------------------------------------------------------- botões
# (x0, y0, x1, y1) do botão inteiro; o apagado fica embaixo ou ao lado.
HELP, HELP_OFF = (321, 128, 416, 172), (321, 176, 416, 220)
CANCEL, CANCEL_OFF = (769, 97, 895, 158), (769, 161, 895, 222)
READY, READY_OFF = (769, 225, 927, 268), (769, 273, 927, 316)
DELETE, DELETE_OFF = (769, 321, 895, 364), (897, 321, 1023, 364)
START, START_OFF = (0, 603, 191, 648), (0, 651, 191, 696)
EXIT, EXIT_OFF = (569, 706, 663, 750), (569, 755, 663, 799)
SKIP, SKIP_OFF = (609, 977, 703, 1020), (705, 977, 799, 1020)
LOW, HIGH = (200, 977, 276, 1020), (508, 977, 588, 1020)
MENU, LOG = (225, 128, 319, 172), (1, 977, 95, 1020)
BUTTONS = {
    HELP: "AJUDA", HELP_OFF: "AJUDA", CANCEL: "CANCELAR", CANCEL_OFF: "CANCELAR", READY: "PRONTO",
    READY_OFF: "PRONTO", DELETE: "APAGAR", DELETE_OFF: "APAGAR", START: "COMEÇAR", START_OFF: "COMEÇAR",
    EXIT: "SAIR", EXIT_OFF: "SAIR", SKIP: "PULAR", SKIP_OFF: "PULAR", LOW: "MÍN", HIGH: "MÁX",
}
# De onde sai cada letra: botão e as letras dele, da esquerda para a direita.
SOURCES = ((READY, "READY"), (START, "COMMENCE"), (SKIP, "SKIP"), (EXIT, "EXIT"), (MENU, "MENU"), (HELP, "HELP"), (LOG, "LOG"))
BASES = (22, 24, 25, 25, 25, 27, 25)  # linha de base de cada botão, dentro do miolo
WANTED = {"R": (0, 0), "E": (1, 4), "A": (0, 3), "D": (0, 4), "C": (1, 0), "O": (1, 1), "M": (1, 2), "N": (1, 5),
          "S": (2, 0), "I": (2, 2), "P": (5, 3), "X": (3, 1), "T": (3, 4), "U": (4, 4), "L": (5, 2), "G": (6, 2)}


def inside(box, margin=9):
    return box[0] + margin, box[1] + 7, box[2] - margin, box[3] - 6


def backdrop(image, box):
    """Cor de fundo de cada linha do miolo do botão: a mais comum entre as escuras."""
    x0, y0, x1, y1 = inside(box)
    rows = []
    for y in range(y0, y1):
        line = sorted((image.getpixel((x, y))[:3] for x in range(x0, x1)), key=sum)
        dark = line[:max(6, len(line) // 5)]
        rows.append(tuple(sum(p[c] for p in dark) // len(dark) for c in range(3)))
    return rows


def ink_colours(image, box):
    """Cor da tinta de cada linha (o degradê), completada onde não há letra."""
    x0, y0, x1, y1 = inside(box)
    back = backdrop(image, box)
    found = {}
    for y in range(y0, y1):
        line = sorted((image.getpixel((x, y))[:3] for x in range(x0, x1)), key=sum)[-4:]
        if sum(line[0]) - sum(back[y - y0]) > 110:
            found[y] = tuple(sum(p[c] for p in line) // 4 for c in range(3))
    # tira as pontas, onde só há borda de letra
    keys = sorted(found)[1:-1]
    colours = []
    for y in range(y0, y1):
        near = min(keys, key=lambda k: abs(k - y))
        colours.append(found[near])
    return colours


def mask_of(image, box):
    x0, y0, x1, y1 = inside(box, 6)
    back, ink = backdrop(image, box), ink_colours(image, box)
    mask = Image.new("L", (x1 - x0, y1 - y0))
    for y in range(y0, y1):
        a, b = back[y - y0], ink[y - y0]
        for x in range(x0, x1):
            p = image.getpixel((x, y))
            v = (p[1] - a[1]) / max(1, b[1] - a[1])
            mask.putpixel((x - x0, y - y0), round(255 * min(1, max(0, (v - .12) / .88))))
    return mask


def parts(mask):
    """Pedaços ligados da tinta, da esquerda para a direita."""
    data, seen, found = mask.load(), set(), []
    for start in ((x, y) for x in range(mask.width) for y in range(mask.height) if data[x, y] > 60):
        if start in seen:
            continue
        seen.add(start)
        part = [start]
        for x, y in part:
            for near in ((x + i, y + j) for i in (-1, 0, 1) for j in (-1, 0, 1)):
                if 0 <= near[0] < mask.width and 0 <= near[1] < mask.height and near not in seen and data[near] > 60:
                    seen.add(near)
                    part.append(near)
        if len(part) >= 6:
            found.append(part)
    return found


def stroke(size, points, width):
    big = Image.new("L", (size[0] * 8, size[1] * 8))
    ImageDraw.Draw(big).line([(x * 8, y * 8) for x, y in points], 255, round(width * 8), "curve")
    return big.resize(size, Image.LANCZOS)


ROOM, LINE = 40, 28  # altura das letras recortadas e a linha de base nelas


def letter_cuts(image):
    """{letra: máscara de ROOM pontos de altura, com a base em LINE}"""
    result = {}
    for number, (box, _) in enumerate(SOURCES):
        mask = mask_of(image, box)
        pieces = parts(mask)
        for letter, (source, index) in WANTED.items():
            if source != number:
                continue
            part = pieces[index]
            left, right = min(x for x, _ in part), max(x for x, _ in part)
            glyph = Image.new("L", (right - left + 3, ROOM))
            for x, y in part:
                for near in ((x + i, y + j) for i in (-1, 0, 1) for j in (-1, 0, 1)):
                    if 0 <= near[0] < mask.width and 0 <= near[1] < mask.height and (
                            near in part or mask.getpixel(near) <= 60):
                        glyph.putpixel((near[0] - left + 1, near[1] - BASES[number] + LINE), mask.getpixel(near))
            result[letter] = glyph
    stem = result["I"]
    middle = stem.width / 2
    hook = stroke((stem.width + 6, ROOM), [(middle + 6, LINE - 4), (middle + 5, LINE + 2), (middle + 1, LINE + 5),
                                           (middle - 1, LINE + 4)], 2.6)
    hook.paste(ImageChops.lighter(hook.crop((6, 0, hook.width, ROOM)), stem), (6, 0))
    result["J"] = hook
    for letter, plain in {"Á": "A", "Í": "I"}.items():
        mark = stroke(result[plain].size, [(result[plain].width / 2 - 1, LINE - 21), (result[plain].width / 2 + 3, LINE - 25)], 2.2)
        result[letter] = ImageChops.lighter(result[plain], mark)
    middle = result["C"].width / 2
    tail = stroke(result["C"].size, [(middle, LINE), (middle + 2, LINE + 3), (middle - 2, LINE + 5)], 1.8)
    result["Ç"] = ImageChops.lighter(result["C"], tail)
    return result


def button_word(text, letters, room):
    gap, pen, out = 1, 0, Image.new("L", (400, ROOM))
    for letter in text:
        layer = Image.new("L", out.size)
        layer.paste(letters[letter], (pen, 0))
        out = ImageChops.lighter(out, layer)
        pen += letters[letter].width + gap - 1
    box = out.getbbox()
    out = out.crop((box[0], 0, box[2], ROOM))
    return out if out.width <= room else out.resize((room, ROOM), Image.LANCZOS)


def draw_button(out, image, box, text, letters, paper=None, spare=4, tones=0):
    """paper: cor de fundo de cada linha, se backdrop() não servir; spare: folga nos lados do texto;
    tones: quantos tons a borda das letras pode ter, para comprimir melhor."""
    x0, y0, x1, y1 = inside(box, 6)
    size = (x1 - x0, y1 - y0)
    back, ink = Image.new("RGB", size), Image.new("RGB", size)
    for picture_, rows in ((back, paper or backdrop(image, box)), (ink, ink_colours(image, box))):
        for y, colour in enumerate(rows):
            picture_.paste(colour, (0, y, size[0], y + 1))
    shape = button_word(text, letters, size[0] - spare)
    mask = Image.new("L", size)
    # Maiúsculas de 19 pontos no meio do miolo; sobra embaixo para o J, o G e o Ç.
    base = (size[1] + 17) // 2 - (1 if size[1] < 34 else 0)
    mask.paste(shape, ((size[0] - shape.width) // 2, base - LINE))
    if tones:
        mask = mask.point(lambda v: round(v * (tones - 1) / 255) * 255 // (tones - 1))
    out.paste(Image.composite(ink, back, mask), (x0, y0))


def buttons(image):
    letters, out = letter_cuts(image), image.copy()
    for box, text in BUTTONS.items():
        draw_button(out, image, box, text, letters)
    return out


# ---------------------------------------------------------------- pergaminho
INK, MIDDLE, SHADOW = (49, 41, 32), (82, 82, 65), (131, 123, 106)
PALE = (96, 88, 75), (110, 104, 88), (131, 123, 106)
OPTIONS = (  # x inicial, largura do espaço, y da faixa normal (a apagada vem 36 abaixo), texto
    (2, 190, 386, "Menu de Batalha"), (198, 400, 386, "Diferenciar Inimigos / Aliados"),
    (604, 290, 386, "Mostrar Movimento"), (2, 188, 458, "Menu do Grupo"), (196, 272, 458, "Ocultar Status"),
    (473, 270, 458, "Mostrar Status"), (2, 138, 530, "Pausar Jogo"), (144, 118, 530, "Brilho"),
    (266, 260, 530, "Voltar ao Título"))
STRIPS = (386, 896), (422, 896), (458, 875), (494, 875), (530, 568), (566, 568)
PLATES = {(600, 533): "Sair", (742, 533): "Dispensar", (884, 533): "Continuar", (0, 706): "Defender",
          (142, 706): "Atacar", (284, 706): "Executar", (426, 706): "Cancelar", (0, 764): "Sim", (142, 764): "Não",
          (284, 764): "OK", (426, 764): "Cancelar"}


def shape(elf, drawn, code):
    number = code - blocks.FIRST_LETTER
    if not 0 <= number < len(blocks.LETTERS):
        return blocks.glyph(elf, code)
    bits = int.from_bytes(drawn[35 * number:35 * number + 35], "big")
    dots = "".join(".123"[bits >> shift & 3] for shift in range(278, -1, -2))
    return [dots[i:i + 10] for i in range(0, 140, 10)]


def pixel_masks(elf, text):
    """Texto na fonte do jogo, sem esticar: máscaras dos três tons."""
    table = bytearray(elf[blocks.WIDTHS[0] - blocks.DATA_DELTA:][:blocks.WIDTHS[1]])
    table[blocks.FIRST_LETTER:blocks.FIRST_LETTER + len(blocks.LETTERS)] = bytes([blocks.LETTER_WIDTH]) * len(blocks.LETTERS)
    drawn = blocks.letters(elf)  # ã õ ç â ê ô ó corrigidos, os mesmos do APK
    codes = [PSP_CHARS.index(c) for c in text]
    width = sum(table[c] for c in codes) + 2
    masks = [Image.new("L", (width, 14)) for _ in range(3)]
    pen = 0
    for code in codes:
        for y, row in enumerate(shape(elf, drawn, code)):
            for x, value in enumerate(row):
                if value != "." and pen + x < width:
                    for tone, mask in enumerate(masks, 1):
                        mask.putpixel((pen + x, y), 255 if int(value) == tone else 0)
        pen += table[code]
    return masks


def pixel_text(elf, text):
    return [m.resize((round(m.width * WIDE), 14 * TALL), Image.BOX) for m in pixel_masks(elf, text)]


def write(image, elf, text, x, y, room, colours=(INK, MIDDLE, SHADOW), centre=False):
    masks = pixel_text(elf, text)
    if masks[0].width > room + 3:
        raise ValueError(f"não cabe: {text!r}, {masks[0].width} pontos em {room}")
    if centre:
        x += (room - masks[0].width) // 2
    for mask, colour in zip(masks[::-1], colours[::-1]):
        solid = Image.new("RGBA", mask.size, colour + (255,))
        image.paste(solid, (x, y), mask)


def parchment(source):
    """Papel limpo da folha 130, sem as bordas."""
    return source.crop((0, 332, 768, 372))


def cover(image, paper, box):
    x0, y0, x1, y1 = box
    for y in range(y0, y1, paper.height):
        for x in range(x0, x1, paper.width):
            image.paste(paper.crop((0, 0, min(paper.width, x1 - x), min(paper.height, y1 - y))), (x, y))


WORDS = ((227, 283, 60, 22, "Prof.", "white"), (641, 118, 56, 23, "Vista", "gold"))  # Depth e View


def option_sheet(image, elf):
    paper, out = parchment(image), buttons(image)
    for x, base, room, size, text, colour in WORDS:
        out.paste((0, 0, 0, 0), (x - 1, base - 20, x + room, base + 6))
        shape = Image.new("L", (size * 40, size * 8))
        ImageDraw.Draw(shape).text((8, size * 5), text, 255, ImageFont.truetype(
            str(FONTS / "P052-Roman.otf"), size * 4), "ls", stroke_width=2)
        out.alpha_composite(finished(shape, size, room, colour), (x, base - size * 5 // 4))
    for y, width in STRIPS:
        cover(out, paper, (0, y, width, y + 36))
    for x, room, y, text in OPTIONS:
        write(out, elf, text, x, y + 6, room)
        write(out, elf, text, x, y + 42, room, PALE)
    for (x, y), text in PLATES.items():
        cover(out, paper, (x + 8, y + 8, x + 130, y + 38))
        write(out, elf, text, x + 8, y + 12, 122, centre=True)
    return out


# ---------------------------------------------------------------- avisos
# Caixa (x0, y0, x1, y1 do papel), linhas do original (y) e texto.
NOTICES = (
    ((10, 20, 572, 132), (28, 64, 100), ("Há um jogo pausado salvo.", "Se você continuar, ele será apagado.",
                                         "Quer mesmo continuar este jogo?")),
    ((10, 166, 614, 244), (174, 214), ("Você vai voltar à tela de título.", "Tem certeza?")),
    ((10, 278, 692, 428), (286, 322, 358, 394), ("Este jogo foi feito para a tela de toque.", "Quer fazer o tutorial?",
                                                  "O tutorial também fica na tela de título",
                                                  "e no menu do mapa-múndi.")),
    ((10, 470, 512, 510), (478,), ("Chegaram itens ao Covil de Caçadores.",)),
    ((10, 532, 592, 608), (542, 578), ("O nome do personagem será 'Ramza'.", "Confirma?")),
)
CHECKS = 0, 146, 258, 450


def notice_sheet(image, elf, paper):
    out = image.copy()
    for (x0, y0, x1, y1), lines, texts in NOTICES:
        cover(out, paper, (x0, y0, x1, y1))
        for y, text in zip(lines, texts):
            write(out, elf, text, 14, y - 2, x1 - 16)
    font = ImageFont.truetype(str(FONTS / "NimbusSans-Bold.otf"), 17)
    for y in CHECKS:
        # A moldura atrás da palavra continua à direita dela.
        out.paste(image.crop((100, y, 184, y + 20)), (4, y))
        label = Image.new("RGBA", (84, 20))
        ImageDraw.Draw(label).text((3, 15), "Aviso", (255, 255, 255, 255), font, "ls", stroke_width=2,
                                   stroke_fill=(0, 0, 0, 255))
        box = label.getbbox()
        label = label.crop(box).resize((74, box[3] - box[1]), Image.LANCZOS)
        out.alpha_composite(label, (4, y + 1))
    return out


# ---------------------------------------------------------------- título
NEW, CONTINUE, TUTORIAL, SETTINGS = "Novo Jogo", "Continuar", "Tutorial", "Opções"
TITLES = (  # x, y da linha de base, largura, tamanho, texto, cor
    (2, 25, 142, 25, NEW, "grey"), (168, 25, 132, 25, CONTINUE, "grey"), (330, 25, 130, 25, TUTORIAL, "grey"),
    (494, 25, 120, 25, SETTINGS, "grey"), (2, 80, 156, 34, SETTINGS, "white"), (182, 80, 188, 34, NEW, "white"),
    (388, 80, 180, 34, CONTINUE, "white"), (590, 80, 176, 34, TUTORIAL, "white"), (4, 127, 188, 34, NEW, "gold"),
    (212, 127, 180, 34, CONTINUE, "gold"), (422, 127, 176, 34, TUTORIAL, "gold"), (422, 174, 154, 34, SETTINGS, "gold"))
CLEARED = (860, 217, 152), (860, 247, 152)
SHADES = {"grey": ((130, 130, 130), (90, 90, 90)), "white": ((255, 255, 255), (236, 236, 236)),
          "gold": ((236, 232, 120), (150, 136, 40))}


def small_caps(text, size, room, colour):
    """Versaletes com contorno preto e degradê, na largura dada."""
    big, small = (ImageFont.truetype(str(FONTS / "P052-Roman.otf"), s * 4) for s in (size, round(size * .78)))
    shape, pen = Image.new("L", (size * 4 * 10, size * 8)), 8
    draw = ImageDraw.Draw(shape)
    for letter in text:
        font = big if letter.isupper() else small
        draw.text((pen, size * 5), letter.upper(), 255, font, "ls", stroke_width=1)
        pen += font.getlength(letter.upper()) + size * .12
    return finished(shape, size, room, colour)


def finished(shape, size, room, colour):
    box = shape.getbbox()
    shape = shape.crop((box[0], 0, box[2], shape.height))
    width = min(room - 4, round(shape.width / 4))
    shape = shape.resize((width, shape.height // 4), Image.LANCZOS)
    ink = Image.new("L", (width + 4, shape.height))
    ink.paste(shape, (2, 0))
    # Poucos tons: a folha tem de caber no espaço que o registro já tinha no OBB.
    few = lambda v: min(255, round(v / 51) * 51)
    edge = ink.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(.7)).point(lambda v: few(min(255, v * 2)))
    ink = ink.point(few)
    fill = Image.new("RGB", ink.size)
    top, bottom = SHADES[colour]
    first, last = ink.getbbox()[1], ink.getbbox()[3]
    for y in range(ink.height):
        part = min(1, max(0, (y - first) / (last - first)))
        fill.paste(tuple(round(a + (b - a) * part) for a, b in zip(top, bottom)), (0, y, ink.width, y + 1))
    out = Image.new("RGBA", ink.size, (0, 0, 0, 0))
    out.putalpha(edge)
    out.paste(fill, (0, 0), ink)
    out.putalpha(ImageChops.lighter(edge, ink))
    return out


def title_sheet(image):
    out = image.copy()
    for x, base, room, size, *_ in TITLES:
        out.paste((0, 0, 0, 0), (max(0, x - 8), base - size - 1, x + room + 6, base + round(size * .28)))
    for x, base, room, size, text, colour in TITLES:
        word = small_caps(text, size, room, colour)
        out.alpha_composite(word, (x + (room - word.width) // 2, base - size * 5 // 4))
    font = ImageFont.truetype(str(FONTS / "P052-Italic.otf"), 23 * 4)
    for x, base, room in CLEARED:
        out.paste((0, 0, 0, 0), (x - 2, base - 20, x + room + 2, base + 8))
        shape = Image.new("L", (1200, 184))
        ImageDraw.Draw(shape).text((8, 115), "Jogo Concluído", 255, font, "ls", stroke_width=2)
        out.alpha_composite(finished(shape, 23, room, "gold"), (x, base - 28))
    return out


def translate(records, elf=None):
    elf = elf or blocks.ELF.read_bytes()
    images = {i: picture(records[i]) for i in SHEETS}
    paper = parchment(images[130])
    new = {130: option_sheet(images[130], elf), 132: notice_sheet(images[132], elf, paper),
           133: title_sheet(images[133])}
    return {i: packed(records[i], image) for i, image in new.items()}
