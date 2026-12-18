#!/usr/bin/env python3
"""B01 / issue #731: arestas interprocedurais de tabelas de ponteiros para
32 dos 33 ``unreached_unresolved`` de #489.

Rodadas anteriores (``b01_vtable_group_731.py``, artefato
``B01_VTABLE_GROUP_731.json``, ``B01_SOURCE_CLASSIFICATION.md`` §9):

* a tabela densa tem 18 slots (``0x34314c``-``0x343190``) em
  ``.data.rel.ro.local``, com relocacao ``R_ARM_RELATIVE`` em cada slot;
* exatamente um slot aponta para cada uma das tres funcoes do residuo
  (``0x34315c`` -> ``0x88d70``, ``0x343160`` -> ``0x890ec``,
  ``0x343190`` -> ``0x8e634``);
* a tabela sao os structs de despacho de backend ``floor0/floor1/
  mapping0_exportbundle`` do libvorbis (``registry.c``), cobertos byte a
  byte por simbolos ``STT_OBJECT`` de ``.dynsym``; ``_floor_P``/
  ``_mapping_P``/``_residue_P`` (``0x344930``/``0x344920``/``0x344924``,
  tamanhos 8/4/12 em ``.dynsym``) apontam para esses structs;
* nenhum literal ``ldr rX, [pc, #n]`` em todo o ``.text`` (ARM ou Thumb)
  carrega o endereco da tabela, o deslocamento vptr Itanium (``start+8``)
  ou os enderecos/valores dos slots referenciadores.

O que esta ferramenta faz (terceira rodada):

1. **Unicidade** -- varredura de TODOS os 6653 slots ``R_ARM_RELATIVE``:
   so os tres slots conhecidos apontam para as tres funcoes, e so os
   tres slots conhecidos apontam para dentro da tabela.
2. **Vizinhos** -- para cada um dos 18 slots, verifica se a funcao-alvo
   contem fontes ``unreached_unresolved`` (via intervalos ``.ARM.exidx``).
3. **Sweep de saltos indiretos** -- TODOS os ``BLX reg`` / ``BX reg`` /
   ``LDR pc, [...]`` de ``.text`` (decodificacao ARM por janelas de 4
   bytes, nao varredura linear) mais os mesmos em modo Thumb nas 9
   funcoes Thumb declaradas em ``.dynsym``.
4. **Fatiamento regressivo intraprocedural** -- para cada site indireto
   (exceto ``BX LR``), rastreia o registrador ate sua definicao dentro
   do intervalo ``.ARM.exidx``; desvios condicionais PARA FRENTE alem do
   site sao atravessados (o site so e alcancavel por fall-through) se
   nenhum desvio direto cair no trecho atravessado.
5. **Resolucao de despacho GOT (padrao libvorbis)** -- o endereco da
   tabela NAO vem de um literal absoluto, e sim de um slot GOT alcancado
   por deslocamento a partir de PC: ``ldr rX, [pc, #off]`` (deslocamento),
   ``ldr rX, [pc, rX]`` (slot GOT -> base do array), ``ldr rY, [rX, rT,
   lsl #2]`` (array[tipo] -> struct), ``ldr rY, [rY, #campo]`` (struct+
   campo -> alvo), ``blx rY``. O resolvedor avalia a cadeia ate
   (array, campo) concretos e enumera os alvos por indice, com o tamanho
   do array lido de ``.dynsym``. O literal e um DESLOCAMENTO (ex.:
   ``0x2a90c4``, ``0xffffe1c4``), nunca o endereco do array -- por isso a
   checagem de literais absolutos encontra zero.
6. **Microexecucao delimitada (Unicorn)** -- para os despachos GOT
   resolvidos, emula os trechos concretos (nunca o ``BLX`` nem nenhuma
   chamada) com sementes explicitas para os dados da instancia (tipo
   mapeamento/chao) e le o registrador no ``BLX``: prova ou refuta o
   alvo para cada variante de indice.
7. **Vereditos por caso** -- para cada uma das 32 fontes, aresta provada
   somente com site em codigo alcancado (descida recursiva do proprio
   classificador, ``b01_source_classification.descend``) + alvo emulado
   ou resolvido; senao ``unresolved`` com motivo explicito. Nenhuma
   cobertura e promovida alem do comprovado (AC3); sem aresta provada,
   ``B01_SOURCE_CLASSIFICATION.json``/``.md`` NAO sao alterados (AC5).

Limite do indice (tipo): o tipo lido do bitstream e validado no parse
(``vorbis_synthesis_headerin``: ``cmp r2, #1; bhi erro`` para chao,
``cmp r2, #2; bhi erro`` para residuo, ``cmp r8, #0; bne erro`` para
mapeamento) e SÓ DEPOIS armazenado na instancia (``str r2, [r7, #4]!`` /
``str r8, [sl, #4]!``); os despachos leem o tipo armazenado. O tamanho
do array em ``.dynsym`` e o limite estrutural correspondente.
"""
import argparse
import bisect
import json
from collections import Counter
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB
from capstone.arm import (ARM_INS_ADD, ARM_INS_ADC, ARM_INS_AND,
                          ARM_INS_ASR, ARM_INS_B, ARM_INS_BIC, ARM_INS_BL,
                          ARM_INS_BLX, ARM_INS_BKPT, ARM_INS_BX,
                          ARM_INS_EOR, ARM_INS_LDM, ARM_INS_LDR,
                          ARM_INS_LSL, ARM_INS_LSR, ARM_INS_MOV,
                          ARM_INS_MVN, ARM_INS_ORR, ARM_INS_POP,
                          ARM_INS_ROR, ARM_INS_RSB, ARM_INS_SBC,
                          ARM_INS_STR, ARM_INS_SUB, ARM_INS_SVC, ARM_INS_UDF,
                          ARM_OP_IMM, ARM_OP_MEM, ARM_OP_REG, ARM_REG_PC)
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_PROT_ALL, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_CPSR, UC_ARM_REG_LR,
                               UC_ARM_REG_PC, UC_ARM_REG_R0,
                               UC_ARM_REG_SP)

import b01_gap_exidx_owners as gap
import b01_source_classification as sc
import b01_vtable_group_731 as vg

SCHEMA = 1
ISSUE = 731
ELF_SHA256 = vg.ELF_SHA256
R_ARM_RELATIVE = 23
TARGET_FUNCTIONS = (0x88D70, 0x890EC, 0x8E634)
TABLE_LO, TABLE_HI = 0x34314C, 0x343190
MAX_SLICE_STEPS = 256
MAX_TRACE_DEPTH = 5
NZCV_VARIANTS = (0, 0x20000000, 0x40000000, 0xF0000000)
STACK_BASE = 0x600000
SCRATCH_BASE = 0x700000


class PointerTableEdgesError(ValueError):
    pass


# ---------------------------------------------------------------------------
# helpers de leitura do ELF
# ---------------------------------------------------------------------------

def load_elf(binary_path):
    path = Path(binary_path)
    sha = vg.baseline.sha256(path)
    if sha != ELF_SHA256:
        raise PointerTableEdgesError(f"ELF sha256 mismatch: {sha} != {ELF_SHA256}")
    stream = path.open("rb")
    elf = ELFFile(stream)
    return path, stream, elf, sha


def section_range(elf, name):
    sec = elf.get_section_by_name(name)
    if sec is None:
        raise PointerTableEdgesError(f"missing section {name}")
    return int(sec["sh_addr"]), int(sec["sh_addr"]) + int(sec["sh_size"])


def read_text(elf, stream):
    sec = elf.get_section_by_name(".text")
    stream.seek(int(sec["sh_offset"]))
    return int(sec["sh_addr"]), stream.read(int(sec["sh_size"]))


def exidx_intervals(elf):
    index = elf.get_section_by_name(".ARM.exidx")
    if index is None:
        raise PointerTableEdgesError("ELF lacks .ARM.exidx")
    return gap.exidx_intervals(int(index["sh_addr"]), index.data())


def enclosing_interval(intervals, addr):
    starts = [s for s, _, _ in intervals]
    i = bisect.bisect_right(starts, addr) - 1
    if i < 0:
        return None
    s, e, _ = intervals[i]
    return (s, e) if s <= addr < e else None


def dynsym_funcs(elf):
    dynsym = elf.get_section_by_name(".dynsym")
    if dynsym is None:
        return []
    out = []
    for sym in dynsym.iter_symbols():
        if sym["st_info"]["type"] == "STT_FUNC" and int(sym["st_size"]) > 0:
            out.append((int(sym["st_value"]), int(sym["st_size"]), sym.name))
    return sorted(out)


def enclosing_dynsym(funcs, addr):
    starts = [f[0] for f in funcs]
    i = bisect.bisect_right(starts, addr) - 1
    if i < 0:
        return None
    a, size, name = funcs[i]
    return {"start": f"{a:08x}", "end": f"{a + size:08x}", "name": name} \
        if a <= addr < a + size else None


# ---------------------------------------------------------------------------
# 1. unicidade dos slots
# ---------------------------------------------------------------------------

def uniqueness(relocs):
    per_target = {}
    for target in TARGET_FUNCTIONS:
        per_target[f"{target:08x}"] = sorted(
            f"{a:08x}" for a, v in relocs.items() if v == target)
    into_table = sorted(
        [{"slot_addr": f"{a:08x}", "value": f"{v:08x}"}
         for a, v in relocs.items()
         if v is not None and TABLE_LO - 16 <= v <= TABLE_HI
         and not (TABLE_LO <= a <= TABLE_HI)],
        key=lambda r: r["slot_addr"])
    return {"slots_per_target": per_target, "slots_into_table": into_table}


# ---------------------------------------------------------------------------
# 2. vizinhos: fontes dentro de cada intervalo exidx alvo
# ---------------------------------------------------------------------------

def neighbor_status(classification, intervals, slots):
    by_addr = {}
    for row in classification["sources"]:
        by_addr.setdefault(int(row["source_addr"], 16), row["classification"])
    out = []
    for slot in slots:
        target = int(slot["target"], 16)
        interval = enclosing_interval(intervals, target)
        counts = Counter()
        if interval is not None:
            for addr, cls in by_addr.items():
                if interval[0] <= addr < interval[1]:
                    counts[cls] += 1
        out.append({
            "slot_addr": slot["addr"],
            "target": slot["target"],
            "exidx_interval": ([f"{interval[0]:08x}", f"{interval[1]:08x}"]
                               if interval else None),
            "sources_in_interval": dict(counts),
        })
    return out


# ---------------------------------------------------------------------------
# 3. sweep de saltos indiretos (ARM chunked + Thumb nas 9 funcoes declaradas)
# ---------------------------------------------------------------------------

def decode_interval_chunked(md, text_bytes, text_base, start, end, step=4):
    """``{addr: ins}`` decodificando janela por janela (nao para em pools)."""
    out = {}
    for off in range(start - text_base, end - text_base, step):
        chunk = text_bytes[off:off + 4]
        if len(chunk) < 2:
            continue
        dec = list(md.disasm(chunk, text_base + off))
        if dec:
            out[text_base + off] = dec[0]
    return out


def is_indirect_site(ins):
    """(kind, reg) para BLX/BX reg, MOV pc,reg, LDR pc,[..]; senao None.

    Usa ins.id, nao mnemonic: o capstone inclui o sufixo de condicao no
    mnemonic ("ldreq", "blxeq") e comparar mnemonic perde as predicadas.
    """
    if ins.id in (ARM_INS_BLX, ARM_INS_BX):
        if ins.operands and ins.operands[0].type == ARM_OP_REG:
            return ("blx" if ins.id == ARM_INS_BLX else "bx",
                    ins.reg_name(ins.operands[0].reg))
        return None
    if ins.id == ARM_INS_MOV and len(ins.operands) >= 2:
        if (ins.operands[0].type == ARM_OP_REG
                and ins.reg_name(ins.operands[0].reg) == "pc"
                and ins.operands[1].type == ARM_OP_REG):
            return "mov pc,reg", ins.reg_name(ins.operands[1].reg)
        return None
    if ins.id == ARM_INS_LDR and ins.operands:
        if (ins.operands[0].type == ARM_OP_REG
                and ins.reg_name(ins.operands[0].reg) == "pc"):
            return "ldr pc,[..]", "-"
        return None
    return None


def arm_indirect_sweep(elf, stream, text_bytes, text_base, text_end, intervals):
    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    md.detail = True
    ins_map = decode_interval_chunked(md, text_bytes, text_base, text_base, text_end)
    sites = []
    for addr in sorted(ins_map):
        hit = is_indirect_site(ins_map[addr])
        if hit is None:
            continue
        kind, reg = hit
        if kind == "bx" and reg == "lr":
            continue  # retorno de funcao, nao despacho
        interval = enclosing_interval(intervals, addr)
        sites.append({"addr": f"{addr:08x}", "mnemonic": kind, "reg": reg,
                      "hex": ins_map[addr].bytes.hex(),
                      "exidx_interval": ([f"{interval[0]:08x}", f"{interval[1]:08x}"]
                                        if interval else None),
                      "isa": "arm"})
    return sites, ins_map


def thumb_functions(elf):
    """As 9 funcoes Thumb declaradas em .dynsym (mesmo universo da #730)."""
    out = []
    for addr, size, name in dynsym_funcs(elf):
        if addr & 1:
            out.append({"start": addr & ~1, "end": (addr & ~1) + size,
                        "name": name})
    return out


def thumb_indirect_sweep(elf, stream, text_bytes, text_base, text_end):
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    md.detail = True
    sites = []
    for func in thumb_functions(elf):
        start, end = func["start"], func["end"]
        if not (text_base <= start < text_end):
            continue
        ins_map = decode_interval_chunked(md, text_bytes, text_base, start,
                                          min(end, text_end), step=2)
        for addr in sorted(ins_map):
            hit = is_indirect_site(ins_map[addr])
            if hit is None:
                continue
            kind, reg = hit
            if kind == "bx" and reg == "lr":
                continue
            sites.append({"addr": f"{addr:08x}", "mnemonic": kind, "reg": reg,
                          "hex": ins_map[addr].bytes.hex(),
                          "exidx_interval": None,
                          "isa": "thumb",
                          "thumb_function": func["name"]})
    return sites

# ---------------------------------------------------------------------------
# 4. fatiamento regressivo intraprocedural
# ---------------------------------------------------------------------------

# Capstone enumera a condicao a partir de 1 (EQ=1 ... LE=14, AL=15,
# NV=16), NAO com o codigo ARM de 4 bits (EQ=0 ... AL=14, NV=15).
# Medido: beq->1, bne->2, ble->14, b->15, cmp->15. Com (14, 15) o `ble`
# era tratado como incondicional e bloqueava o rastreio em 0x8e6d8.
UNCONDITIONAL_CC = (15, 16)
CONTROL_INS_IDS = frozenset((ARM_INS_B, ARM_INS_BL, ARM_INS_BLX, ARM_INS_BX,
                             ARM_INS_SVC, ARM_INS_UDF, ARM_INS_BKPT))
ALU_INS_IDS = frozenset((ARM_INS_MOV, ARM_INS_MVN, ARM_INS_ADD, ARM_INS_SUB,
                         ARM_INS_AND, ARM_INS_ORR, ARM_INS_EOR, ARM_INS_LSL,
                         ARM_INS_LSR, ARM_INS_ASR, ARM_INS_ROR, ARM_INS_RSB,
                         ARM_INS_ADC, ARM_INS_SBC, ARM_INS_BIC))


def is_conditional(ins):
    return ins.cc not in UNCONDITIONAL_CC


def writes_pc(ins):
    try:
        _, written = ins.regs_access()
    except Exception:
        return False
    return any(ins.reg_name(r) == "pc" for r in written)


def writes_reg(ins, reg):
    try:
        _, written = ins.regs_access()
    except Exception:
        return False
    return any(ins.reg_name(r) == reg for r in written)


def is_control_flow(ins):
    if ins.id in CONTROL_INS_IDS:
        return True
    return writes_pc(ins)


def literal_value(ins, elf, stream):
    """Valor do literal de ``LDR rX, [PC, #n]``; None se nao for esse padrao."""
    if ins.id != ARM_INS_LDR or len(ins.operands) < 2:
        return None
    operand = ins.operands[1]
    if operand.type != ARM_OP_MEM:
        return None
    mem = operand.mem
    if mem.base == 0 or ins.reg_name(mem.base) != "pc":
        return None
    if mem.index != 0 or ins.writeback:
        return None
    pc_base = ins.address + 8  # ARM: PC vale endereco + 8
    lit_addr = (pc_base + mem.disp) & 0xFFFFFFFF
    return lit_addr, vg.read_word_any(elf, stream, lit_addr)


def classify_literal(value, data_ranges):
    """Classe do valor de um literal: tabela / datarelro / got / outro."""
    if value is None:
        return "literal_unreadable", None
    if TABLE_LO <= value <= TABLE_HI:
        return "literal_table", value
    for name, (lo, hi) in data_ranges.items():
        if lo <= value < hi:
            return f"literal_{name}", value
    return "literal_other", value


def _incoming_jump_into_span(ins_map, func_start, branch_pc, site_addr):
    """Ha um desvio direto (B/BL/BLX imediato) em [func_start, site) cujo
    alvo cai em (branch_pc, site]? Se sim, o trecho apos o desvio pode
    ser alcancado por outro caminho e atravessar o desvio nao e seguro."""
    for pc in range(func_start, site_addr, 4):
        ins = ins_map.get(pc)
        if ins is None or ins.id not in (ARM_INS_B, ARM_INS_BL, ARM_INS_BLX):
            continue
        if ins.operands and ins.operands[0].type == ARM_OP_IMM:
            target = ins.operands[0].imm & 0xFFFFFFFF
            if branch_pc < target <= site_addr:
                return True, pc, target
    return False, None, None


def trace_register(ins_map, func_start, site_addr, reg, elf, stream,
                   data_ranges, depth=0):
    """Rastreia ``reg`` regressivamente ate sua definicao.

    Retorna ``(provenance, chain, detail)``. Desvios condicionais PARA
    FRENTE alem do site sao atravessados (o site so e alcancavel por
    fall-through) se nenhum desvio direto cair no trecho atravessado.
    """
    chain = []
    pc = site_addr - 4
    steps = 0
    while pc >= func_start and steps < MAX_SLICE_STEPS:
        ins = ins_map.get(pc)
        if ins is None:
            return "blocked_decode", chain, {"at": f"{pc:08x}"}
        if ins.id in (ARM_INS_BL, ARM_INS_BLX) and ins.operands \
                and ins.operands[0].type == ARM_OP_IMM:
            # Chamada direta no caminho regressivo: define r0 (retorno);
            # destroi r1-r3/ip (caller-saved); preserva r4-r11 (ABI).
            step = {"addr": f"{ins.address:08x}",
                    "text": f"{ins.mnemonic} {ins.op_str}",
                    "conditional": is_conditional(ins)}
            if reg == "r0":
                chain.append(step)
                return "return_value", chain, {"call": f"{ins.address:08x}"}
            if reg in ("r1", "r2", "r3", "ip"):
                return "blocked_control_flow", chain, {
                    "at": f"{pc:08x}",
                    "ins": f"{ins.mnemonic} {ins.op_str}",
                    "reason": "direct call clobbers caller-saved reg"}
            if reg == "lr":
                return "blocked_control_flow", chain, {
                    "at": f"{pc:08x}",
                    "ins": f"{ins.mnemonic} {ins.op_str}",
                    "reason": "direct call overwrites lr"}
            pc -= 4
            steps += 1
            continue
        if is_control_flow(ins):
            if ins.id == ARM_INS_B and is_conditional(ins) \
                    and ins.operands and ins.operands[0].type == ARM_OP_IMM:
                target = ins.operands[0].imm & 0xFFFFFFFF
                if target > site_addr:
                    incoming, _at, _tgt = _incoming_jump_into_span(
                        ins_map, func_start, pc, site_addr)
                    if not incoming:
                        chain.append({"addr": f"{ins.address:08x}",
                                      "text": f"{ins.mnemonic} {ins.op_str}",
                                      "crossed_forward_branch": True})
                        pc -= 4
                        steps += 1
                        continue
            return "blocked_control_flow", chain, {
                "at": f"{pc:08x}",
                "ins": f"{ins.mnemonic} {ins.op_str}"}
        if not writes_reg(ins, reg):
            pc -= 4
            steps += 1
            continue
        # definicao encontrada
        text = f"{ins.mnemonic} {ins.op_str}"
        step = {"addr": f"{ins.address:08x}", "text": text,
                "conditional": is_conditional(ins)}
        chain.append(step)
        if ins.id in (ARM_INS_LDM, ARM_INS_POP):
            return "stack_restored", chain, {"ins": text}
        if ins.id == ARM_INS_LDR:
            lit = literal_value(ins, elf, stream)
            if lit is not None:
                lit_addr, value = lit
                cls, _ = classify_literal(value, data_ranges)
                if cls == "literal_table":
                    return "literal_table", chain, {
                        "literal_at": f"{lit_addr:08x}",
                        "value": f"{value:08x}"}
                if cls.startswith("literal_datarelro"):
                    return "literal_datarelro", chain, {
                        "literal_at": f"{lit_addr:08x}",
                        "value": f"{value:08x}"}
                if cls == "literal_got":
                    return "literal_got", chain, {
                        "literal_at": f"{lit_addr:08x}",
                        "value": f"{value:08x}"}
                return "literal_other", chain, {
                    "literal_at": f"{lit_addr:08x}",
                    "value": f"{value:08x}" if value is not None else None}
            # carga de memoria [base, #off] / [base, reg]
            operand = ins.operands[1]
            mem = operand.mem
            if mem.base == 0:
                return "blocked_decode", chain, {"at": f"{pc:08x}"}
            base_reg = ins.reg_name(mem.base)
            if base_reg == "pc":
                # LDR reg, [PC, idx]: idioma GOT -- rastreia o INDICE.
                idx = (ins.reg_name(mem.index)
                       if mem.index != 0 else None)
                if idx is None:
                    return "blocked_decode", chain, {"at": f"{pc:08x}"}
                if depth >= MAX_TRACE_DEPTH:
                    return "blocked_depth", chain, {"index": idx}
                sub_prov, sub_chain, sub_detail = trace_register(
                    ins_map, func_start, ins.address, idx, elf, stream,
                    data_ranges, depth + 1)
                chain = sub_chain + chain
                return "pc_indexed:" + sub_prov, chain, {
                    "index": idx, "detail": sub_detail}
            if depth >= MAX_TRACE_DEPTH:
                return "blocked_depth", chain, {"base": base_reg}
            sub_prov, sub_chain, sub_detail = trace_register(
                ins_map, func_start, ins.address, base_reg, elf, stream,
                data_ranges, depth + 1)
            chain = sub_chain + chain
            return ("mem_via_base:" + sub_prov, chain,
                    {"base": base_reg, "offset": mem.disp,
                     "base_detail": sub_detail})
        if ins.id in ALU_INS_IDS:
            src = None
            for op in ins.operands[1:]:
                if op.type == ARM_OP_REG:
                    src = ins.reg_name(op.reg)
                    break
            if src is None:
                for op in ins.operands[1:]:
                    if op.type == ARM_OP_IMM:
                        return "immediate", chain, {
                            "value": f"{op.imm & 0xffffffff:08x}"}
                return "blocked_decode", chain, {"at": f"{pc:08x}"}
            if depth >= MAX_TRACE_DEPTH:
                return "blocked_depth", chain, {"src": src}
            sub_prov, sub_chain, sub_detail = trace_register(
                ins_map, func_start, ins.address, src, elf, stream,
                data_ranges, depth + 1)
            chain = sub_chain + chain
            return sub_prov, chain, {"via": src, "detail": sub_detail}
        # definicao por instrucao nao modelada (ex.: MUL, LDRB, STR...)
        return "blocked_decode", chain, {"at": f"{pc:08x}", "ins": text}
    if pc < func_start:
        if reg in ("r0", "r1", "r2", "r3"):
            return "entry_argument", chain, {}
        return "entry_or_callee_saved", chain, {}
    return "blocked_decode", chain, {"at": f"{pc:08x}"}


def slice_site(site, ins_map, elf, stream, data_ranges):
    """Fatia um site indireto; devolve o registro de proveniencia."""
    addr = int(site["addr"], 16)
    interval = site["exidx_interval"]
    if interval is None:
        return {"site": site["addr"], "mnemonic": site["mnemonic"],
                "reg": site["reg"], "provenance": "no_exidx_interval",
                "chain": [], "detail": {}}
    func_start = int(interval[0], 16)
    prov, chain, detail = trace_register(ins_map, func_start, addr,
                                         site["reg"], elf, stream,
                                         data_ranges)
    return {"site": site["addr"], "mnemonic": site["mnemonic"],
            "reg": site["reg"], "provenance": prov,
            "chain": chain, "detail": detail}


# ---------------------------------------------------------------------------
# 5. checagem progressiva: carga GOT/deslocamento -> carga indexada -> BLX reg
# ---------------------------------------------------------------------------

def forward_check(elf, stream, text_bytes, text_base, text_end, intervals,
                  data_ranges, ins_map):
    """Toda carga ``LDR [pc]`` cujo literal e um DESLOCAMENTO ate um slot
    GOT (``(ins+8+valor)`` em ``.got``), e todo ``LDR reg, [pc, reg]``,
    seguidos, na mesma funcao, de carga indexada e ``BLX reg``."""
    got_lo, got_hi = data_ranges["got"]
    loads = []
    for addr in sorted(ins_map):
        ins = ins_map[addr]
        interval = enclosing_interval(intervals, addr)
        if interval is None:
            continue
        lit = literal_value(ins, elf, stream)
        if lit is not None:
            lit_addr, value = lit
            if value is not None:
                slot = (addr + 8 + value) & 0xFFFFFFFF
                if got_lo <= slot < got_hi:
                    loads.append({
                        "load_site": f"{addr:08x}", "kind": "got_offset",
                        "dest_reg": ins.reg_name(ins.operands[0].reg),
                        "literal_at": f"{lit_addr:08x}",
                        "offset_value": f"{value:08x}",
                        "got_slot": f"{slot:08x}",
                        "got_word": f"{vg.read_word_any(elf, stream, slot):08x}",
                        "interval": [f"{interval[0]:08x}",
                                     f"{interval[1]:08x}"]})
                    continue
        # LDR reg, [PC, idx]: carga via GOT por indice.
        if ins.id == ARM_INS_LDR and len(ins.operands) >= 2:
            operand = ins.operands[1]
            if (operand.type == ARM_OP_MEM and operand.mem.base != 0
                    and ins.reg_name(operand.mem.base) == "pc"
                    and operand.mem.index != 0):
                loads.append({
                    "load_site": f"{addr:08x}", "kind": "pc_indexed",
                    "dest_reg": ins.reg_name(ins.operands[0].reg),
                    "index_reg": ins.reg_name(operand.mem.index),
                    "interval": [f"{interval[0]:08x}",
                                 f"{interval[1]:08x}"]})
    matches = []
    for load in loads:
        start = int(load["load_site"], 16) + 4
        end = int(load["interval"][1], 16)
        reg = load["dest_reg"]
        indexed = None
        for pc in range(start, end, 4):
            ins = ins_map.get(pc)
            if ins is None:
                break
            if is_control_flow(ins):
                break
            if ins.id == ARM_INS_LDR and len(ins.operands) >= 2:
                operand = ins.operands[1]
                if (operand.type == ARM_OP_MEM and operand.mem.base != 0
                        and ins.reg_name(operand.mem.base) == reg):
                    indexed = {"addr": f"{pc:08x}",
                               "text": f"{ins.mnemonic} {ins.op_str}",
                               "dest": ins.reg_name(ins.operands[0].reg)}
                    break
            if writes_reg(ins, reg):
                break
        if indexed is None:
            continue
        blx = None
        for pc in range(int(indexed["addr"], 16) + 4, end, 4):
            ins = ins_map.get(pc)
            if ins is None:
                break
            if is_control_flow(ins):
                if (ins.id == ARM_INS_BLX and ins.operands
                        and ins.operands[0].type == ARM_OP_REG
                        and ins.reg_name(ins.operands[0].reg) == indexed["dest"]):
                    blx = f"{pc:08x}"
                break
            if writes_reg(ins, indexed["dest"]):
                break
        if blx is not None:
            matches.append({"load": load, "indexed_load": indexed,
                            "blx_site": blx})
    return {"got_loads": len(loads), "loads": loads, "matches": matches}

# ---------------------------------------------------------------------------
# 5b. Resolucao de despacho GOT (padrao libvorbis)
# ---------------------------------------------------------------------------

GOT_ARRAY_SYMBOLS = ("_mapping_P", "_floor_P", "_residue_P")


def got_arrays(elf):
    """``{nome: {addr, size, elements}}`` para os arrays de despacho."""
    dynsym = elf.get_section_by_name(".dynsym")
    out = {}
    if dynsym is None:
        return out
    for sym in dynsym.iter_symbols():
        if sym["st_info"]["type"] != "STT_OBJECT":
            continue
        if sym.name in GOT_ARRAY_SYMBOLS and int(sym["st_size"]) > 0:
            addr, size = int(sym["st_value"]), int(sym["st_size"])
            out[sym.name] = {"addr": f"{addr:08x}", "size": size,
                             "elements": size // 4}
    return out


def _read_word(elf, stream, addr):
    return vg.read_word_any(elf, stream, addr)


class Expr:
    """Expressao simbolica pequena.

    kinds: 'int' (valor concreto, ``value``); 'array' (elemento de um
    array em ``value``, indice de runtime, ``disp`` = shift LSL);
    'array_field' (campo ``disp`` de um elemento do array em ``value``,
    ``base`` = shift LSL do indice); 'mem' (``*(base+disp)`` nao
    resolvido); 'unknown'.
    """

    def __init__(self, kind, value=None, base=None, disp=0):
        self.kind = kind
        self.value = value
        self.base = base
        self.disp = disp

    def __repr__(self):
        if self.kind == "int":
            return f"{self.value:#x}"
        if self.kind == "array":
            return f"array[{self.value:#x}]<<{self.disp}"
        if self.kind == "array_field":
            return f"array[{self.value:#x}]+{self.disp:#x}"
        if self.kind == "mem":
            return f"Mem({self.base!r}+{self.disp:#x})"
        return "?"


def _index_shift(operand):
    """Deslocamento do registrador de indice de um operando MEM.

    Capstone expoe o ``lsl #n`` do indice em ``operand.shift``
    (``(tipo, valor)``); ``mem.scale`` e sempre 1 e ``mem.lshift`` e
    sempre 0 no ARM -- usa-los como deslocamento (como a v2 fazia)
    calcula o endereco errado (0x8e6f0 lia 0x3440e0 em vez de 0x345f1c).
    Devolve o valor do LSL (0 sem deslocamento) ou None para outro
    tipo de deslocamento (nao modelado).
    """
    from capstone.arm import ARM_SFT_LSL
    shift = getattr(operand, "shift", None)
    if shift is None:
        return 0
    stype, value = shift.type, shift.value
    if stype == 0:  # ARM_SFT_INVALID: sem deslocamento
        return 0
    if stype == ARM_SFT_LSL:
        return value
    return None


def _resolve_frame_slot(ins_map, func_start, ldr_addr, base_reg, disp,
                        elf, stream, depth=0):
    """Valor do slot ``[base_reg, #disp]`` lido em ``ldr_addr``.

    O endereco do slot (p. ex. ``fp - 0x50``) nao e concreto: ``fp`` e um
    ponteiro de quadro. Mas o VALOR do slot e conhecido quando o ``STR``
    mais recente para o mesmo ``(base_reg, disp)`` esta no prefixo
    retilineo de entrada da funcao (nenhuma instrucao de controle
    entre a entrada e o STR): nesse caso o STR domina o LDR, pois a
    funcao tem uma unica entrada e todo caminho ate o LDR passa pelo
    prologo. Desvios no meio do caminho sao transparentes para o slot
    (nao o reescrevem nem mudam a base); qualquer escrita em
    ``base_reg`` entre o STR e o LDR, ou um STR fora do prefixo de
    entrada, aborta. Devolve ``(Expr, chain)`` ou ``(None, [])``. O
    limite de profundidade e o mesmo de ``_resolve_reg`` (8): o slot e
    chamado a profundidade 5 nas cadeias de 0x8e744/0x8ea78, e a fonte
    do STR resolve a profundidade 6-8.
    """
    if depth > 8:
        return None, []
    chain = []
    pc = ldr_addr - 4
    steps = 0
    while pc >= func_start and steps < MAX_SLICE_STEPS:
        ins = ins_map.get(pc)
        if ins is None:
            return None, []
        # Desvios sao transparentes para o slot: nao o reescrevem nem
        # mudam a base. O que importa e o STR mais recente e se ele
        # domina o LDR (verificado abaixo, no prefixo de entrada).
        if ins.id == ARM_INS_STR and len(ins.operands) >= 2:
            op = ins.operands[1]
            if op.type == ARM_OP_MEM and op.mem.base != 0 \
                    and not ins.writeback and op.mem.index == 0 \
                    and ins.reg_name(op.mem.base) == base_reg \
                    and op.mem.disp == disp:
                # O STR domina o LDR so se estiver no prefixo de
                # entrada (nenhum controle entre a entrada e ele).
                for p2 in range(func_start, ins.address, 4):
                    prev = ins_map.get(p2)
                    if prev is not None and is_control_flow(prev):
                        return None, []
                src = ins.reg_name(ins.operands[0].reg)
                step = {"addr": f"{ins.address:08x}",
                        "text": f"{ins.mnemonic} {ins.op_str}",
                        "frame_slot": f"[{base_reg}, #{disp:#x}]",
                        "frame_slot_entry_prefix": True}
                expr, sub = _resolve_reg(
                    ins_map, func_start, ins.address, src, elf, stream,
                    depth + 1)
                if expr.kind != "int":
                    return None, []
                return expr, sub + [step] + chain
        if writes_reg(ins, base_reg):
            return None, []
        pc -= 4
        steps += 1
    return None, []


def _resolve_reg(ins_map, func_start, site_addr, reg, elf, stream, depth=0):
    """Resolve o valor de ``reg`` imediatamente antes de ``site_addr``.

    Devolve ``(Expr, chain)``. Desvios condicionais PARA FRENTE alem do
    site sao atravessados quando nenhum desvio direto cai no trecho.
    O indice de runtime (tipo de chao/mapeamento/residuo) nao precisa ser
    concreto: uma carga indexada sobre base concreta vira ``array``, e a
    carga do campo sobre ela vira ``array_field`` -- o que basta para o
    despacho GOT.
    """
    chain = []
    if depth > 8:
        return Expr("unknown"), chain
    pc = site_addr - 4
    steps = 0
    while pc >= func_start and steps < MAX_SLICE_STEPS:
        ins = ins_map.get(pc)
        if ins is None:
            return Expr("unknown"), chain
        if ins.id in (ARM_INS_BL, ARM_INS_BLX) and ins.operands \
                and ins.operands[0].type == ARM_OP_IMM:
            if reg == "r0":
                chain.append({"addr": f"{ins.address:08x}",
                              "text": f"{ins.mnemonic} {ins.op_str}"})
                return Expr("unknown"), chain
            if reg in ("r1", "r2", "r3", "ip", "lr"):
                return Expr("unknown"), chain
            pc -= 4
            steps += 1
            continue
        if is_control_flow(ins):
            if ins.id == ARM_INS_B and is_conditional(ins) \
                    and ins.operands and ins.operands[0].type == ARM_OP_IMM:
                target = ins.operands[0].imm & 0xFFFFFFFF
                if target > site_addr:
                    incoming, _at, _tgt = _incoming_jump_into_span(
                        ins_map, func_start, pc, site_addr)
                    if not incoming:
                        chain.append({"addr": f"{ins.address:08x}",
                                      "text": f"{ins.mnemonic} {ins.op_str}",
                                      "crossed_forward_branch": True})
                        pc -= 4
                        steps += 1
                        continue
            return Expr("unknown"), chain
        if not writes_reg(ins, reg):
            pc -= 4
            steps += 1
            continue
        step = {"addr": f"{ins.address:08x}",
                "text": f"{ins.mnemonic} {ins.op_str}"}
        chain.append(step)
        if ins.id in (ARM_INS_LDM, ARM_INS_POP):
            return Expr("unknown"), chain
        if ins.id == ARM_INS_LDR:
            lit = literal_value(ins, elf, stream)
            if lit is not None:
                lit_addr, value = lit
                step["literal_at"] = f"{lit_addr:08x}"
                step["literal_value"] = (f"{value:08x}"
                                         if value is not None else None)
                return Expr("int", value), chain
            operand = ins.operands[1]
            mem = operand.mem
            if mem.base == 0:
                return Expr("unknown"), chain
            base_reg = ins.reg_name(mem.base)
            index_reg = (ins.reg_name(mem.index)
                         if mem.index != 0 else None)
            shift = _index_shift(operand)
            if base_reg == "pc":
                # LDR reg, [PC, idx]: endereco = (ins+8) + valor(idx).
                if index_reg is None:
                    return Expr("unknown"), chain
                idx_expr, sub = _resolve_reg(
                    ins_map, func_start, ins.address, index_reg, elf, stream,
                    depth + 1)
                chain = sub + chain
                if idx_expr.kind != "int":
                    return Expr("unknown"), chain
                slot = (ins.address + 8 + idx_expr.value) & 0xFFFFFFFF
                word = _read_word(elf, stream, slot)
                if word is None:
                    return Expr("unknown"), chain
                step["got_slot"] = f"{slot:08x}"
                step["got_value"] = f"{word:08x}"
                return Expr("int", word), chain
            base_expr, sub = _resolve_reg(
                ins_map, func_start, ins.address, base_reg, elf, stream,
                depth + 1)
            chain = sub + chain
            if base_expr.kind == "array":
                # LDR reg, [elemento-do-array, #campo]: o indice de
                # runtime nao importa, so a base do array e o campo.
                # O passo do array (base) viaja junto para a enumeracao.
                if index_reg is not None:
                    return Expr("unknown"), chain
                step["symbolic"] = repr(Expr(
                    "array_field", base_expr.value, base=base_expr.disp,
                    disp=mem.disp))
                return Expr("array_field", base_expr.value,
                            base=base_expr.disp, disp=mem.disp), chain
            if base_expr.kind != "int":
                if index_reg is None:
                    # Base nao concreta (ponteiro de quadro): o valor
                    # pode estar no slot [base, #disp] escrito antes.
                    slot_expr, slot_chain = _resolve_frame_slot(
                        ins_map, func_start, ins.address, base_reg,
                        mem.disp, elf, stream, depth + 1)
                    if slot_expr is not None:
                        chain = slot_chain + chain
                        step["symbolic"] = repr(slot_expr)
                        return slot_expr, chain
                return Expr("mem", base=base_expr, disp=mem.disp), chain
            addr = (base_expr.value + mem.disp) & 0xFFFFFFFF
            if index_reg is not None:
                idx_expr, sub2 = _resolve_reg(
                    ins_map, func_start, ins.address, index_reg, elf, stream,
                    depth + 1)
                chain = sub2 + chain
                if idx_expr.kind != "int" or shift is None:
                    if shift is None:
                        # Deslocamento nao-LSL: nao ha modelo de array.
                        return Expr("mem", base=Expr("int", addr),
                                    disp=0), chain
                    # Indice de runtime sobre base concreta: elemento
                    # de um array enraizado em addr.
                    step["symbolic"] = repr(Expr("array", addr, disp=shift))
                    return Expr("array", addr, disp=shift), chain
                addr = (addr + (idx_expr.value << shift)) & 0xFFFFFFFF
            word = _read_word(elf, stream, addr)
            if word is None:
                return Expr("unknown"), chain
            step["mem_addr"] = f"{addr:08x}"
            step["mem_value"] = f"{word:08x}"
            return Expr("int", word), chain
        if ins.id == ARM_INS_ADD and len(ins.operands) >= 3:
            # ADD reg, PC, src -> endereco concreto (base GOT).
            ops = ins.operands
            if (ops[1].type == ARM_OP_REG
                    and ins.reg_name(ops[1].reg) == "pc"
                    and ops[2].type == ARM_OP_REG):
                src_expr, sub = _resolve_reg(
                    ins_map, func_start, ins.address,
                    ins.reg_name(ops[2].reg), elf, stream, depth + 1)
                chain = sub + chain
                if src_expr.kind == "int":
                    return Expr("int", (ins.address + 8 + src_expr.value)
                                & 0xFFFFFFFF), chain
                return Expr("unknown"), chain
        if ins.id in ALU_INS_IDS:
            src = None
            for op in ins.operands[1:]:
                if op.type == ARM_OP_REG:
                    src = ins.reg_name(op.reg)
                    break
            if src is None:
                return Expr("unknown"), chain
            sub_expr, sub = _resolve_reg(
                ins_map, func_start, ins.address, src, elf, stream, depth + 1)
            chain = sub + chain
            return sub_expr, chain
        return Expr("unknown"), chain
    return Expr("unknown"), chain


def _targets_by_index(elf, stream, array_addr, array_len, field, stride=4):
    targets = []
    for idx in range(array_len):
        struct_addr = _read_word(elf, stream, array_addr + stride * idx)
        if struct_addr is None:
            targets.append({"index": idx, "struct": None, "target": None})
            continue
        target = _read_word(elf, stream, struct_addr + field)
        targets.append({"index": idx,
                        "struct": f"{struct_addr:08x}",
                        "target": (f"{target:08x}"
                                   if target is not None else None)})
    return targets


def resolve_dispatch(site, ins_map, elf, stream, arrays):
    """Resolve um site BLX reg do padrao GOT-despacho.

    Devolve ``{resolved, array, array_addr, array_len, field,
    targets_by_index, chain}``. ``targets_by_index`` lista, para cada
    indice valido do array (0..len-1), o alvo lido de struct+campo.
    """
    addr = int(site["addr"], 16)
    interval = site["exidx_interval"]
    if interval is None:
        return {"resolved": False, "reason": "no_exidx_interval"}
    func_start = int(interval[0], 16)
    expr, chain = _resolve_reg(ins_map, func_start, addr, site["reg"],
                               elf, stream)
    if expr.kind == "int":
        return {"resolved": True, "concrete_target": f"{expr.value:08x}",
                "array": None, "array_addr": None, "array_len": None,
                "field": None, "targets_by_index": [],
                "chain": chain}
    if expr.kind == "array_field":
        # O indice de runtime nao e concreto, mas a base do array e o
        # campo sao: enumera os alvos de todos os indices validos. O
        # passo do array e 1 << shift do indice (4 para `lsl #2`).
        array_addr, field = expr.value, expr.disp
        stride = 1 << (expr.base if expr.base is not None else 2)
        for name, info in arrays.items():
            if int(info["addr"], 16) == array_addr:
                return {"resolved": True, "array": name,
                        "array_addr": f"{array_addr:08x}",
                        "array_len": info["elements"],
                        "field": field, "field_hex": f"{field:#x}",
                        "array_stride": stride,
                        "targets_by_index": _targets_by_index(
                            elf, stream, array_addr, info["elements"],
                            field, stride),
                        "chain": chain}
        return {"resolved": False,
                "reason": (f"array base {array_addr:#x} is not a known "
                           "array"),
                "chain": chain}
    # Cadeia em ordem de execucao. O valor GOT (base do array) vem do
    # passo `ldr reg, [pc, reg]`; o campo vem do ULTIMO LDR da cadeia
    # (o que define o registrador do BLX): seu deslocamento em [base, #n]
    # -- ou 0 quando nao ha deslocamento (`ldr rX, [rY]`).
    got_value = None
    for step in chain:
        if "got_value" in step:
            got_value = int(step["got_value"], 16)
    if got_value is None:
        return {"resolved": False,
                "reason": "no GOT load resolved in chain",
                "chain": chain}
    array_name = array_addr = array_len = None
    for name, info in arrays.items():
        if int(info["addr"], 16) == got_value:
            array_name, array_addr = name, got_value
            array_len = info["elements"]
            break
    if array_name is None:
        return {"resolved": False,
                "reason": f"GOT value {got_value:#x} is not a known array",
                "chain": chain}
    field = None
    for step in reversed(chain):
        ins = ins_map.get(int(step["addr"], 16))
        if ins is None or ins.id != ARM_INS_LDR:
            continue
        operand = ins.operands[1]
        if operand.type == ARM_OP_MEM:
            field = operand.mem.disp
            break
    if field is None:
        return {"resolved": False, "reason": "field load not found",
                "chain": chain}
    return {"resolved": True, "array": array_name,
            "array_addr": f"{array_addr:08x}", "array_len": array_len,
            "field": field, "field_hex": f"{field:#x}",
            "targets_by_index": _targets_by_index(
                elf, stream, array_addr, array_len, field),
            "chain": chain}

# ---------------------------------------------------------------------------
# 6. microexecucao delimitada (Unicorn) dos despachos GOT resolvidos
# ---------------------------------------------------------------------------

def _map_page(uc, elf, stream, addr):
    """Mapeia a pagina de 4 KiB que contem ``addr`` com os bytes do ELF.

    Preenche com zero o que estiver fora de qualquer PT_LOAD: uma pagina
    pode comecar antes do fim de um segmento (p. ex. 0x343000, onde mora
    o struct mapping0_exportbundle lido pelo despacho 0x9ce64) sem que o
    segmento cubra a pagina inteira.
    """
    page = addr & ~0xFFF
    mapped_any = False
    for seg in elf.iter_segments():
        if seg["p_type"] != "PT_LOAD":
            continue
        start, offset, size = (int(seg["p_vaddr"]), int(seg["p_offset"]),
                               int(seg["p_filesz"]))
        lo, hi = max(page, start), min(page + 0x1000, start + size)
        if lo < hi:
            if not mapped_any:
                uc.mem_map(page, 0x1000, UC_PROT_ALL)
                mapped_any = True
            stream.seek(offset + lo - start)
            uc.mem_write(lo, stream.read(hi - lo))
    return mapped_any


def _reg_const(name):
    aliases = {"sb": 9, "sl": 10, "fp": 11, "ip": 12}
    if name == "sp":
        return UC_ARM_REG_SP
    if name == "lr":
        return UC_ARM_REG_LR
    if name == "pc":
        return UC_ARM_REG_PC
    if name in aliases:
        return UC_ARM_REG_R0 + aliases[name]
    if name.startswith("r") and name[1:].isdigit():
        return UC_ARM_REG_R0 + int(name[1:])
    raise PointerTableEdgesError(f"unknown reg {name}")


def emulate_dispatch_slice(elf, stream, spec):
    """Emula um trecho de despacho GOT ate o BLX (exclusive).

    ``spec``: ``{name, site, start, stop, read_reg, regs, mem_seeds,
    stack_seeds, expected}``. ``regs`` fixa registradores (sb/sl/fp/ip
    sao apelidos); ``mem_seeds`` escreve palavras em paginas de rascunho;
    ``stack_seeds`` escreve palavras em ``fp+off`` (fp = pilha). O BLX e
    qualquer chamada NUNCA executam. So e prova se os 4 variantes NZCV
    percorrem exatamente o trecho estatico e concordam no valor final.
    """
    import struct as _struct
    start, stop = spec["start"], spec["stop"]
    expected_path = list(range(start, stop + 4, 4))
    results = []
    for flags in NZCV_VARIANTS:
        uc = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        mapped = set()
        for addr in list(range(start, stop + 4, 4)) + [
                0x343000, 0x344000, 0x345000]:
            page = addr & ~0xFFF
            if page not in mapped:
                if not _map_page(uc, elf, stream, addr):
                    return False, {"reason": f"unmapped page {page:08x}"}
                mapped.add(page)
        uc.mem_map(STACK_BASE, 0x1000, UC_PROT_ALL)
        uc.mem_map(SCRATCH_BASE, 0x3000, UC_PROT_ALL)
        for addr, val in spec.get("mem_seeds", {}).items():
            uc.mem_write(addr, _struct.pack("<I", val))
        fp_val = spec["regs"].get("fp", STACK_BASE + 0xF00)
        for off, val in spec.get("stack_seeds", {}).items():
            uc.mem_write((fp_val + off) & 0xFFFFFFFF,
                         _struct.pack("<I", val))
        uc.reg_write(UC_ARM_REG_CPSR, 0x10 | flags)  # CPSR ANTES de SP
        uc.reg_write(UC_ARM_REG_SP, STACK_BASE + 0xF00)
        uc.reg_write(UC_ARM_REG_LR, 0x710000)
        for i in range(13):
            uc.reg_write(UC_ARM_REG_R0 + i, 0xDEAD0000 + i)
        for name, val in spec.get("regs", {}).items():
            uc.reg_write(_reg_const(name), val)
        visited, reads, writes = [], [], []

        def on_code(emu, pc, width, _):
            visited.append(pc)
            if pc == stop:
                emu.emu_stop()

        uc.hook_add(UC_HOOK_CODE, on_code)
        from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
        uc.hook_add(UC_HOOK_MEM_READ,
                    lambda e, t, a, s, v, u: reads.append((a, s)))
        uc.hook_add(UC_HOOK_MEM_WRITE,
                    lambda e, t, a, s, v, u: writes.append((a, s)))
        try:
            uc.emu_start(start, stop + 4, count=64, timeout=1000000)
        except Exception as exc:  # noqa: BLE001 - erro de emulacao e dado
            return False, {"reason": f"unicorn error: {exc}"}
        if visited != expected_path:
            return False, {"reason":
                           f"path differs: {[f'{p:08x}' for p in visited]}"}
        bad_writes = [w for w in writes
                      if not (STACK_BASE <= w[0] < STACK_BASE + 0x1000)]
        if bad_writes:
            return False, {"reason": f"writes outside stack: {bad_writes}"}
        if uc.reg_read(UC_ARM_REG_PC) != stop:
            return False, {"reason": "did not stop at the BLX site"}
        results.append({"flags": f"{flags:08x}",
                        "reg_value":
                            f"{uc.reg_read(_reg_const(spec['read_reg'])):08x}",
                        "mem_reads": [[f"{a:08x}", s] for a, s in reads],
                        "stack_writes": [[f"{a:08x}", s] for a, s in writes]})
    values = {r["reg_value"] for r in results}
    if len(values) != 1:
        return False, {"reason": f"flag-dependent value: {sorted(values)}",
                       "cases": results}
    return True, {"reg_value": results[0]["reg_value"], "cases": results}


# Casos de microexecucao dos tres despachos-chave (trechos verificados por
# desmontagem; sementes = dados da instancia, tipo mapeamento/chao).
# S1/S2/S3: paginas de rascunho para os ponteiros da instancia.
_S1, _S2, _S3 = SCRATCH_BASE, SCRATCH_BASE + 0x1000, SCRATCH_BASE + 0x2000
MICRO_SPECS = [
    {"name": "9ce64-mapping-type0", "site": 0x9CE64, "start": 0x9CE3C,
     "stop": 0x9CE64, "read_reg": "r3",
     "regs": {"sb": _S1, "r8": _S3},
     "mem_seeds": {_S1 + 0x20: _S2, _S2 + 0x0C: 0,
                   _S3 + 0x120: 0, _S3 + 0x220: 0},
     "expected": "0008e634"},
    {"name": "9ce64-mapping-type1", "site": 0x9CE64, "start": 0x9CE3C,
     "stop": 0x9CE64, "read_reg": "r3",
     "regs": {"sb": _S1, "r8": _S3},
     "mem_seeds": {_S1 + 0x20: _S2, _S2 + 0x0C: 0,
                   _S3 + 0x120: 1, _S3 + 0x220: 0},
     "expected": "000960f0"},
    {"name": "8e744-floor-array", "site": 0x8E744, "start": 0x8E6E0,
     "stop": 0x8E704, "read_reg": "sb",
     "regs": {"fp": STACK_BASE + 0xF00},
     "stack_seeds": {-0x50: 0x347D58, -0x48: _S1},
     "expected": "00344930"},
    {"name": "8e744-floor-type0", "site": 0x8E744, "start": 0x8E73C,
     "stop": 0x8E744, "read_reg": "r2",
     "regs": {"sb": 0x344930, "lr": 0},
     "expected": "00088d70"},
    {"name": "8e744-floor-type1", "site": 0x8E744, "start": 0x8E73C,
     "stop": 0x8E744, "read_reg": "r2",
     "regs": {"sb": 0x344930, "lr": 1},
     "expected": "000898c8"},
    {"name": "8ea78-floor-array", "site": 0x8EA78, "start": 0x8EA20,
     "stop": 0x8EA3C, "read_reg": "r4",
     "regs": {"fp": STACK_BASE + 0xF00},
     "stack_seeds": {-0x50: 0x347D58, -0x48: _S1},
     "expected": "00344930"},
    {"name": "8ea78-floor-type0", "site": 0x8EA78, "start": 0x8EA68,
     "stop": 0x8EA78, "read_reg": "ip",
     "regs": {"r4": 0x344930, "ip": 0, "r7": _S1},
     "mem_seeds": {_S1 + 0x04: 0},
     "expected": "000890ec"},
    {"name": "8ea78-floor-type1", "site": 0x8EA78, "start": 0x8EA68,
     "stop": 0x8EA78, "read_reg": "ip",
     "regs": {"r4": 0x344930, "ip": 1, "r7": _S1},
     "mem_seeds": {_S1 + 0x04: 0},
     "expected": "0008946c"},
]


# ---------------------------------------------------------------------------
# 7. alcance do chamador (descida do proprio classificador) e vereditos
# ---------------------------------------------------------------------------

def classifier_assumed_reached(binary_path, repo_root):
    """Conjunto de enderecos alcancados pela descida recursiva do
    classificador (``assume_call_return=True``), a mesma que gera
    ``code_reached_assuming_call_return``."""
    from elftools.elf.elffile import ELFFile
    inventory = (Path(repo_root) / "FFT_Android_Mod/docs"
                 / "RE_FUNCTION_INVENTORY.csv")
    entries = vg.baseline.get_entries(inventory)
    data = Path(binary_path).read_bytes()
    elf = ELFFile(__import__("io").BytesIO(data))
    text = elf.get_section_by_name(".text")
    base, tdata = int(text["sh_addr"]), text.data()
    lo, hi = base, base + len(tdata)

    def read_word(pc):
        off = pc - base
        return tdata[off:off + 4] if 0 <= off <= len(tdata) - 4 else None

    md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    md.detail = True
    assumed, _ = sc.descend(read_word, lo, hi, entries, md, True)
    return assumed, read_word, lo, hi, md


def build(binary_path, repo_root):
    repo_root = Path(repo_root)
    classification_path = (repo_root / "FFT_Android_Mod/docs/re-results"
                           / "B01_SOURCE_CLASSIFICATION.json")
    gap_path = (repo_root / "FFT_Android_Mod/docs/re-results"
                / "B01_GAP_EXIDX_OWNERS.json")
    classification = json.loads(classification_path.read_text())
    gap_report = json.loads(gap_path.read_text())
    _, stream, elf, sha = load_elf(binary_path)
    try:
        vtable = vg.build(binary_path)
        relocs = vg.collect_r_arm_relative(elf, stream)
        uniq = uniqueness(relocs)
        intervals = exidx_intervals(elf)
        text_base, text_bytes = read_text(elf, stream)
        _, text_end = section_range(elf, ".text")
        data_ranges = {
            "datarelro.local": section_range(elf, ".data.rel.ro.local"),
            "datarelro": section_range(elf, ".data.rel.ro"),
            "got": section_range(elf, ".got"),
        }
        neighbors = neighbor_status(classification, intervals,
                                    vtable["table"]["slots"])
        arm_sites, ins_map = arm_indirect_sweep(
            elf, stream, text_bytes, text_base, text_end, intervals)
        thumb_sites = thumb_indirect_sweep(elf, stream, text_bytes,
                                           text_base, text_end)
        funcs = dynsym_funcs(elf)
        for site in arm_sites:
            site["enclosing_dynsym"] = enclosing_dynsym(
                funcs, int(site["addr"], 16))
        slices = []
        for site in arm_sites:
            slices.append(slice_site(site, ins_map, elf, stream, data_ranges))
        forward = forward_check(elf, stream, text_bytes, text_base, text_end,
                                intervals, data_ranges, ins_map)
        arrays = got_arrays(elf)
        # Resolucao GOT de TODOS os sites BLX reg: o resolvedor faz o
        # proprio rastreio (inclui slots de quadro), sem depender da
        # cadeia generica, que para antes dos literais GOT.
        dispatch = []
        for site in arm_sites:
            if site["mnemonic"] != "blx":
                continue
            res = resolve_dispatch(site, ins_map, elf, stream, arrays)
            res["site"] = site["addr"]
            res["reg"] = site["reg"]
            res["caller_dynsym"] = site.get("enclosing_dynsym")
            dispatch.append(res)
        # Alcance: descida do classificador + descidas locais.
        assumed, read_word, lo, hi, md = classifier_assumed_reached(
            binary_path, repo_root)
        for site in arm_sites:
            site["caller_reached"] = int(site["addr"], 16) in assumed
        # Microexecucao dos despachos-chave (com checagem do resolvedor).
        resolved_by_site = {d["site"]: d for d in dispatch if d["resolved"]}
        micro = []
        for spec in MICRO_SPECS:
            site_hex = f"{spec['site']:08x}"
            res = resolved_by_site.get(site_hex)
            if res is None:
                raise PointerTableEdgesError(
                    f"micro spec {spec['name']}: site {site_hex} not resolved")
            ok, result = emulate_dispatch_slice(elf, stream, spec)
            got = result.get("reg_value") if ok else None
            micro.append({"name": spec["name"], "site": site_hex,
                          "read_reg": spec["read_reg"],
                          "expected": spec["expected"],
                          "ran": bool(ok), "matched": got == spec["expected"],
                          "result": result,
                          "dispatch": {"array": res.get("array"),
                                       "field": res.get("field"),
                                       "targets_by_index":
                                           res.get("targets_by_index")}})
            if not ok or got != spec["expected"]:
                raise PointerTableEdgesError(
                    f"micro spec {spec['name']}: expected "
                    f"{spec['expected']}, got {got} ({result})")
        # Arestas provadas: diretas (site em codigo alcancado) e transitivas
        # (site dentro de funcao ja provada, alcancavel da entrada dela).
        proven_functions = {}
        direct_edges = []
        for res in dispatch:
            if not res.get("resolved"):
                continue
            site_addr = int(res["site"], 16)
            if site_addr not in assumed:
                continue
            for t in res.get("targets_by_index", []):
                if t["target"] is None:
                    continue
                tgt = int(t["target"], 16)
                if tgt not in TARGET_FUNCTIONS:
                    continue
                edge = {"site": res["site"], "reg": res["reg"],
                        "caller_dynsym": res.get("caller_dynsym"),
                        "array": res["array"], "field": res["field"],
                        "index": t["index"], "target": t["target"],
                        "kind": "direct"}
                direct_edges.append(edge)
                proven_functions.setdefault(tgt, edge)
        local_cache = {}
        changed, rounds = True, 0
        while changed and rounds < 3:
            changed, rounds = False, rounds + 1
            for func, edge in list(proven_functions.items()):
                if func not in local_cache:
                    interval = enclosing_interval(intervals, func)
                    if interval is None:
                        continue
                    local, _ = sc.descend(read_word, interval[0],
                                          interval[1], [{"start": func}],
                                          md, False)
                    local_cache[func] = local
                local = local_cache[func]
                for res in dispatch:
                    if not res.get("resolved"):
                        continue
                    site_addr = int(res["site"], 16)
                    if site_addr not in local or site_addr in assumed:
                        continue
                    for t in res.get("targets_by_index", []):
                        if t["target"] is None:
                            continue
                        tgt = int(t["target"], 16)
                        if tgt in TARGET_FUNCTIONS \
                                and tgt not in proven_functions:
                            proven_functions[tgt] = {
                                "site": res["site"], "reg": res["reg"],
                                "caller_dynsym": res.get("caller_dynsym"),
                                "array": res["array"], "field": res["field"],
                                "index": t["index"], "target": t["target"],
                                "kind": "transitive",
                                "via_function": f"{func:08x}",
                                "via_edge": edge}
                            changed = True
        verdicts = []
        for row in classification["sources"]:
            # Sources still unreached_unresolved, plus any already carrying
            # this very issue's own reclassification (code_reached_indirect_
            # dispatch_proven_731): re-running this tool after the ledger has
            # absorbed its result must re-derive the same 32 verdicts.
            if row["classification"] not in ("unreached_unresolved", sc.INDIRECT_PROVEN):
                continue
            src = int(row["source_addr"], 16)
            if src == 0x2CA89C:  # caso #730, fora do escopo desta issue
                continue
            interval = enclosing_interval(intervals, src)
            func = interval[0] if interval else None
            edge = proven_functions.get(func) if func is not None else None
            if edge is not None:
                verdicts.append({"source_addr": row["source_addr"],
                                 "target": row["target"],
                                 "function": f"{func:08x}",
                                 "verdict": "proven",
                                 "edge": edge})
            else:
                verdicts.append({"source_addr": row["source_addr"],
                                 "target": row["target"],
                                 "function": (f"{func:08x}"
                                              if func is not None else None),
                                 "verdict": "unresolved",
                                 "reason": ("no resolved GOT dispatch edge "
                                            "to the containing function "
                                            "from reached code")})
        prov_counts = Counter(s["provenance"] for s in slices)
        return {
            "schema": SCHEMA,
            "issue": ISSUE,
            "original_elf_sha256": sha,
            "table_reverified": {
                "start": vtable["table"]["start"],
                "end": vtable["table"]["end"],
                "slot_count": vtable["table"]["slot_count"],
                "matches_committed_artifact": (
                    vtable == json.loads(
                        (repo_root / "FFT_Android_Mod/docs/re-results"
                         / "B01_VTABLE_GROUP_731.json").read_text())),
            },
            "uniqueness": uniq,
            "neighbors": neighbors,
            "got_arrays": arrays,
            "indirect_sweep": {
                "arm_sites_total": len(arm_sites),
                "arm_by_mnemonic": dict(Counter(s["mnemonic"]
                                                for s in arm_sites)),
                "arm_by_reg": dict(Counter(s["reg"] for s in arm_sites)),
                "arm_sites": arm_sites,
                "thumb_functions_scanned": len(thumb_functions(elf)),
                "thumb_sites_total": len(thumb_sites),
                "thumb_by_mnemonic": dict(Counter(s["mnemonic"]
                                                  for s in thumb_sites)),
                "thumb_sites": thumb_sites,
            },
            "slices": slices,
            "slice_provenance_counts": dict(prov_counts),
            "forward_check": {
                "got_loads": forward["got_loads"],
                "matches": forward["matches"],
            },
            "dispatch_resolutions": dispatch,
            "dispatch_resolved_count": sum(
                1 for d in dispatch if d["resolved"]),
            "microexecution": {
                "cases": micro,
                "ran": len(micro),
                "matched": sum(1 for m in micro if m["matched"]),
                "notes": ("each case runs 4 NZCV variants; the BLX itself "
                          "and any call are never executed"),
            },
            "proven_edges": direct_edges + [
                e for f, e in proven_functions.items()
                if e.get("kind") == "transitive"],
            "proven_functions": {f"{f:08x}": e
                                 for f, e in proven_functions.items()},
            "verdicts": verdicts,
            "verdict_counts": dict(Counter(v["verdict"] for v in verdicts)),
            "classification_unchanged": {
                # Sum across both classes: stays 33 even once the ledger has
                # applied this issue's own reclassification (32 of the 33
                # moved from unreached_unresolved to code_reached_indirect_
                # dispatch_proven_731), so this field still proves no OTHER
                # route newly explains any of these 33 sources.
                "unreached_unresolved": (
                    classification["class_counts"].get("unreached_unresolved", 0)
                    + classification["class_counts"].get(sc.INDIRECT_PROVEN, 0)),
                "total_sources": classification["total_sources"],
                "gap_owners_total": sum(
                    o["sources"] for o in gap_report["owners"]),
            },
        }
    finally:
        stream.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary")
    parser.add_argument("--repo-root", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    repo_root = args.repo_root
    if repo_root is None:
        # binary = <repo>/FFT_Android_Mod/src/lib/armeabi/libgl2jni.so
        repo_root = Path(args.binary).resolve().parents[4]
    result = build(args.binary, repo_root)
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.write_text(text)
    else:
        print(text, end="")
    print(f"B01_731_ARM_SITES={result['indirect_sweep']['arm_sites_total']}")
    print(f"B01_731_THUMB_SITES={result['indirect_sweep']['thumb_sites_total']}")
    print(f"B01_731_GOT_LOADS={result['forward_check']['got_loads']}")
    print(f"B01_731_FORWARD_MATCHES={len(result['forward_check']['matches'])}")
    print(f"B01_731_DISPATCH_RESOLVED={result['dispatch_resolved_count']}")
    print(f"B01_731_MICRO_RAN={result['microexecution']['ran']}")
    print(f"B01_731_MICRO_MATCHED={result['microexecution']['matched']}")
    print(f"B01_731_PROVEN_FUNCTIONS={sorted(result['proven_functions'])}")
    print(f"B01_731_VERDICTS={json.dumps(result['verdict_counts'], sort_keys=True)}")


if __name__ == "__main__":
    main()
