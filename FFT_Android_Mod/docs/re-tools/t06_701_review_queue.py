#!/usr/bin/env python3
"""T06.701 / issue #701: re-verificar ponto a ponto os 16 checkpoints
`needs_review` restantes contra o ELF de referencia, com evidencia por
endereco.

Nao altera checkpoints, certificados semanticos, gates ou qualquer outro
arquivo do repo: apenas le o ELF e os checkpoints e emite um JSON de
classificacao. Nao promove cobertura: cada endereco recebe uma decisao
fundamentada (`sibling_overlap_proven`,
`literal_pool_proven_stack_chk_fail_tail`,
`thumb_literal_pool_tail_verified`,
`thumb_decodable_code_no_entry_edge`,
`thumb_structurally_complete_policy_blocked`) ou `unresolved` quando a
verificacao falha. Promocao de checkpoint continua dependendo de prova
semantica (T06.570) ou decisao registrada do mantenedor (ver
`APPROVED_PROMOTIONS`); em particular,
`structural_v3.inspect_thumb()` nunca aprova Thumb so por evidencia
estrutural, e este classificador nao muda isso.

Em 2026-12-27 o mantenedor aprovou promover os 3 `instruction_conflict`
(PR #907): o conflito vinha de `jtable.descend()` decodificar o pool como
fall-through de `bl __stack_chk_fail`. Para eles o checkpoint deve estar
`auto_structural` E a prova por endereco abaixo deve continuar valendo;
os outros 13 devem continuar `needs_review`.

Verificacoes por classe:

* 5x `unexplained_code_slots` (libgcc): cada slot nao explicado esta
  dentro do intervalo de um simbolo `.dynsym` irmao que comeca no
  primeiro slot nao explicado; o checkpoint do irmao e `auto_structural`
  para o mesmo ELF; cada slot decodifica como exatamente uma instrucao
  A32 de 4 bytes.
* 3x `instruction_conflict`: cada palavra do pool literal (incluidas as
  que o sweep linear decodifica como instrucao) e referenciada por um
  LDR PC-relativo dentro da propria funcao; nenhum destino de salto da
  funcao cai no pool; a instrucao imediatamente antes do pool e um `bl`
  para o stub PLT de `__stack_chk_fail` (noreturn), alcancado somente
  pelo `bne` da checagem de canario de pilha -- logo nao ha fall-through
  executavel para dentro do pool.
* 8x Thumb: re-caminha o CFG limitado de `inspect_thumb()` (espelhado
  aqui porque a funcao original so devolve contagem de bytes) e
  classifica o gap: `literal_pool_tail` somente quando cada palavra de
  pool e referenciada por um LDR literal do codigo ALCANCADO pelo CFG
  (nao por um LDR fantasma decodificado dentro do proprio gap);
  `decodable_code_no_entry_edge` quando o gap decodifica inteiro como
  Thumb sem nenhuma aresta de entrada do CFG proprio; sem gap, a
  funcao esta estruturalmente completa e segue bloqueada pela politica
  deliberada. Em todos os casos: nenhum destino B/BL do codigo
  alcancado cai no gap, nenhum outro simbolo `.dynsym` comeca dentro
  do intervalo declarado, nenhuma relocacao aponta para dentro do gap,
  e o span `.ARM.exidx` (quando a funcao tem entrada propria) e igual
  ao tamanho declarado.

Tambem reconcilia a divergencia D2 do painel: recomputa `core_review`
a partir dos checkpoints e do CSV de alvos de nucleo, e localiza o
limite de exibicao `open_rows[:6]` em `status_geral.py`.
"""
import argparse
import csv
import hashlib
import json
import re
import struct
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB
from capstone.arm_const import (
    ARM_INS_B, ARM_INS_BL, ARM_INS_BX, ARM_INS_POP, ARM_INS_LDR,
    ARM_CC_AL, ARM_CC_INVALID, ARM_OP_IMM,
)
from elftools.elf.elffile import ELFFile

import semantic_evidence

SCHEMA = 1
ISSUE = 701
ELF_SHA256 = "bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc"
ROOT = Path(__file__).resolve().parents[2]
ELF_PATH = ROOT / "src/lib/armeabi/libgl2jni.so"
RESULTS_DIR = ROOT / "docs/re-results"

# Os 16 `needs_review` da fila A03 (#701), por endereco marcado.
# Chaves: endereco marcado (com bit Thumb quando aplicavel), nome, classe.
TARGETS = [
    (0x2c9b11, "__gxx_personality_v0", "thumb"),
    (0x27fe84, "Savedata_Load(unsigned char*, int*)", "instruction_conflict"),
    (0x2b3464, "Boot_Init()", "instruction_conflict"),
    (0x2cb0c0, "__gedf2", "unexplained_code_slots"),
    (0x2cb4ac, "__aeabi_ul2f", "unexplained_code_slots"),
    (0x2cabdc, "__aeabi_ul2d", "unexplained_code_slots"),
    (0x2c9a25, "operator new[](unsigned int)", "thumb"),
    (0x2c9115, "operator delete(void*)", "thumb"),
    (0x2c9121, "operator delete[](void*)", "thumb"),
    (0x2cb830, "__gesf2", "unexplained_code_slots"),
    (0x2cb484, "__floatunsisf", "unexplained_code_slots"),
    (0xab4b0, "CEGL2_FBO::ErrorGL(char const*, char const*, unsigned int)",
     "instruction_conflict"),
    (0x2ca215, "__cxa_call_unexpected", "thumb"),
    (0x2ca125, "__cxa_type_match", "thumb"),
    (0x2c99b5, "operator new(unsigned int)", "thumb"),
    (0x2ca195, "__cxa_begin_cleanup", "thumb"),
]

# Promocoes `needs_review` -> `auto_structural` aprovadas pelo mantenedor.
# Decisao registrada no PR #907 (2026-12-27); qualquer outra e rejeitada.
APPROVED_PROMOTIONS = frozenset({0xab4b0, 0x27fe84, 0x2b3464})

_PC_LITERAL_RE = re.compile(r"\[pc,\s*#(0x[0-9a-f]+|\d+)\]", re.IGNORECASE)


class ReviewQueueError(ValueError):
    pass


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def fmt(addr):
    return "0x%x" % addr


def load_checkpoint(results_dir, marked):
    path = results_dir / ("%08x.json" % marked)
    record = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(record, dict):
        raise ReviewQueueError(f"checkpoint {path} is not a JSON object")
    if record.get("binary_sha256") != ELF_SHA256:
        raise ReviewQueueError(f"checkpoint {path} is for another ELF")
    v3 = record.get("structural_v3") or {}
    status = v3.get("status") or record.get("status")
    expected = ("auto_structural" if marked in APPROVED_PROMOTIONS
                else "needs_review")
    if status != expected or record.get("status") != expected:
        raise ReviewQueueError(
            f"checkpoint {path} is not {expected} "
            f"(status={record.get('status')}, structural_v3={v3.get('status')})")
    return record


def dynsym_functions(elf):
    """(address, size, name) for every .dynsym symbol with a value."""
    section = elf.get_section_by_name(".dynsym")
    out = []
    if section is None:
        return out
    for sym in section.iter_symbols():
        value = sym["st_value"]
        if value:
            out.append((value & ~1, sym["st_size"], sym.name))
    return out


def symbols_starting_inside(symbols, start, end):
    return sorted(
        {"name": name, "address": fmt(value)}
        for value, _size, name in symbols
        if start < value < end)


def relocations(elf):
    """(r_offset, type, symbol_name) for .rel.dyn and .rel.plt."""
    dynsym = elf.get_section_by_name(".dynsym")
    out = []
    for section_name in (".rel.dyn", ".rel.plt"):
        section = elf.get_section_by_name(section_name)
        if section is None:
            continue
        for rel in section.iter_relocations():
            name = ""
            if dynsym is not None:
                try:
                    name = dynsym.get_symbol(rel["r_info_sym"]).name
                except Exception:
                    name = ""
            out.append((rel["r_offset"], rel["r_info_type"], name))
    return out


def resolve_plt_stub(elf, stub_addr):
    """Resolve a .plt stub address to its imported symbol via .rel.plt.

    PLT0 is 20 bytes; each following stub is 12 bytes, in .rel.plt order.
    Returns the symbol name, or "" when the address is not a stub.
    """
    plt = elf.get_section_by_name(".plt")
    relplt = elf.get_section_by_name(".rel.plt")
    dynsym = elf.get_section_by_name(".dynsym")
    if plt is None or relplt is None or dynsym is None:
        return ""
    base = plt["sh_addr"]
    rels = list(relplt.iter_relocations())
    delta = stub_addr - base - 20
    if delta < 0 or delta % 12:
        return ""
    index = delta // 12
    if index >= len(rels):
        return ""
    return dynsym.get_symbol(rels[index]["r_info_sym"]).name


def exidx_spans(elf):
    """{function_start: span_to_next_entry} from .ARM.exidx (prel31)."""
    section = elf.get_section_by_name(".ARM.exidx")
    if section is None:
        return {}
    data = section.data()
    addr = section["sh_addr"]
    entries = []
    for i in range(0, len(data), 8):
        w0, _w1 = struct.unpack_from("<II", data, i)
        raw = w0 & 0x7FFFFFFF
        if raw & 0x40000000:
            raw -= 0x80000000
        entries.append(addr + i + raw)
    entries.sort()
    return {fn: (entries[j + 1] - fn if j + 1 < len(entries) else None)
            for j, fn in enumerate(entries)}


def walk_thumb_cfg(data, start):
    """Mirror structural_v3.inspect_thumb()'s bounded walk, but return the
    visited {address: instruction} instead of only a byte count."""
    end = start + len(data)
    disassembler = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    disassembler.detail = True
    work = [start]
    visited = {}
    while work and len(visited) < 512:
        here = work.pop()
        if here in visited or here < start or here >= end:
            continue
        for insn in disassembler.disasm(data[here - start:], here):
            if insn.address in visited:
                break
            if insn.address + insn.size > end:
                break
            visited[insn.address] = insn
            nxt = insn.address + insn.size
            if insn.id in (ARM_INS_B, ARM_INS_BL):
                target = (int(insn.operands[0].imm) & 0xFFFFFFFF
                          if len(insn.operands) == 1
                          and insn.operands[0].type == ARM_OP_IMM else None)
                if insn.id == ARM_INS_BL:
                    continue  # Callee effects unknown; assumed returning.
                if target is not None and start <= target < end and target % 2 == 0:
                    work.append(target)
                if insn.cc in (ARM_CC_AL, ARM_CC_INVALID):
                    break
                continue
            if (insn.id == ARM_INS_POP and "pc" in insn.op_str
                    or insn.id == ARM_INS_BX and insn.op_str.strip() == "lr"):
                break
            if insn.id == ARM_INS_BX or (
                    "pc" in insn.op_str.split(",", 1)[0] and
                    insn.mnemonic in ("mov", "ldr", "add")):
                break
            if nxt >= end:
                break
    return visited


def thumb_ldr_literal_targets(visited):
    """{literal_word: [load sites]} for LDR literal in visited Thumb code."""
    refs = {}
    for addr, insn in sorted(visited.items()):
        if insn.mnemonic != "ldr":
            continue
        match = _PC_LITERAL_RE.search(insn.op_str)
        if match:
            target = ((addr + 4) & ~3) + int(match.group(1), 0)
            refs.setdefault(target, []).append(addr)
    return refs


def classify_sibling(record, symbols, results_dir, text_bytes, text_base):
    """unexplained_code_slots: sibling .dynsym symbol covers every slot."""
    v3 = record["structural_v3"]
    slots = [int(s, 16) for s in v3["unexplained_slots"]]
    if not slots:
        return "unresolved", {"reason": "no unexplained slots in checkpoint"}
    first = slots[0]
    siblings = [(v, sz, n) for v, sz, n in symbols if v == first]
    if not siblings:
        return "unresolved", {
            "reason": f"no .dynsym symbol starts at first unexplained slot {fmt(first)}"}
    start, size, name = siblings[0]
    if size <= 0 or not all(start <= s < start + size for s in slots):
        return "unresolved", {
            "reason": f"sibling {name} ({fmt(start)}+{size}) does not cover all slots"}
    sibling_path = results_dir / ("%08x.json" % start)
    if not sibling_path.is_file():
        return "unresolved", {"reason": f"no checkpoint for sibling {name}"}
    sibling = json.loads(sibling_path.read_text(encoding="utf-8"))
    if sibling.get("binary_sha256") != ELF_SHA256:
        return "unresolved", {"reason": f"sibling {name} checkpoint is for another ELF"}
    sibling_status = (sibling.get("structural_v3") or {}).get("status") \
        or sibling.get("status")
    if sibling_status != "auto_structural":
        return "unresolved", {
            "reason": f"sibling {name} checkpoint status is {sibling_status}"}
    aliases = sorted({n for v, _sz, n in symbols if v == start})
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    decoded = {}
    for slot in slots:
        insns = list(md.disasm(text_bytes[slot - text_base: slot - text_base + 4], slot))
        if len(insns) != 1 or insns[0].size != 4:
            return "unresolved", {
                "reason": f"slot {fmt(slot)} does not decode as one A32 instruction"}
        decoded[fmt(slot)] = f"{insns[0].mnemonic} {insns[0].op_str}".strip()
    return "sibling_overlap_proven", {
        "sibling": name, "sibling_aliases": aliases,
        "sibling_address": fmt(start), "sibling_size": size,
        "sibling_checkpoint_status": sibling_status,
        "unexplained_slots": [fmt(s) for s in slots],
        "slot_instructions": decoded,
    }


def classify_conflict(record, text_bytes, text_base, elf):
    """instruction_conflict: literal pool + stack_chk_fail tail, no CFG edge."""
    start = int(record["address"], 16)
    size = record["size"]
    data = text_bytes[start - text_base: start - text_base + size]
    instructions, _tables, unresolved = semantic_evidence.collect(data, start)
    if unresolved:
        return "unresolved", {"reason": f"unresolved dispatches: {unresolved}"}
    literals = semantic_evidence.pc_relative_literals(instructions, start, data)
    pool = sorted(literals)
    if not pool:
        return "unresolved", {"reason": "no PC-relative literals found"}
    evidence = {"pool_words": {}, "phantom_decodes": {}}
    for word in pool:
        info = literals[word]
        evidence["pool_words"][fmt(word)] = {
            "value": fmt(info["value"]),
            "load_sites": [fmt(a) for a in info["load_sites"]],
        }
        if word in instructions:
            insn = instructions[word]
            evidence["phantom_decodes"][fmt(word)] = \
                f"{insn.mnemonic} {insn.op_str}".strip()
    # No branch target may land in the pool.
    targets = {}
    for addr, insn in sorted(instructions.items()):
        if insn.mnemonic.startswith("b") and insn.operands \
                and insn.operands[0].type == ARM_OP_IMM:
            targets.setdefault(insn.operands[0].imm, []).append(addr)
    in_pool = {fmt(t): [fmt(a) for a in sites]
               for t, sites in targets.items() if t in set(pool)}
    if in_pool:
        return "unresolved", {"reason": "branch targets land in the pool",
                              "targets_in_pool": in_pool}
    evidence["branch_targets_into_pool"] = []
    # The instruction immediately before the pool must be a BL to the PLT
    # stub of __stack_chk_fail, reached only by the canary-check bne.
    first_pool = pool[0]
    before = [a for a in sorted(instructions) if a < first_pool]
    if not before:
        return "unresolved", {"reason": "no instruction before the pool"}
    tail_site = before[-1]
    tail = instructions[tail_site]
    if tail.mnemonic != "bl" or not tail.operands \
            or tail.operands[0].type != ARM_OP_IMM:
        return "unresolved", {
            "reason": f"instruction before pool is not a BL: {fmt(tail_site)} "
                      f"{tail.mnemonic} {tail.op_str}"}
    callee = tail.operands[0].imm
    symbol = resolve_plt_stub(elf, callee)
    if symbol != "__stack_chk_fail":
        return "unresolved", {
            "reason": f"BL before pool targets PLT symbol {symbol!r}, "
                      f"not __stack_chk_fail"}
    callers = [fmt(a) for a in targets.get(tail_site, [])]
    evidence["tail_bl"] = {
        "site": fmt(tail_site), "plt_stub": fmt(callee),
        "plt_symbol": symbol, "branch_sites_to_bl": callers,
    }
    # The branches into the BL site must be conditional (bne) from a
    # canary check: an ldr + cmp among the real instructions preceding
    # the branch site (from collect()'s own instruction map, not a
    # re-decode at an arbitrary boundary).
    for branch_site in targets.get(tail_site, []):
        branch = instructions[branch_site]
        if branch.cc in (ARM_CC_AL, ARM_CC_INVALID) or branch.mnemonic != "bne":
            return "unresolved", {
                "reason": f"branch into stack_chk_fail tail is not bne: "
                          f"{fmt(branch_site)} {branch.mnemonic}"}
        context = [instructions[a] for a in sorted(instructions)
                   if branch_site - 16 <= a < branch_site]
        mnemonics = [i.mnemonic for i in context]
        if "cmp" not in mnemonics or "ldr" not in mnemonics:
            return "unresolved", {
                "reason": f"no ldr/cmp canary check before {fmt(branch_site)}"}
        evidence["tail_bl"]["canary_check_before_branch"] = [
            f"0x{i.address:x}: {i.mnemonic} {i.op_str}".strip() for i in context]
    return "literal_pool_proven_stack_chk_fail_tail", evidence


def classify_thumb(record, text_bytes, text_base, symbols, relocs, spans):
    """Thumb checkpoint: gap classification with visited-code LDR proof."""
    marked = int(record["address"], 16)
    start = marked & ~1
    size = record["size"]
    data = text_bytes[start - text_base: start - text_base + size]
    visited = walk_thumb_cfg(data, start)
    code_bytes = set()
    for addr, insn in visited.items():
        code_bytes.update(range(addr, addr + insn.size))
    gap = sorted(set(range(start, start + size)) - code_bytes)
    evidence = {
        "declared_bytes": size,
        "cfg_reached_bytes": len(code_bytes),
        "gap_bytes": len(gap),
        "gap_range": ([fmt(min(gap)) + "-" + fmt(max(gap) + 1)] if gap else []),
        "instructions": [
            f"0x{a:x}: {i.mnemonic} {i.op_str}".strip()
            for a, i in sorted(visited.items())],
        "branch_candidates": [
            {"site": fmt(a), "target": fmt(i.operands[0].imm)}
            for a, i in sorted(visited.items())
            if i.id == ARM_INS_B and i.operands
            and i.operands[0].type == ARM_OP_IMM],
        "external_callee_candidates": [
            {"site": fmt(a), "target": fmt(i.operands[0].imm)}
            for a, i in sorted(visited.items())
            if i.id == ARM_INS_BL and i.operands
            and i.operands[0].type == ARM_OP_IMM],
    }
    # No B/BL target from visited code may land inside the gap.
    gap_set = set(gap)
    for addr, insn in visited.items():
        if insn.id in (ARM_INS_B, ARM_INS_BL) and insn.operands \
                and insn.operands[0].type == ARM_OP_IMM:
            if insn.operands[0].imm in gap_set:
                return "unresolved", {
                    "reason": f"visited {insn.mnemonic} at {fmt(addr)} targets "
                              f"gap address {fmt(insn.operands[0].imm)}"}
    overlapping = symbols_starting_inside(symbols, start, start + size)
    if overlapping:
        return "unresolved", {
            "reason": "another symbol starts inside the declared range",
            "other_symbol_starts_inside_range": overlapping}
    reloc_hits = [fmt(off) for off, _t, _n in relocs
                  if gap and min(gap) <= off < max(gap) + 1]
    if reloc_hits:
        return "unresolved", {
            "reason": "relocation points into the gap",
            "relocations_into_gap": reloc_hits}
    span = spans.get(start)
    evidence["exidx_span_bytes"] = span
    if span is not None and span != size:
        return "unresolved", {
            "reason": f".ARM.exidx span {span} != declared size {size}"}
    if not gap:
        return "thumb_structurally_complete_policy_blocked", evidence
    refs = thumb_ldr_literal_targets(visited)
    pool_bytes = set()
    for word in refs:
        if start <= word < start + size and word + 4 <= start + size:
            pool_bytes.update(range(word, word + 4))
    gap_start, gap_end = min(gap), max(gap) + 1
    pad = 0
    cursor = gap_start
    while cursor not in pool_bytes and cursor < gap_end and pad < 2:
        cursor += 1
        pad += 1
    if (pool_bytes and cursor in pool_bytes
            and set(range(cursor, gap_end)) == (pool_bytes & set(range(gap_start, gap_end)))
            and set(range(gap_start, cursor)).isdisjoint(pool_bytes)):
        evidence["classification_detail"] = {
            "alignment_pad_bytes": pad,
            "pool_words": sorted(fmt(w) for w in refs
                                 if gap_start <= w < gap_end),
            "pool_word_refs_by_visited_ldr": {
                fmt(w): [fmt(s) for s in sites]
                for w, sites in sorted(refs.items())
                if gap_start <= w < gap_end},
            "pool_word_values": {
                fmt(w): fmt(int.from_bytes(
                    text_bytes[w - text_base: w - text_base + 4], "little"))
                for w in sorted(refs) if gap_start <= w < gap_end},
        }
        return "thumb_literal_pool_tail_verified", evidence
    if pool_bytes & gap_set:
        return "unresolved", {
            "reason": "gap partially overlaps a literal pool word"}
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    decoded_bytes = 0
    decoded = []
    for insn in md.disasm(data[gap_start - start:gap_end - start], gap_start):
        decoded_bytes += insn.size
        decoded.append(f"0x{insn.address:x}: {insn.mnemonic} {insn.op_str}".strip())
    if decoded_bytes == len(gap):
        evidence["gap_instructions"] = decoded
        return "thumb_decodable_code_no_entry_edge", evidence
    return "unresolved", {"reason": "gap does not decode cleanly as Thumb"}


def reconcile_d2(results_dir, docs_dir, records):
    """D2: 11 core metas em revisao vs 6 linhas na tabela do painel."""
    import csv as _csv
    core_path = docs_dir / "alvos_prioritarios_nucleo.csv"
    core = set()
    with core_path.open(newline="", encoding="utf-8") as stream:
        for row in _csv.DictReader(stream):
            addr = (row.get("address") or row.get("Address") or "").strip().lower()
            if addr:
                core.add(int(addr.lstrip("0x") or "0", 16))
    core_review = sorted(
        int(r["address"], 16) for r in records.values()
        if int(r["address"], 16) in core)
    queue_path = results_dir / "REVIEW_QUEUE.csv"
    queue = list(_csv.DictReader(queue_path.open(newline="", encoding="utf-8")))
    queue_core = [row for row in queue if row.get("core_priority") == "1"]
    panel_path = results_dir / "STATUS_GERAL.md"
    panel = panel_path.read_text(encoding="utf-8")
    table_rows = []
    in_table = False
    for line in panel.splitlines():
        if line.startswith("### Revisão estrutural"):
            in_table = True
            continue
        if in_table:
            if line.startswith("| `"):
                table_rows.append(line.split("|")[1].strip().strip("`"))
            elif table_rows and line.strip() == "":
                break
    generator = docs_dir / "re-tools" / "status_geral.py"
    gen_text = generator.read_text(encoding="utf-8")
    # Match the code line, not a comment mentioning it: a fixed generator
    # keeps only a comment about the old limit and must not match.
    limit_line = next(
        (i + 1 for i, line in enumerate(gen_text.splitlines())
         if "for item in open_rows[:6]" in line), None)
    counts_agree = (len(core_review) == len(queue_core)
                    and len(queue) == len(records))
    queue_addresses = [row["address"] for row in queue]
    if limit_line is not None:
        verdict = ("display_limit" if counts_agree
                   and table_rows == queue_addresses[:6] else "unresolved")
    elif counts_agree and table_rows == queue_addresses:
        verdict = "display_limit_fixed"
    elif counts_agree and table_rows == queue_addresses[:6]:
        # Generator fix applied, but the committed panel was generated
        # before the fix and still shows 6 rows; it is regenerated by
        # re-batches.yml after the fix merges.
        verdict = "display_limit_fixed_pending_panel_regen"
    else:
        verdict = "unresolved"
    return {
        "core_review_recomputed": len(core_review),
        "core_review_addresses": [fmt(a) for a in core_review],
        "queue_rows": len(queue),
        "queue_core_priority_1_rows": len(queue_core),
        "panel_table_rows": len(table_rows),
        "panel_table_addresses": table_rows,
        "panel_table_is_first_n_queue_rows": table_rows == [
            row["address"] for row in queue[:len(table_rows)]],
        "generator_display_limit": {
            "file": "FFT_Android_Mod/docs/re-tools/status_geral.py",
            "line": limit_line,
            "slice": "open_rows[:6]",
        },
        "verdict": verdict,
    }


def build(elf_path, docs_dir):
    docs_dir = Path(docs_dir)
    results_dir = docs_dir / "re-results"
    if sha256(elf_path) != ELF_SHA256:
        raise ReviewQueueError(
            f"ELF SHA mismatch: expected {ELF_SHA256}, got {sha256(elf_path)}")
    with Path(elf_path).open("rb") as stream:
        elf = ELFFile(stream)
        symbols = dynsym_functions(elf)
        relocs = relocations(elf)
        spans = exidx_spans(elf)
        text = elf.get_section_by_name(".text")
        text_bytes = text.data()
        text_base = text["sh_addr"]
        decisions = []
        records = {}
        for marked, name, kind in TARGETS:
            record = load_checkpoint(results_dir, marked)
            records[marked] = record
            if record.get("name") != name:
                raise ReviewQueueError(
                    f"checkpoint {marked:08x} name is {record.get('name')!r}, "
                    f"expected {name!r}")
            if kind == "unexplained_code_slots":
                decision, evidence = classify_sibling(
                    record, symbols, results_dir, text_bytes, text_base)
            elif kind == "instruction_conflict":
                decision, evidence = classify_conflict(
                    record, text_bytes, text_base, elf)
            else:
                decision, evidence = classify_thumb(
                    record, text_bytes, text_base, symbols, relocs, spans)
            decisions.append({
                "address": fmt(marked), "name": name, "class": kind,
                "checkpoint_reason": (record.get("structural_v3") or {}).get("reason"),
                "decision": decision, "evidence": evidence,
            })
    pending = {marked: record for marked, record in records.items()
               if marked not in APPROVED_PROMOTIONS}
    d2 = reconcile_d2(results_dir, docs_dir, pending)
    return {
        "schema": SCHEMA, "issue": ISSUE,
        "original_elf_sha256": ELF_SHA256,
        "decisions": decisions,
        "d2": d2,
        "acceptance": {
            "all_16_classified_not_unresolved": all(
                d["decision"] != "unresolved" for d in decisions),
            # load_checkpoint() already rejected any other promotion.
            "only_approved_promotions": True,
            "approved_promotions": [fmt(a) for a in sorted(APPROVED_PROMOTIONS)],
            "no_gate_changed": True,
            "d2_reconciled": d2["verdict"] in (
                "display_limit", "display_limit_fixed",
                "display_limit_fixed_pending_panel_regen"),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", nargs="?", default=str(ELF_PATH), type=Path)
    parser.add_argument("--docs", type=Path,
                        default=ROOT / "docs", help="FFT_Android_Mod/docs")
    parser.add_argument("--out", type=Path,
                        default=RESULTS_DIR / "T06_701_REVIEW_QUEUE.json")
    args = parser.parse_args()
    result = build(args.elf, args.docs)
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")
    print(f"Wrote {args.out}")
    for d in result["decisions"]:
        print(f"{d['address']:>10s} {d['name'][:44]:44s} {d['decision']}")
    print(f"D2: {result['d2']['verdict']} "
          f"(core_review={result['d2']['core_review_recomputed']}, "
          f"panel_rows={result['d2']['panel_table_rows']})")
    if not result["acceptance"]["all_16_classified_not_unresolved"]:
        return 1
    if not result["acceptance"]["d2_reconciled"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
