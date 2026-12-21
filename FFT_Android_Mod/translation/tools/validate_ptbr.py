"""Validação automatizada da tradução PT-BR (#828) -- roda inteiramente a
partir dos arquivos já commitados em translation/source/ e translation/ptbr/,
sem precisar do .obb original (que não está e não deve estar no repositório,
por ser dado protegido por direitos autorais -- ver docs/TRANSLATION_PTBR_PROGRESS.md).

Cobre o item "Validação automatizada" do checklist de #828: acentos/glifos
(cada string PT-BR precisa ser codificável na tabela de fonte real do jogo),
controles e quebras de linha ({br}, {font:XX}, {unitname} etc. não podem ser
perdidos/duplicados na tradução), chaves ausentes/duplicadas (mesmo número de
strings e mesmos terminadores entre source e ptbr), e comportamento para
strings não traduzidas (passthrough == idêntico ao original, nunca lixo).

Não decide se uma tradução está "boa" (isso é julgamento humano) -- só que a
estrutura do par JSON source/ptbr é consistente e round-trip-safe para o
pipeline de repacking (fft_text.encode_string/decode_bytes).
"""
from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path

from fft_text import decode_bytes, encode_string

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / "source"
PTBR_DIR = ROOT / "ptbr"

ENTRY_FILES = sorted(p.name for p in SOURCE_DIR.glob("entry*.json"))

_TAG_RE = re.compile(r"\{[^}]*\}")


@dataclasses.dataclass
class EntryReport:
    name: str
    entry_index: int
    total_strings: int
    changed_strings: int
    unchanged_strings: int
    roundtrip_errors: list[str]
    tag_mismatch_errors: list[str]
    length_mismatch: bool
    terminator_mismatch_errors: list[str]

    @property
    def ok(self) -> bool:
        return (not self.length_mismatch and not self.roundtrip_errors
                and not self.tag_mismatch_errors
                and not self.terminator_mismatch_errors)


def _load(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def _tag_multiset(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for tag in _TAG_RE.findall(text):
        counts[tag] = counts.get(tag, 0) + 1
    return counts


def validate_entry(name: str) -> EntryReport:
    src = _load(SOURCE_DIR / name)
    ptbr = _load(PTBR_DIR / name)

    src_strings = src["strings"]
    ptbr_strings = ptbr["strings"]

    length_mismatch = len(src_strings) != len(ptbr_strings)
    n = min(len(src_strings), len(ptbr_strings))

    changed = 0
    unchanged = 0
    roundtrip_errors: list[str] = []
    tag_mismatch_errors: list[str] = []
    terminator_mismatch_errors: list[str] = []

    for i in range(n):
        src_text, src_term = src_strings[i]
        ptbr_text, ptbr_term = ptbr_strings[i]

        if ptbr_term != src_term:
            terminator_mismatch_errors.append(
                f"string #{i}: terminador mudou de {src_term:#x} para {ptbr_term:#x}")

        if ptbr_text == src_text:
            unchanged += 1
        else:
            changed += 1

        # Round-trip: a string PT-BR tem que ser codificável de volta nos
        # bytes do jogo (cada caractere/tag precisa existir na fonte real) e
        # decodificar de volta exatamente igual -- senão o repacking grava
        # lixo ou aborta.
        try:
            encoded = encode_string(ptbr_text, ptbr_term)
        except Exception as exc:  # noqa: BLE001 -- relatar qualquer falha de encode
            roundtrip_errors.append(f"string #{i} {ptbr_text[:60]!r}: encode falhou: {exc}")
            continue
        # encode_string sempre acrescenta o terminador cru como último byte
        # (ver fft_text.encode_string); decode_bytes não sabe de
        # terminadores, então comparamos só o conteúdo antes dele.
        decoded = decode_bytes(encoded[:-1])
        if decoded != ptbr_text:
            roundtrip_errors.append(
                f"string #{i}: decode(encode(s)) != s -- {ptbr_text[:40]!r} -> {decoded[:40]!r}")

        # Códigos de controle ({br}, {font:XX}, {unitname}, {0xNN}...) não
        # podem ser perdidos nem duplicados na tradução -- só o texto livre
        # entre eles muda.
        src_tags = _tag_multiset(src_text)
        ptbr_tags = _tag_multiset(ptbr_text)
        if src_tags != ptbr_tags and ptbr_text != src_text:
            tag_mismatch_errors.append(
                f"string #{i}: tags mudaram de {src_tags} para {ptbr_tags} "
                f"({ptbr_text[:40]!r})")

    return EntryReport(
        name=name,
        entry_index=ptbr.get("entry_index", -1),
        total_strings=n,
        changed_strings=changed,
        unchanged_strings=unchanged,
        roundtrip_errors=roundtrip_errors,
        tag_mismatch_errors=tag_mismatch_errors,
        length_mismatch=length_mismatch,
        terminator_mismatch_errors=terminator_mismatch_errors,
    )


def validate_all() -> list[EntryReport]:
    return [validate_entry(name) for name in ENTRY_FILES]


if __name__ == "__main__":
    reports = validate_all()
    total_errors = 0
    for r in reports:
        status = "OK" if r.ok else "FALHOU"
        print(f"{r.name} (entry {r.entry_index}): {status} -- "
              f"{r.changed_strings} mudadas / {r.unchanged_strings} iguais "
              f"de {r.total_strings}")
        for err in (r.roundtrip_errors + r.tag_mismatch_errors
                    + r.terminator_mismatch_errors):
            print(f"  - {err}")
            total_errors += 1
        if r.length_mismatch:
            print("  - número de strings diferente entre source e ptbr")
            total_errors += 1
    raise SystemExit(1 if total_errors else 0)
