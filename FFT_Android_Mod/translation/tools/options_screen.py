"""Telas de opções em PT-BR (g2d.dat).

Título: o Xiaomi usa o fundo 32 e as imagens 34 a 52 (log de 14/12/2026 em LOGO_BOOT_ANDROID13.md).
Dentro do jogo: janelas 91 e 109, com as palavras em 92-106 e 110-124.
Os outros tamanhos (4-31, 53-90) e os avisos do iCloud, em japonês, ficam como estão.
"""
import struct

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

import ui_sheets as ui

BACKGROUND = 32
WORDS = {34: "Mão", 36: "Vibração"}
BUTTONS = {41: "VOLTAR", 43: "ESQUERDA", 44: "ESQUERDA", 45: "DIREITA", 46: "DIREITA",
           47: "SIM", 48: "SIM", 49: "NÃO", 50: "NÃO"}
BACK, BACK_LIT = 41, 42  # o segundo é o primeiro com um clarão por cima
WINDOWS = {91: 0, 109: 30}  # janela: quanto o rodapé dela desce
LABELS = {92: "Mão", 94: "Vibração", 110: "Mão", 112: "Vibração"}
CHOICES = {99: "Canhoto", 101: "Destro", 103: "Sim", 105: "Não"}  # apagada; a seguinte é a escolhida
CHOICES.update({i + 18: text for i, text in CHOICES.items()})
RECORDS = (BACKGROUND, *WORDS, *BUTTONS, BACK_LIT, *WINDOWS, *LABELS, *(i + k for i in CHOICES for k in (0, 1)))
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-ExtraLight.ttf"
WHITE, BROWN = (255, 255, 255), (66, 49, 33)


def picture(data):
    width, height, bits, flags = struct.unpack_from("<HHBB", data, 12)
    mode, raw = {32: ("RGBA", "BGRA"), 24: ("RGB", "BGR")}[bits]
    if data[2] != 2:
        raise ValueError("imagem em formato inesperado")
    image = Image.frombytes(mode, (width, height), data[18:18 + width * height * bits // 8], "raw", raw)
    return image if flags & 32 else image.transpose(Image.FLIP_TOP_BOTTOM)


def packed(data, image):
    image = image if data[17] & 32 else image.transpose(Image.FLIP_TOP_BOTTOM)
    pixels = image.tobytes("raw", {"RGBA": "BGRA", "RGB": "BGR"}[image.mode])
    return data[:18] + pixels + data[18 + len(pixels):]


def word(text, size, room):
    """Máscara de uma palavra na letra redonda, com a linha de base em 2 x size."""
    font = ImageFont.truetype(FONT, size * 4)
    mask = Image.new("L", (size * 40, size * 12))
    ImageDraw.Draw(mask).text((size, size * 8), text, 255, font, "ls", stroke_width=max(2, size // 7))
    x0, _, x1, _ = mask.getbbox()
    mask = mask.crop((x0, 0, x1, mask.height))
    return mask.resize((min(room, mask.width // 4), size * 3), Image.LANCZOS)


def glowing(size, mask, x, base, colour=WHITE):
    """Letra preta com o brilho claro em volta, numa imagem transparente."""
    ink = Image.new("L", size)
    ink.paste(mask, (x, base - mask.height * 2 // 3))
    glow = ink.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(2.5)).point(lambda v: min(255, v * 3 // 2))
    out = Image.new("RGBA", size, colour + (0,))
    out.putalpha(glow)
    black = Image.new("RGBA", size, (0, 0, 0, 0))
    black.putalpha(ink)
    return Image.alpha_composite(out, black)


def accent(image, x, y):
    """Acento agudo branco com contorno marrom, a partir do ponto de baixo."""
    dots = {(x, y), (x + 1, y), (x + 1, y - 1), (x + 2, y - 1), (x + 2, y - 2), (x + 3, y - 2)}
    for cx, cy in {(a + i, b + j) for a, b in dots for i in (-1, 0, 1) for j in (-1, 0, 1)} - dots:
        image.putpixel((cx, cy), BROWN)
    for dot in dots:
        image.putpixel(dot, WHITE)


def background(image):
    out = image.convert("RGBA")
    # O papel limpo vem de perto: ao lado do título e abaixo das palavras.
    out.paste(out.crop((620, 14, 790, 78)), (790, 14))
    for y in (152, 234):
        out.paste(out.crop((486, 330, 632, 388)), (486, y))
    out.alpha_composite(glowing(out.size, word("Opções", 37, 146), 795, 58, (255, 250, 214)))
    out.alpha_composite(glowing(out.size, word("Música", 30, 122), 498, 188))
    out.alpha_composite(glowing(out.size, word("Efeitos", 30, 122), 498, 270))
    for y in (0, 82):
        out.paste(out.crop((658, 330, 667, 337)), (658, 167 + y))  # tira o pingo do i
        accent(out, 661, 173 + y)
        accent(out, 916, 173 + y)
    return out.convert("RGB")


def button_letters(sheet):
    letters = ui.letter_cuts(sheet)
    line, room = ui.LINE, ui.ROOM
    letters["V"] = ui.stroke((20, room), [(2, line - 18), (9, line - 1), (17, line - 18)], 2.6)
    wide, middle = letters["O"].width, letters["O"].width / 2
    tail = Image.new("L", (wide + 3, room))
    tail.paste(letters["O"])
    letters["Q"] = ImageChops.lighter(tail, ui.stroke(tail.size, [(middle, line - 5), (wide + 1, line + 3)], 2.4))
    middle = letters["A"].width / 2
    letters["Ã"] = ImageChops.lighter(letters["A"], ui.stroke(letters["A"].size, [
        (middle - 6, line - 21), (middle - 2, line - 24), (middle + 2, line - 21), (middle + 6, line - 24)], 1.9))
    return letters


def button(image, text, letters):
    out = image.copy()
    box = image.getchannel("A").point(lambda v: 255 * (v > 128)).getbbox()
    x0, y0, _, y1 = ui.inside(box)  # as primeiras colunas do miolo não têm letra nem brilho
    paper = [tuple(sum(image.getpixel((x, y))[c] for x in range(x0, x0 + 4)) // 4 for c in range(3)) for y in range(y0, y1)]
    ui.draw_button(out, image, box, text, letters, paper, 10, 5)
    return out


def lit(plain, new, old_lit):
    """Leva para o botão novo o clarão que o original aceso tem a mais que o apagado."""
    flash = ImageChops.subtract(old_lit.convert("RGB"), plain.convert("RGB"))
    flash = flash.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(3))
    flash = flash.convert("L").point(lambda v: v & ~3).convert("RGB")  # clarão branco em degraus de 4: cabe no arquivo
    out = ImageChops.add(new.convert("RGB"), flash).convert("RGBA")
    out.putalpha(old_lit.getchannel("A"))
    return out


def last_ink(image, box):
    """Linha seguinte à última com tinta escura na caixa."""
    part = image.convert("RGBA").crop(box)
    rows = [y for y in range(part.height) for x in range(part.width)
            if part.getpixel((x, y))[3] > 128 and sum(part.getpixel((x, y))[:3]) < 160]
    return box[1] + max(rows) + 1


def write(image, elf, text, x, base, room, colours=(ui.INK, ui.MIDDLE, ui.SHADOW), centre=False):
    """Texto na fonte do jogo, 2 x 2, com a linha de base em base."""
    masks = [m.resize((m.width * 2, m.height * 2), Image.NEAREST) for m in ui.pixel_masks(elf, text)]
    foot = ui.pixel_masks(elf, "M")[0].getbbox()[3] * 2
    left, right = masks[0].getbbox()[0], max(m.getbbox()[2] for m in masks if m.getbbox())
    if right - left > room:
        raise ValueError(f"não cabe: {text!r}, {right - left} pontos em {room}")
    x += (room - right + left) // 2 if centre else 0
    for mask, colour in zip(masks[::-1], colours[::-1]):
        image.paste(Image.new(image.mode, mask.size, colour + (255,) * (len(image.mode) - 3)), (x - left, base - foot), mask)


def window(image, elf, drop):
    out = image.copy()
    bases = last_ink(image, (28, 46, 86, 80)), last_ink(image, (28, 114, 86, 148))
    footer = (200, 366 + drop, 380, 398 + drop)
    base = last_ink(image, (300, footer[1], 340, footer[3])) - 0
    for y in (46, 114):
        out.paste(image.crop((28, 190, 146, 226)), (28, y))
    out.paste(image.crop((20, footer[1], 200, footer[3])), footer[:2])
    write(out, elf, "Música", 31, bases[0], 110)
    write(out, elf, "Efeitos", 31, bases[1], 110)
    write(out, elf, "Opções do Sistema", 130, base, 320, centre=True)
    for y in (0, 68):
        out.paste(image.crop((247, 190, 256, 197)), (247, 62 + y))
        accent(out, 250, 68 + y)
        accent(out, 498, 68 + y)
    return out


def label(image, elf, text, colours=(ui.INK, ui.MIDDLE, ui.SHADOW), like=None):
    like = like or image
    x0, y0, x1, _ = like.getbbox()
    out = Image.new("RGBA", image.size, (0, 0, 0, 0))
    write(out, elf, text, x0, last_ink(like, (0, 0, x0 + 12, image.height)), image.width - x0, colours)
    return out


def pale_colours(pale, dark):
    """As três cores da palavra apagada, lidas nos pontos em que a escolhida tem cada tom."""
    found = [[], [], []]
    for a, b in zip(pale.getdata(), dark.getdata()):
        if b[3] > 250 and a[3] > 250:
            near = [sum(abs(p - q) for p, q in zip(b, tone)) for tone in (ui.INK, ui.MIDDLE, ui.SHADOW)]
            found[near.index(min(near))].append(a[:3])
    return tuple(tuple(sum(c[k] for c in tone) // len(tone) for k in range(3)) for tone in found)


def translate(records, sheet, elf):
    """records: imagens originais de RECORDS; sheet: a folha 130 original, de onde saem as letras dos botões."""
    old = {i: picture(d) for i, d in records.items()}
    new = {BACKGROUND: background(old[BACKGROUND])}
    for i, text in WORDS.items():
        x0, _, x1, _ = old[i].getbbox()
        new[i] = glowing(old[i].size, word(text, 27, old[i].width - x0 - 14), x0 + 6, 43)
    letters = button_letters(ui.picture(sheet))
    for i, text in BUTTONS.items():
        new[i] = button(old[i], text, letters)
    new[BACK_LIT] = lit(old[BACK], new[BACK], old[BACK_LIT])
    for i, drop in WINDOWS.items():
        new[i] = window(old[i], elf, drop)
    for i, text in LABELS.items():
        new[i] = label(old[i], elf, text)
    pale = pale_colours(old[99], old[100])
    for i, text in CHOICES.items():
        new[i] = label(old[i], elf, text, pale, old[i + 1])
        new[i + 1] = label(old[i + 1], elf, text)
    return {i: packed(records[i], image) for i, image in new.items()}
