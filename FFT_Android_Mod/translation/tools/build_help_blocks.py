"""Gera os blocos de ajuda PT-BR que substituem os embutidos na libgl2jni.so (#917).

A ajuda de itens, jobs e habilidades não vem da entrada 38 do fftpack.bin, e sim
de dois blocos em inglês dentro da biblioteca. Cada mensagem igual ao original da
entrada 38 recebe a tradução já existente; as demais ficam byte a byte como estão.
Usa só a biblioteca padrão, para rodar dentro dos scripts de build.
"""
import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_system_messages import load as system_messages
from fft_text import PSP_CHARS, decode_bytes, encode_string

ELF = ROOT / "src/lib/armeabi/libgl2jni.so"
SHA = "bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc"
DATA_DELTA = 0x1000  # endereço virtual - posição no arquivo, no segmento de dados
# nome: (endereço virtual, número de mensagens)
BLOCKS = {"world": (0x38DE10, 2430), "battle": (0x3F0624, 1552)}
WIDTHS = 0x37F3D0, 2223  # wproport: largura de cada letra
# Maior linha em inglês entre as mensagens traduzidas; o jogo não quebra linhas.
MAX_WIDTH = 220
# Letras acrescentadas à fonte: desenho 10x14 (2 bits por ponto) e largura 4, como
# as normais. Na biblioteca elas ocupam 10 colunas e o til sai para a direita.
FONT = 0x356E54
FIRST_LETTER = 0x898
LETTER_WIDTH = 4
MARKS = {"~": {1: "31.3", 2: "1.13"}, "^": {1: ".11.", 2: "3..3"},
         "'": {1: ".213", 2: "1233", 3: "33.."}, ",": {11: "..1.", 12: ".31."}}
LETTERS = {"ã": "a~", "õ": "o~", "ç": "c,", "â": "a^", "ê": "e^", "ô": "o^", "ó": "o'"}
HEADER = 128  # 32 deslocamentos de grupo, medidos a partir do fim do cabeçalho


def split(body):
    """Mensagens com o terminador; o jogo conta FE e FF."""
    messages, start = [], 0
    for i, value in enumerate(body):
        if value >= 0xFE:
            messages.append(bytes(body[start:i + 1]))
            start = i + 1
    return messages


def glyph(elf, code):
    """As 14 linhas do desenho, com '.' no fundo e 1 a 3 na tinta."""
    at = FONT - DATA_DELTA + 35 * code
    bits = int.from_bytes(elf[at:at + 35], "big")
    dots = "".join(".123"[bits >> shift & 3] for shift in range(278, -1, -2))
    return [dots[i:i + 10] for i in range(0, 140, 10)]


def letters(elf):
    """Desenhos corrigidos de ã õ ç â ê ô ó: a letra normal mais o acento."""
    result = b""
    for base, mark in LETTERS.values():
        rows = glyph(elf, PSP_CHARS.index(base))
        for row, dots in MARKS[mark].items():
            rows[row] = dots.ljust(10, ".")
        bits = 0
        for dot in "".join(rows):
            bits = bits << 2 | ".123".index(dot)
        result += bits.to_bytes(35, "big")
    return result


def line_widths(elf, message):
    """Largura visível de cada linha, com as regras de CountWidthMessage."""
    at, size = WIDTHS[0] - DATA_DELTA, WIDTHS[1]
    table = bytearray(elf[at:at + size])
    table[FIRST_LETTER:FIRST_LETTER + len(LETTERS)] = bytes([LETTER_WIDTH]) * len(LETTERS)
    lines, x, i = [0], 0, 0
    while i < len(message) - 1:
        code = message[i]
        i += 1
        if code == 0xF8:  # quebra de linha
            lines.append(0)
            x = 0
        elif code in (0xE2, 0xE3):  # atraso e fonte: só um argumento
            i += 1
        elif code == 0xEE:  # tabulação: posição absoluta
            x = message[i]
            i += 1
        elif code == 0xFA:  # espaço largo
            x += 4
        elif code == 0xF9:  # não apareceu na tela; conta a maior largura, por segurança
            x += 10
        elif code < 0xE0:
            if code >= 0xD0:
                code = (code & 15) * 0xD0 + message[i]
                i += 1
            x += table[code]
            if PSP_CHARS[code] != " ":  # espaço no fim da linha não aparece
                lines[-1] = max(lines[-1], x)
            continue
        if code == 0xF9:
            lines[-1] = max(lines[-1], x)
    return lines


def translations():
    source, target = (json.loads((ROOT / "translation" / d / "entry38_sample.json")
                                 .read_text(encoding="utf-8"))["strings"]
                      for d in ("source", "ptbr"))
    if len(source) != len(target):
        raise ValueError("entrada 38: original e tradução com tamanhos diferentes")
    table = {}
    for (english, _), (portuguese, _) in zip(source, target):
        if english and table.setdefault(english, portuguese) != portuguese:
            raise ValueError(f"tradução ambígua: {english[:60]!r}")
    return table


def rest():
    """O que não existe na entrada 38: comandos, opções, magias, lugares, dicas,
    terrenos e estados."""
    pairs = json.loads((ROOT / "translation/ptbr/help_rest.json")
                       .read_text(encoding="utf-8"))["strings"]
    table = dict(pairs)
    if len(table) != len(pairs):
        raise ValueError("help_rest.json: frase repetida")
    return table


def full_table():
    # As mensagens de salvar e carregar também estão nos blocos de ajuda.
    return {**system_messages(), **rest(), **translations()}


def original(elf, name):
    address, count = BLOCKS[name]
    at = address - DATA_DELTA
    offsets = struct.unpack_from("<32I", elf, at)
    body = elf[at + HEADER:at + HEADER + offsets[31]]
    messages = split(body)
    if len(messages) != count or sum(map(len, messages)) != len(body):
        raise ValueError(f"{name}: bloco inesperado")
    return offsets, messages


def starts(messages):
    result = [0]
    for message in messages:
        result.append(result[-1] + len(message))
    return result


def build(elf, name, table):
    offsets, messages = original(elf, name)
    # Os grupos sem uso apontam para o fim do texto, daí o início extra.
    ordinal = {at: i for i, at in enumerate(starts(messages))}
    output, replaced = [], 0
    for message in messages:
        text = table.get(decode_bytes(message[:-1])) if len(message) > 2 else None
        if text is not None:
            message = encode_string(text, message[-1])
            if len(split(message)) != 1:
                raise ValueError(f"terminador dentro da tradução: {text[:60]!r}")
            replaced += 1
        output.append(message)
    new = starts(output)
    header = struct.pack("<32I", *(new[ordinal[at]] for at in offsets))
    return header + b"".join(output), replaced


def main(directory):
    elf = ELF.read_bytes()
    if hashlib.sha256(elf).hexdigest() != SHA:
        raise ValueError("libgl2jni.so inesperada")
    table = full_table()
    assembly = [".data"]
    for name in BLOCKS:
        block, replaced = build(elf, name, table)
        path = (directory / f"help_{name}.bin").resolve()
        path.write_bytes(block)
        assembly += [".balign 4", f".global fft_help_{name}",
                     f".hidden fft_help_{name}", f"fft_help_{name}:",
                     f".incbin {json.dumps(str(path))}"]
        print(f"ajuda {name}: {replaced} textos em PT-BR, {len(block)} bytes")
    dots = ", ".join(map(str, letters(elf)))
    assembly += [".global fft_font_letters", ".hidden fft_font_letters",
                 f"fft_font_letters: .byte {dots}"]
    (directory / "help_ptbr.S").write_text(
        "\n".join(assembly) + '\n.section .note.GNU-stack,"",%progbits\n')


if __name__ == "__main__":
    main(Path(sys.argv[1]))
