#!/usr/bin/env python3
"""Grava no OBB as imagens em PT-BR do g2d.dat: rótulos dos menus, objetivos de
batalha, nomes de lugares das cenas, botões, avisos, tela de título, prólogo e capítulos.

Só o fluxo zlib e o tamanho na tabela mudam; cada registro fica no lugar e dentro do
espaço que já tinha até o próximo. As imagens saem sempre do OBB original fixado.

    python patch_images.py destino.obb
"""
import io
import struct
import sys
import zlib
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "docs/re-tools"))
import b01_g2d_capacity_720 as g2d
import battle_titles
import menu_labels
import opening_sheets
import options_screen
import place_names
import ui_sheets

fat = g2d.fat


def rows(dat):
    table, count = struct.unpack_from("<II", dat, 8)
    return table, [struct.unpack_from("<4I", dat, table + 16 * i) for i in range(count)]


def unpacked(dat, row):
    record = dat[row[0]:row[0] + row[1]]
    if record[:3] != b"YOX" or not record[4] & 2:
        raise ValueError("registro sem zlib")
    return zlib.decompress(record[16:])


def translations(dat):
    _, table = rows(dat)
    images = battle_titles.translate({i: unpacked(dat, table[i]) for i in battle_titles.RECORDS})
    images[138] = menu_labels.translate(unpacked(dat, table[138]))
    images.update(place_names.cards({i: unpacked(dat, table[i]) for i in place_names.CARDS},
                                    unpacked(dat, table[place_names.SHEET])))
    images.update(opening_sheets.translate({i: unpacked(dat, table[i]) for i in (*opening_sheets.PROLOGUE, opening_sheets.CHAPTERS)},
                                           unpacked(dat, table[place_names.SHEET])))
    images.update(ui_sheets.translate({i: unpacked(dat, table[i]) for i in ui_sheets.SHEETS}))
    images.update(options_screen.translate({i: unpacked(dat, table[i]) for i in options_screen.RECORDS},
                                           unpacked(dat, table[130]), ui_sheets.blocks.ELF.read_bytes()))
    return images


def patch(dat, images):
    out, (start, table) = bytearray(dat), rows(dat)
    offsets = sorted(row[0] for row in table) + [len(dat)]
    for index, data in images.items():
        at, size, kind, zero = table[index]
        if len(data) != struct.unpack_from("<I", dat, at + 8)[0]:
            raise ValueError(f"registro {index}: tamanho da imagem mudou")
        room = next(o for o in offsets if o > at) - at
        record = dat[at:at + 16] + zlib.compress(data, 9)
        if len(record) > room:
            raise ValueError(f"registro {index}: {len(record)} bytes em {room}")
        out[at:at + max(size, len(record))] = record.ljust(max(size, len(record)), b"\0")
        struct.pack_into("<4I", out, start + 16 * index, at, len(record), kind, zero)
    return bytes(out)


def clusters(stream):
    stream.seek(fat.RESERVED * 512)
    table = stream.read(fat.FAT_SECTORS * 512)
    base, _ = g2d.locate(stream, table, 2, "base")
    first, _ = g2d.locate(stream, table, base, "g2d.dat")
    return fat.chain(table, first, set())


# Pergunta sobre os vídeos (base/movie): PNGs soltos no OBB, desenhados pelo MoviePlayer.
SKIP = {"skip_msg@2x.png": ("Quer pular o vídeo?", 28, (3, 24)), "skip_btn_no@2x.png": ("CANCELAR", 24, None)}


def skip_images(stream):
    """{nome: (setores do arquivo, bytes originais)}"""
    stream.seek(fat.RESERVED * 512)
    table = stream.read(fat.FAT_SECTORS * 512)
    base, _ = g2d.locate(stream, table, 2, "base")
    movie, _ = g2d.locate(stream, table, base, "movie")
    found = {}
    for name in SKIP:
        first, size = g2d.locate(stream, table, movie, name)
        places = list(fat.chain(table, first, set()))
        data = b""
        for cluster in places:
            stream.seek(fat.DATA + (cluster - 2) * fat.CLUSTER)
            data += stream.read(fat.CLUSTER)
        found[name] = places, data[:size]
    return found


def skip_image(name, original):
    text, size, place = SKIP[name]
    picture = Image.open(io.BytesIO(original)).convert("L")
    font = ImageFont.truetype(str(ui_sheets.FONTS / "P052-Roman.otf"), size)
    draw = ImageDraw.Draw(picture)
    if place is None:  # botão: a moldura fica
        draw.rectangle((5, 5, picture.width - 6, picture.height - 6), 0)
        draw.text((picture.width // 2, 33), text, 255, font, "ms")
    else:
        draw.rectangle((0, 0, *picture.size), 0)
        draw.text(place, text, 255, font, "ls")
    if draw.textlength(text, font) > picture.width - 6:
        raise ValueError(f"{text!r} não cabe em {name}")
    out = io.BytesIO()
    picture.quantize(16).save(out, "PNG", optimize=True)
    data = out.getvalue()
    if len(data) > len(original):
        raise ValueError(f"{name}: {len(data)} bytes em {len(original)}")
    return data.ljust(len(original), b"\0")  # sobra depois do fim do PNG: é ignorada


def write(target):
    original = g2d.read_g2d(fat.OBB)
    new = patch(original, translations(original))
    with target.open("r+b") as stream:
        places = list(clusters(stream))
        for number, cluster in enumerate(places):
            piece = slice(number * fat.CLUSTER, (number + 1) * fat.CLUSTER)
            if original[piece] != new[piece]:
                stream.seek(fat.DATA + (cluster - 2) * fat.CLUSTER)
                stream.write(new[piece])
        with fat.OBB.open("rb") as source:
            for name, (places, old) in skip_images(source).items():
                data = skip_image(name, old)
                for number, cluster in enumerate(places):
                    stream.seek(fat.DATA + (cluster - 2) * fat.CLUSTER)
                    stream.write(data[number * fat.CLUSTER:(number + 1) * fat.CLUSTER])
    if g2d.read_g2d(target) != new:
        raise ValueError("g2d.dat do destino tem outra mudança")


if __name__ == "__main__":
    destination = Path(sys.argv[1]).resolve()
    if destination == fat.OBB.resolve():
        sys.exit("o OBB original não pode ser o destino")
    write(destination)
