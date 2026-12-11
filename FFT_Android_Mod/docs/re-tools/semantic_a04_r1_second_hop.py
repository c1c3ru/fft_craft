#!/usr/bin/env python3
"""A04: second-hop R1 provenance for the 9 original A32 direct-call edges.

Hop 1 (semantic_a04_r1_upstream.py) found, for the 18 downstream b6620
callsites whose R1 traces to an incoming ABI argument, which original
functions call that owner directly via A32 BL (9 edges across 7 owners).
This module reuses the SAME bounded backward use-def walk already proven
for hop 1 (semantic_a04_r1_sources.last_derived_definition), applied at
each hop-1 caller's own call site, to classify what feeds the matching
argument register there. No new proof technique, no CFG/alias/JNI claim,
no length or NUL bound. A result is always a candidate.
"""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM, CS_MODE_ARM
from elftools.elf.elffile import ELFFile
from elftools.elf.sections import SymbolTableSection

import semantic_evidence
from semantic_a04_714a0_slot import SHA
from semantic_a04_r1_sources import MAX_LOOKBACK_BYTES, last_derived_definition
from semantic_a04_r1_upstream import one_hop


def elf_function_symbols(binary):
    """All sized STT_FUNC symbols, thumb bit cleared. Static metadata only."""
    symbols = []
    with binary.open("rb") as fh:
        elf = ELFFile(fh)
        for sec in elf.iter_sections():
            if not isinstance(sec, SymbolTableSection):
                continue
            for sym in sec.iter_symbols():
                if sym["st_info"]["type"] != "STT_FUNC":
                    continue
                addr = int(sym["st_value"]) & ~1
                size = int(sym["st_size"])
                if size:
                    symbols.append((addr, addr + size, sym.name))
    return symbols


def owning_symbols(symbols, pc):
    return [s for s in symbols if s[0] <= pc < s[1]]


def disassemble_to_call(binary, symbols, call_pc, target_addr):
    """Linear A32 slice from the call site's owning symbol up to the call.

    Mirrors semantic_a04_r1_sources.disassemble_to_site but for an
    arbitrary caller/target pair instead of the fixed b6620 entrypoint.
    """
    candidates = owning_symbols(symbols, call_pc)
    begin = max((s[0] for s in candidates), default=max(0, call_pc - 0x180))
    truncated = False
    if call_pc - begin > MAX_LOOKBACK_BYTES:
        begin = call_pc - MAX_LOOKBACK_BYTES
        truncated = True
    if begin % 4 != call_pc % 4:
        raise ValueError("Nonaligned A32 symbolic beginning")
    data = semantic_evidence.read_function(binary, begin, call_pc - begin + 4)
    decoder = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    instructions = list(decoder.disasm(data, begin))
    expected_op = f"#0x{target_addr:x}"
    verified = bool(instructions and instructions[-1].address == call_pc
                     and instructions[-1].mnemonic == "bl"
                     and instructions[-1].op_str == expected_op)
    if not verified:
        return [], {"complete_to_callsite": False, "truncated": truncated,
                     "owner_start": f"{begin:08x}",
                     "reason": "linear_disassembly_did_not_reach_expected_BL"}
    out = [{"pc": f"{i.address:08x}", "mnemonic": i.mnemonic,
            "operands": i.op_str, "hex": i.bytes.hex()} for i in instructions]
    return out, {"complete_to_callsite": True, "truncated": truncated,
                 "owner_start": f"{begin:08x}", "instruction_count": len(out),
                 "reason": "linear_A32_not_reachable_CFG"}


def second_hop(binary):
    if hashlib.sha256(binary.read_bytes()).hexdigest() != SHA:
        raise ValueError("Original A04 ELF SHA changed")
    hop1 = one_hop(binary)
    symbols = elf_function_symbols(binary)
    edges = []
    for rec in hop1["records"]:
        register = rec["source_abi_register"]
        for caller in rec["sample_upstream_callers"]:
            call_pc = int(caller["pc"], 16)
            target_addr = int(caller["target"], 16)
            stream, scope = disassemble_to_call(binary, symbols, call_pc, target_addr)
            caller_symbols = owning_symbols(symbols, call_pc)
            trace = (last_derived_definition(stream[:-1], register=register) if stream
                     else {"kind": "undecodable_context", "terminal": "unknown",
                           "steps": [], "flags": ["no_linear_disassembly"],
                           "no_length_or_nul_proof": True})
            edges.append({
                "downstream_callsite": rec["downstream_callsite"],
                "hop1_call_pc": caller["pc"],
                "hop1_target_function": caller["target"],
                "argument_register": register,
                "caller_owner_symbols": [{"name": n, "start": f"{s:08x}", "end": f"{e:08x}"}
                                          for s, e, n in caller_symbols],
                "caller_scope": scope,
                "hop2_trace": trace,
                "candidate_source_kind": trace["kind"],
                "max_content_bytes_proven": None,
                "nul_within_first_260_bytes_proven": False,
                "path_reachability_proven": False,
                "status": "unresolved",
            })
    if len(edges) != hop1["total_source_to_function_a32_edges"]:
        raise ValueError("Second-hop edge count diverged from hop-1 edge total "
                          "(sample_upstream_callers may have been truncated)")
    kinds = dict(sorted(Counter(e["candidate_source_kind"] for e in edges).items()))
    return {"schema": 1, "elf_sha256": SHA, "total_second_hop_edges": len(edges),
            "source_kinds": kinds, "edges": edges,
            "bounded_nul_sources_proven": 0,
            "global_reachability_verified": False,
            "new_certificates": 0}


def render_report(data):
    lines = ["# A04 — R1 second-hop provenance, 9 original A32 caller edges", "",
              "Conservative bounded linear use-def *candidates* one hop further",
              "upstream of the 18 ABI-argument b6620 callers. Not a CFG proof.",
              "Never infer NUL termination or a <=259-byte source from this trace.",
              "", "## Aggregates", "",
              "~~~json", json.dumps({"source_kinds": data["source_kinds"],
                "total": data["total_second_hop_edges"]}, indent=2), "~~~",
              "", "## Per-edge trace", ""]
    for row in data["edges"]:
        lines.append(f"### 0x{row['hop1_call_pc']} -> 0x{row['hop1_target_function']}"
                      f" (downstream 0x{row['downstream_callsite']}, reg {row['argument_register']})")
        lines.append("Caller owner: " +
                      ", ".join(x["name"] for x in row["caller_owner_symbols"]))
        lines.append("Candidate: " + row["candidate_source_kind"] +
                      " / terminal " + str(row["hop2_trace"]["terminal"]))
        for step in row["hop2_trace"]["steps"]:
            lines.append(f"- 0x{step['pc']}: {step['mnemonic']} {step['operands']}")
        lines.append("NUL <=259 bytes: **not demonstrated**.")
        lines.append("")
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--binary", required=True, type=Path)
    p.add_argument("--checkpoint", required=True, type=Path)
    p.add_argument("--report", required=True, type=Path)
    a = p.parse_args()
    data = second_hop(a.binary)
    content = json.dumps(data, indent=2, sort_keys=True) + "\n"
    a.checkpoint.parent.mkdir(parents=True, exist_ok=True)
    if a.checkpoint.exists() and a.checkpoint.read_text(encoding="utf-8") != content:
        raise ValueError("A04 second-hop checkpoint drift")
    a.checkpoint.write_text(content, encoding="utf-8")
    a.report.parent.mkdir(parents=True, exist_ok=True)
    a.report.write_text(render_report(data), encoding="utf-8")
    print("A04_R1_HOP2_TOTAL=" + str(data["total_second_hop_edges"]))
    print("A04_R1_HOP2_KINDS=" + json.dumps(data["source_kinds"], sort_keys=True))
    for row in data["edges"]:
        print("A04_R1_HOP2_EDGE=" + row["hop1_call_pc"] + "->" + row["hop1_target_function"] +
              " reg=" + row["argument_register"] + " kind=" + row["candidate_source_kind"])
    print("A04_R1_HOP2_BOUNDED_NUL_PROVEN=0")
    print("A04_R1_HOP2_NEW_CERTIFICATES=0")


if __name__ == "__main__":
    main()
