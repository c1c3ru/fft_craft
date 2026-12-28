"""Poema e título em PT-BR no vídeo de abertura (09), por cima do desenho.

Aqui o inglês não está na faixa preta: passa sobre a animação. As letras são
isoladas (ficam no mesmo lugar enquanto o fundo se move), o fundo é reconstruído
por baixo delas e o texto em português é desenhado com as mesmas entradas e
saídas. KEYS foi medido quadro a quadro neste vídeo e só vale para ele.

Precisa de numpy, opencv e Pillow.
"""
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from patch_movies import FONT, HEIGHT, LUMA, WIDTH

TOP, BOTTOM = 150, 214       # recorte dos versos
ALL = 9999
# Por verso: (quadro, coluna esquerda visível, coluna direita visível, opacidade).
KEYS = [
    [(34, 0, ALL, 0), (66, 0, ALL, 1), (196, 0, ALL, 1), (197, 0, 495, 1), (198, 0, 470, 1),
     (200, 0, 465, 1), (201, 0, 0, 0)],
    [(236, 0, ALL, 0), (262, 0, ALL, 1), (372, 50, ALL, 1), (380, 129, ALL, 1), (382, 148, ALL, 1),
     (384, 171, ALL, 1), (386, 196, ALL, 1), (388, 216, ALL, 1), (390, 238, ALL, 1),
     (392, 253, ALL, 1), (394, 267, ALL, 1), (396, 284, ALL, 1), (398, 297, ALL, 1),
     (400, 316, ALL, 1), (402, 335, ALL, 1), (404, 357, ALL, 1), (406, 382, ALL, 1),
     (408, 403, ALL, 1), (410, 431, ALL, 1), (412, 462, ALL, 1), (414, 494, ALL, 1),
     (416, 540, ALL, 1), (418, 600, ALL, 1)],
    [(434, 0, 150, 1), (436, 0, 180, 1), (438, 0, 221, 1), (440, 0, 259, 1), (443, 0, 316, 1),
     (446, 0, 357, 1), (449, 0, 396, 1), (452, 0, 428, 1), (455, 0, 454, 1), (458, 0, 480, 1),
     (461, 0, 510, 1), (462, 0, ALL, 1), (543, 0, 636, 1), (546, 188, 490, 1), (548, 216, 455, 1),
     (550, 243, 424, 1), (552, 272, 386, 1), (554, 293, 349, 1), (556, 318, 318, 1)],
    [(671, 0, ALL, 1), (801, 50, ALL, 1), (803, 100, ALL, 1), (806, 138, ALL, 1), (809, 198, ALL, 1),
     (812, 296, ALL, 1), (815, 436, ALL, 1), (818, 520, ALL, 1), (820, 600, ALL, 1)],
    [(822, 305, 305, 1), (823, 285, 328, 1), (824, 257, 361, 1), (825, 230, 388, 1),
     (826, 190, 423, 1), (827, 150, 448, 1), (828, 120, 483, 1), (829, 0, ALL, 1), (910, 0, ALL, 1),
     (936, 0, ALL, 0)],
]
STEADY = [(66, 196), (268, 382), (459, 543), (673, 802), (831, 878)]  # verso inteiro na tela
SIZES = [22, 24, 24, 24, 24]
BASELINE = 187

TITLE_FIRST, TITLE_LAST, TITLE_REFERENCE = 1114, 1364, 1299
TITLE_TOP, TITLE_BOTTOM, TITLE_BASELINE = 140, 216, 186
CENTER = 317.0


def blur(image, sigma):
    return cv2.GaussianBlur(image, (0, 0), sigma)


def detail(image):
    image = image.astype(np.float32)
    return image - blur(image, 5)


def rows(frame, top, bottom):
    """Vista (não cópia) das linhas de brilho do quadro."""
    return frame[:LUMA].reshape(HEIGHT, WIDTH)[top:bottom]


def grow(mask, size):
    return cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size)))


def drop_specks(mask, smallest):
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    for label in range(1, count):
        if stats[label, 4] < smallest:
            mask[labels == label] = 0
    return mask


def draw(text, size, baseline, height, center=WIDTH / 2):
    """Texto quatro vezes maior, para reduzir com suavidade."""
    image = Image.new("L", (WIDTH * 4, height * 4))
    ImageDraw.Draw(image).text((center * 4, baseline * 4), text, 255,
                               ImageFont.truetype(FONT, size * 4), "ms")
    return image


def window(keys, number):
    """(esquerda, direita, opacidade) no quadro, ou None fora do verso."""
    if not keys[0][0] <= number <= keys[-1][0]:
        return None
    for (first, *before), (last, *after) in zip(keys, keys[1:]):
        if first <= number <= last:
            part = (number - first) / (last - first)
            return [(a if part < 1 else b) if ALL in (a, b) else a + part * (b - a)
                    for a, b in zip(before, after)]


class Verse:
    def __init__(self, frames, keys, steady, size, text):
        soft = keys[0][0] == 34  # 1º verso: letra clara sobre nuvem clara
        shown = np.median(np.stack([detail(rows(frames[i], TOP, BOTTOM))
                                    for i in range(*steady, 2)]), 0)
        shown[:, :20] = shown[:, -20:] = 0
        letters = drop_specks((shown > (13 if soft else 18)).astype(np.uint8), 2 if soft else 3)
        self.keys, self.mask = keys, grow(letters, 7)
        image = draw(text, size, BASELINE - TOP, BOTTOM - TOP)
        self.text = np.asarray(image.resize((WIDTH, BOTTOM - TOP), Image.LANCZOS), np.float32) / 255
        self.shadow = np.clip(blur(self.text, 2.2) * 1.5, 0, 1)

    def paint(self, number, frame):
        left, right, alpha = window(self.keys, number) or (0, 0, 0)
        if alpha <= 0 or right - left < 4:
            return
        x = np.arange(WIDTH)
        mask = self.mask.copy()
        mask[:, (x < left - 4) | (x > right + 4)] = 0
        luma = rows(frame, TOP, BOTTOM)
        clean = cv2.inpaint(luma.copy(), mask, 4, cv2.INPAINT_TELEA).astype(np.float32)
        seen = np.clip((x - left) / 3 + .5, 0, 1) * np.clip((right - x) / 3 + .5, 0, 1) * alpha
        clean *= 1 - .62 * self.shadow * seen
        luma[:] = np.clip(clean + (218 - clean) * self.text * seen + .5, 0, 255)
        small = cv2.resize(self.text, (WIDTH // 2, (BOTTOM - TOP) // 2),
                           interpolation=cv2.INTER_AREA) * seen[::2]
        half = mask[::2, ::2] | mask[1::2, 1::2]
        for start in (LUMA, LUMA + LUMA // 4):
            plane = frame[start:start + LUMA // 4].reshape(HEIGHT // 2, WIDTH // 2)
            plane = plane[TOP // 2:BOTTOM // 2]
            color = cv2.inpaint(plane.copy(), half, 2, cv2.INPAINT_TELEA).astype(np.float32)
            plane[:] = np.clip(color + (128 - color) * small + .5, 0, 255)


def scaled(image, scale, down=0.0, middle=36.0):
    move = np.float32([[scale, 0, CENTER * (1 - scale)], [0, scale, middle * (1 - scale) + down]])
    return cv2.warpAffine(image, move, image.shape[::-1])


class Title:
    """O título encolhe, acende da esquerda para a direita e passa atrás do sol."""

    def __init__(self, frames, text):
        def band(number):
            return detail(rows(frames[number], TITLE_TOP, TITLE_BOTTOM))

        reference = band(TITLE_REFERENCE)
        reference[:, :100] = reference[:, 530:] = 0

        def fit(number, near):
            picture, best = band(number), (-9,)
            for scale in np.arange(near - .03, near + .031, .004):
                for down in (-1, -.5, 0, .5, 1):
                    model = scaled(reference, scale, down)
                    match = (model * picture).sum() / np.sqrt((model ** 2).sum() * (picture ** 2).sum())
                    best = max(best, (match, scale, down))
            return best[1:]

        found = {}
        samples = range(1150, 1346, 6)
        for part in ([i for i in samples if i >= TITLE_REFERENCE],
                     [i for i in samples if i < TITLE_REFERENCE][::-1]):
            near = 1.0
            for number in part:
                found[number] = fit(number, near)
                near = found[number][0]
        at = np.array(sorted(found))
        scale, down = np.array([found[i] for i in at], np.float32).T
        every = np.arange(TITLE_FIRST, TITLE_LAST + 1)
        line = np.polyfit(at[at < 1318], scale[at < 1318], 1)  # encolhe em ritmo constante até 1318
        self.scale = np.where(every < 1318, np.polyval(line, every), np.interp(every, at, scale))
        self.down = np.interp(every, at, blur(down[None], 2)[0])

        def aligned(number):
            i = number - TITLE_FIRST
            return scaled(band(number), 1 / self.scale[i], -self.down[i])

        shown = np.median(np.stack([aligned(i) for i in range(1262, 1344, 3)]), 0)
        shown[:, :105] = shown[:, 525:] = 0
        shown[:18] = shown[58:] = 0
        letters = drop_specks((shown > 5).astype(np.uint8), 12)
        self.mask = grow(letters, 5)
        self.level = float(np.percentile(shown[letters > 0], 80)) * 1.8
        model = shown * blur(self.mask.astype(np.float32), 1)

        def columns(image):
            return blur(image.sum(0)[None].astype(np.float32), 11)[0]

        light = [np.clip(columns(aligned(i) * model) / (columns(model ** 2) + 300), 0, 4) for i in every]
        light = cv2.GaussianBlur(np.stack(light), (0, 0), sigmaX=6, sigmaY=2.5)
        used = np.where(letters.sum(0))[0]
        self.light = light[:, np.clip(np.arange(WIDTH), used.min() + 6, used.max() - 6)]
        big = draw(text, 27, TITLE_BASELINE - TITLE_TOP, TITLE_BOTTOM - TITLE_TOP, CENTER)
        self.text = blur(np.asarray(big, np.float32) / 255, 1.6)

    def paint(self, number, frame):
        if not TITLE_FIRST <= number <= TITLE_LAST:
            return
        i, x = number - TITLE_FIRST, np.arange(WIDTH)
        scale, down = self.scale[i], self.down[i]
        light = np.interp((x - CENTER) / scale + CENTER, x, self.light[i])
        mask = (scaled(self.mask * 255, scale, down) > 90).astype(np.uint8)
        mask[:, light < .12] = 0
        luma = rows(frame, TITLE_TOP, TITLE_BOTTOM)
        clean = cv2.inpaint(luma.copy(), mask, 3, cv2.INPAINT_TELEA).astype(np.float32)
        move = np.float32([[scale / 4, 0, CENTER * (1 - scale)], [0, scale / 4, 36 * (1 - scale) + down]])
        text = cv2.warpAffine(self.text, move, luma.shape[::-1])
        shadow = np.clip(blur(text, 1.8) * 1.4, 0, 1)
        clean -= (clean - 16) * np.clip(.35 * shadow * light, 0, .6)
        luma[:] = np.clip(clean + text * light * self.level + .5, 0, 235)


class Intro:
    """Recebe o vídeo decodificado (quadros yuv420p) e as seis falas em português."""

    def __init__(self, frames, texts):
        *verses, title = texts
        self.parts = [Verse(frames, *item) for item in zip(KEYS, STEADY, SIZES, verses, strict=True)]
        self.parts.append(Title(frames, title))

    def __call__(self, number, frame):
        frame = np.frombuffer(bytearray(frame), np.uint8)
        for part in self.parts:
            part.paint(number, frame)
        return frame.tobytes()
