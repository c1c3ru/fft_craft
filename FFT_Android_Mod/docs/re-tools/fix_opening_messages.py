"""Build a separate test OBB for #743 and #917. Never write to the source image."""
import argparse
import hashlib
import json
import re
import sys
import shutil
import struct
from pathlib import Path

import b01_obb_metadata as fat
from b01_g2d_capacity_720 import locate

TRANSLATION = fat.ROOT / "translation"
sys.path.insert(0, str(TRANSLATION / "tools"))
from fft_text import decode_bytes, encode_string


def portrait_dialogues(body):
    messages = json.loads((TRANSLATION / "ptbr/entry41_join.json").read_text())["strings"]
    starts = boundaries(body)
    output = bytearray()
    last = 0
    for number, (text, term) in enumerate(messages):
        if "{font:08}" not in text or "{br}{font:00}" not in text:
            continue
        # Five spurious FE bytes from the expanded join header are counted
        # by the legacy JSON exporter but not present in the repaired body.
        start, end = starts[number - 5:number - 3]
        original = decode_bytes(body[start:end - 1])
        prefix, sep, _ = original.partition("{br}{font:00}")
        if (not sep or not text.startswith(prefix + sep) or term != body[end - 1]
                or re.findall(r"{(?!br})[^}]+}", text) != re.findall(r"{(?!br})[^}]+}", original)):
            raise ValueError(f"dialogue control mismatch at {number}")
        output.extend(body[last:start])
        output.extend(encode_string(text, term))
        last = end
    output.extend(body[last:])
    if len(output) > len(body):
        raise ValueError("dialogues exceed the join allocation")
    return bytes(output).ljust(len(body), b"\0")


# Message ordinals from the original, untranslated 32-pointer headers.
# Offsets are measured from byte 128. Wserchmessagepointer counts FE and FF.
GROUPS = {
    # Help text (#917). Groups 21-31 are unused and point at the end of text.
    38: (*range(12), 51, 220, 536, 537, *range(1049, 1053), 1279, *[1280] * 11),
    41: (0, 1, 2, 3, 4, 5, 6, 175, 491, 1515, 2539, 2729, 2731, 2827, 2828,
         3340, 3417, 3493, 3494, 3538, 3562, 3579, 3694, 3921, 4295, 4327,
         4515, 4611, 4627, 4674, 4752, 5776),
    42: (*range(9), *range(1032, 1047), 1062, 1159, *range(1255, 1261)),
}


def boundaries(body):
    return [0] + [i + 1 for i, value in enumerate(body) if value >= 254]


def repair(index, entry):
    # In the pinned translation the repacker expanded F3 00 00 inside
    # pointer 26 as an LZ marker, inserting 25 bytes before the join text.
    extra = 25 if index == 41 else 0
    if extra and entry[128:153] != b'\xfe' * 5 + entry[108:128]:
        raise ValueError("unexpected join prefix")
    body = entry[128 + extra:]
    starts = boundaries(body)
    if len(starts) - 1 != {38: 1280, 41: 5872, 42: 1272}[index]:
        raise ValueError("unexpected message count")
    if index == 41:
        body = portrait_dialogues(body)
        starts = boundaries(body)
    if index == 42:
        body = birthday_texts(body)
        starts = boundaries(body)
    offsets = [starts[i] for i in GROUPS[index]]
    result = struct.pack("<32I", *offsets) + body + bytes(extra)
    if len(result) != len(entry):
        raise ValueError("entry size changed")
    return result


# Tela da data de nascimento: ajuda, signos e meses (ordinais na entrada 42).
BIRTHDAY = (1046, *range(1049, 1061), *range(1260, 1272))


def birthday_texts(body):
    """Regrava as mensagens de BIRTHDAY a partir da tradução; usa a sobra do fim da entrada."""
    messages = json.loads((TRANSLATION / "ptbr/entry42_help.json").read_text())["strings"]
    starts = boundaries(body)
    output, last = bytearray(), 0
    for number in BIRTHDAY:
        text, term = messages[number]
        start, end = starts[number:number + 2]
        if body[end - 1] != term:
            raise ValueError(f"unexpected terminator at {number}")
        output += body[last:start] + encode_string(text, term)
        last = end
    output += body[last:starts[-1]]
    if len(output) > len(body) or any(body[starts[-1]:]):
        raise ValueError("birthday texts exceed the entry")
    return bytes(output).ljust(len(body), b"\0")


def pack_clusters(stream):
    stream.seek(fat.RESERVED * 512)
    table = stream.read(fat.FAT_SECTORS * 512)
    base, _ = locate(stream, table, 2, "base")
    first, size = locate(stream, table, base, "fftpack.bin")
    clusters = list(fat.chain(table, first, set()))
    if len(clusters) != (size + fat.CLUSTER - 1) // fat.CLUSTER:
        raise ValueError("unexpected pack chain")
    return [fat.DATA + (c - 2) * fat.CLUSTER for c in clusters]


def spans(clusters, offset, length):
    while length:
        block, within = divmod(offset, fat.CLUSTER)
        n = min(length, fat.CLUSTER - within)
        yield clusters[block] + within, n
        offset += n
        length -= n


def read(stream, clusters, offset, length):
    data = bytearray()
    for pos, n in spans(clusters, offset, length):
        stream.seek(pos)
        data.extend(stream.read(n))
    if len(data) != length:
        raise ValueError("truncated pack")
    return bytes(data)


def entries(stream):
    clusters = pack_clusters(stream)
    for index in sorted(GROUPS):
        a, b = struct.unpack("<2I", read(stream, clusters, 8 + index * 4, 8))
        yield index, a, read(stream, clusters, a, b - a)


def build(output):
    with fat.OBB.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != fat.SHA:
            raise ValueError("unexpected source OBB")
        clusters = pack_clusters(source)
        patches = [(a, repair(i, data)) for i, a, data in entries(source)]
        source.seek(0)
        with output.open("x+b") as target:
            shutil.copyfileobj(source, target, 1024 * 1024)
            for a, data in patches:
                chunks = list(spans(clusters, a, len(data)))
                if read(target, clusters, a, len(data)) == data:
                    raise ValueError("already patched")
                written = 0
                for pos, n in chunks:
                    target.seek(pos)
                    target.write(data[written:written + n])
                    written += n
                if read(target, clusters, a, len(data)) != data:
                    raise ValueError("write verification failed")
            target.seek(0)
            print(hashlib.file_digest(target, "sha256").hexdigest(), output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
