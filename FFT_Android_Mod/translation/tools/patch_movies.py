"""Troca a legenda em inglês gravada na imagem dos vídeos do OBB pela em PT-BR.

A legenda fica na faixa preta embaixo do desenho. O vídeo é decodificado, a faixa
é redesenhada com a fala em português no mesmo tempo da original e a imagem é
comprimida de novo; o som é copiado sem mudança. O resultado sai com o tamanho
exato do original (completado com um bloco "free", que os players ignoram), para
ocupar o mesmo lugar no OBB.

movies.json: por vídeo, "offset" e "size" no OBB e "lines" com
[quadro inicial, quadro final, inglês, português]; "\\n" separa duas linhas.
"over_picture" marca o vídeo de abertura, tratado em intro_movie.py.

Precisa de ffmpeg com libx264, Pillow e da fonte P052 (pacote fonts-urw-base35).
Uso: patch_movies.py ORIGINAL.obb PASTA NOME...   gera PASTA/NOME.mp4
     patch_movies.py --insert NOVO.obb PASTA           põe os vídeos no OBB
"""
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

MOVIES = Path(__file__).resolve().parents[1] / "ptbr/movies.json"
FFMPEG = os.environ.get("FFMPEG", "ffmpeg")
FONT = "/usr/share/fonts/opentype/urw-base35/P052-Roman.otf"
FONT_SIZE = 18
WIDTH, HEIGHT, RATE = 636, 360, "30000/1001"
BAR = 294               # primeira linha da faixa redesenhada (par, por causa da cor)
BASELINES = 313, 333    # linha de base da 1ª e da 2ª linha de texto
MAX_WIDTH = 600
BLACK, WHITE = 17, 228  # níveis medidos no original
LUMA = WIDTH * HEIGHT
FRAME = LUMA * 3 // 2


def load():
    return json.loads(MOVIES.read_text(encoding="utf-8"))


def font():
    from PIL import ImageFont
    return ImageFont.truetype(FONT, FONT_SIZE)


def bar(text, face):
    """Faixa preta (só brilho) com a fala centralizada."""
    from PIL import Image, ImageDraw
    image = Image.new("L", (WIDTH, HEIGHT - BAR), BLACK)
    lines = text.split("\n") if text else []
    if len(lines) > len(BASELINES):
        raise ValueError(f"mais de duas linhas: {text!r}")
    for line, y in zip(lines, BASELINES):
        if face.getlength(line) > MAX_WIDTH:
            raise ValueError(f"legenda larga demais: {line!r}")
        ImageDraw.Draw(image).text((WIDTH / 2, y - BAR), line, WHITE, face, "ms")
    return image.tobytes()


def repaint(frame, strip):
    """Quadro yuv420p com a faixa trocada; o desenho acima dela não muda."""
    chroma, half = WIDTH // 2, BAR // 2
    planes = frame[:BAR * WIDTH] + strip
    grey = b"\x80" * (chroma * (HEIGHT // 2 - half))
    for start in (LUMA, LUMA + LUMA // 4):
        planes += frame[start:start + half * chroma] + grey
    return planes


def pad(movie, size):
    """Completa o MP4 até `size` com um bloco free no fim."""
    gap = size - len(movie)
    if gap < 0 or 0 < gap < 8:
        raise ValueError(f"o vídeo não cabe no original ({-gap} bytes a mais)")
    return movie + (struct.pack(">I4s", gap, b"free").ljust(gap, b"\0") if gap else b"")


def bitrate(size, seconds, audio):
    """Taxa de vídeo que enche o espaço do original, com 1,5% de folga."""
    return int((size * 0.985 - audio) * 8 / seconds)


def subtitles(lines):
    """Função que troca a faixa preta de cada quadro."""
    face = font()
    strips = [(a, b, bar(text, face)) for a, b, _, text in lines]
    empty = bar("", face)
    return lambda number, frame: repaint(
        frame, next((strip for a, b, strip in strips if a <= number < b), empty))


def intro(source, lines):
    """Função que troca o texto sobre o desenho, só no vídeo de abertura."""
    import numpy
    from intro_movie import Intro
    raw = source.with_suffix(".yuv")
    subprocess.run([FFMPEG, "-v", "error", "-y", "-i", source, "-f", "rawvideo", "-pix_fmt", "yuv420p",
                    "-vsync", "0", raw], check=True)
    paint = Intro(numpy.memmap(raw, numpy.uint8, "r").reshape(-1, FRAME), [line[3] for line in lines])
    raw.unlink()
    return paint


def convert(source, target, paint):
    """Regrava `source` em `target`, passando cada quadro por `paint`."""
    size = source.stat().st_size
    audio = target.with_suffix(".aac")
    subprocess.run([FFMPEG, "-v", "error", "-y", "-i", source, "-vn", "-c:a", "copy", audio], check=True)
    raw = target.with_suffix(".tmp.mp4")
    log = target.with_suffix(".log")
    seconds = rate = None
    for step in (1, 2):
        # 1ª passagem conta os quadros e mede a imagem; a taxa só vale na 2ª.
        decode = subprocess.Popen([FFMPEG, "-v", "error", "-i", source, "-f", "rawvideo", "-pix_fmt",
                                   "yuv420p", "-vsync", "0", "-"], stdout=subprocess.PIPE)
        if step == 1:
            seconds = duration(source)
            rate = bitrate(size, seconds, audio.stat().st_size)
        command = [FFMPEG, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s",
                   f"{WIDTH}x{HEIGHT}", "-r", RATE, "-i", "-"]
        if step == 2:
            command += ["-i", source, "-map", "0:v", "-map", "1:a", "-c:a", "copy"]
        command += ["-c:v", "libx264", "-preset", "slow", "-profile:v", "high", "-b:v", str(rate),
                    "-pass", str(step), "-passlogfile", log, "-colorspace", "smpte170m",
                    "-color_range", "tv", "-video_track_timescale", "60000"]
        command += ["-f", "null", "-"] if step == 1 else ["-brand", "mp42", raw]
        encode = subprocess.Popen(command, stdin=subprocess.PIPE)
        number = 0
        while len(frame := decode.stdout.read(FRAME)) == FRAME:
            encode.stdin.write(paint(number, frame))
            number += 1
        encode.stdin.close()
        if encode.wait() or decode.wait():
            raise SystemExit("ffmpeg falhou")
    target.write_bytes(pad(raw.read_bytes(), size))
    for extra in (audio, raw, *target.parent.glob(log.name + "*")):
        extra.unlink()
    print(f"{target.name}: {number} quadros, {rate // 1000} kb/s, {size} bytes")


def duration(source):
    """Segundos do vídeo, lidos do cabeçalho mvhd."""
    data = source.read_bytes()
    at = data.rindex(b"mvhd")
    scale, length = struct.unpack_from(">II", data, at + 16)
    return length / scale


def main(obb, folder, *names):
    movies = load()
    for name in names or movies:
        movie, target = movies[name], folder / f"{name}.mp4"
        if target.exists():
            raise SystemExit(f"{target} já existe")
        with obb.open("rb") as stream:
            stream.seek(movie["offset"])
            data = stream.read(movie["size"])
        if data[4:8] != b"ftyp":
            raise SystemExit("OBB original inesperado")
        source = folder / f"{name}.original.mp4"
        source.write_bytes(data)
        paint = intro(source, movie["lines"]) if movie.get("over_picture") else subtitles(movie["lines"])
        convert(source, target, paint)


def insert(obb, folder):
    """Escreve em `obb` (uma cópia de trabalho) todos os vídeos da tabela."""
    ready = {name: (movie["offset"], (folder / f"{name}.mp4").read_bytes())
             for name, movie in load().items()}
    with obb.open("r+b") as stream:
        for name, (offset, data) in ready.items():
            stream.seek(offset)
            if len(data) != load()[name]["size"] or stream.read(8)[4:] != b"ftyp":
                raise SystemExit(f"vídeo {name}: tamanho ou posição inesperada")
        for offset, data in ready.values():
            stream.seek(offset)
            stream.write(data)
    print(f"{len(ready)} vídeos gravados em {obb}")


if __name__ == "__main__":
    if sys.argv[1] == "--insert":
        insert(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        main(Path(sys.argv[1]), Path(sys.argv[2]), *sys.argv[3:])
