#!/usr/bin/env python3
"""
ECE342 Project 3 - Option 2: Automated Fault-Injection Generator (Member 4 - Ali)
Generates single-shot XOR fault-injected .asm files for Bit 0 (0x00000001) and
Bit 31 (0x80000000) across ALL 4 clean baselines + ALL 9 protected files.

Reads directly from:
    ../01_Baseline/  (bubble_sort.asm, fibonacci.asm, array_checksum.asm, matrix_multiplication.asm)
    ../03_Protections/ (<program>__<protection>__clean.asm)

Writes directly to:
    ../02_Fault_Injection/<program>__<protection>__<FI-TARGET>__<bit0|bit31>.asm

Uses $k0/$k1 (unused by all 13 benchmark/protected files) + a .data flag word
`fi_done_flag: .word 0` so each injection is strictly single-shot and never
clobbers any program or shadow register.

Usage (run from 04_Automation_and_Data/):
    python generate_fi.py
    python run_experiments.py --scan-dir ..
    python update_excel_from_csv.py --csv raw_results.csv --xlsx experiment_results.xlsx
    python analyze_and_plot.py
"""
from __future__ import annotations
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent
BASE_DIR = ROOT / "01_Baseline"
PROT_DIR = ROOT / "03_Protections"
OUT_DIR = ROOT / "02_Fault_Injection"

MASKS = {
    "bit0": "0x00000001",
    "bit31": "0x80000000",
}

def fi_reg(reg: str, mask: str, tag: str) -> str:
    return (
        f"    # --- FI ({tag}: {reg} ^= {mask}) ---\n"
        f"    lw $k0, fi_done_flag\n"
        f"    bne $k0, $zero, fi_skip_{tag}\n"
        f"    li $k0, 1\n"
        f"    sw $k0, fi_done_flag\n"
        f"    li $k1, {mask}\n"
        f"    xor {reg}, {reg}, $k1\n"
        f"fi_skip_{tag}:\n"
    )

def fi_mem(ptr_reg: str, mask: str, tag: str) -> str:
    return (
        f"    # --- FI ({tag}: mem[0({ptr_reg})] ^= {mask}) ---\n"
        f"    lw $k0, fi_done_flag\n"
        f"    bne $k0, $zero, fi_skip_{tag}\n"
        f"    li $k0, 1\n"
        f"    sw $k0, fi_done_flag\n"
        f"    lw $k0, 0({ptr_reg})\n"
        f"    li $k1, {mask}\n"
        f"    xor $k0, $k0, $k1\n"
        f"    sw $k0, 0({ptr_reg})\n"
        f"fi_skip_{tag}:\n"
    )

def ensure_flag(src: str) -> str:
    if "fi_done_flag:" in src:
        return src
    return re.sub(r"(\.data\s*\n)", r"\1fi_done_flag: .word 0\n", src, count=1)

# Each entry: (FI-TARGET name, anchor regex in line, mode, register, insert_before)
TARGETS = {
    "bubble_sort": [
        ("FI-PTR",   r"add\s+\$t2,\s*\$s0,\s*\$t2.*FI-PTR",   "reg", "$t2", False),
        ("FI-DATA",  r"lw\s+\$t3,\s*0\(\$t2\).*FI-DATA",       "reg", "$t3", False),
        ("FI-INNER", r"addi\s+\$t1,\s*\$t1,\s*1.*FI-INNER",     "reg", "$t1", False),
        ("FI-OUTER", r"addi\s+\$t0,\s*\$t0,\s*1.*FI-OUTER",     "reg", "$t0", False),
        ("FI-RA",    r"jr\s+\$ra",                                  "reg", "$ra", True),
    ],
    "fibonacci": [
        ("FI-COUNTER", r"addi\s+\$t2,\s*\$t2,\s*1.*FI-COUNTER", "reg", "$t2", False),
        ("FI-ARITH",   r"add\s+\$t3,\s*\$t0,\s*\$t1.*FI-ARITH","reg", "$t3", False),
        ("FI-DATA",    r"move\s+\$t0,\s*\$t1",                   "reg", "$t0", False),
        ("FI-RA",      r"jr\s+\$ra",                               "reg", "$ra", True),
    ],
    "array_checksum": [
        ("FI-DATA",    r"lw\s+\$t0,\s*0\(\$s0\)",              "mem", "$s0", True),
        ("FI-ACCUM",   r"addu\s+\$s2,\s*\$s2,\s*\$t0.*FI-ACCUM","reg","$s2", False),
        ("FI-PTR",     r"addiu\s+\$s0,\s*\$s0,\s*4.*FI-PTR",    "reg", "$s0", False),
        ("FI-COUNTER", r"addiu\s+\$s1,\s*\$s1,\s*-1.*FI-COUNTER","reg","$s1", False),
        ("FI-RA",      r"jr\s+\$ra",                               "reg", "$ra", True),
    ],
    "matrix_multiplication": [
        ("FI-PTR",   r"addu\s+\$t2,\s*\$s0,\s*\$t1.*FI-PTR",   "reg", "$t2", False),
        ("FI-DATA",  r"lw\s+\$t5,\s*0\(\$t2\)",                "mem", "$t2", True),
        ("FI-ACCUM", r"addu\s+\$s6,\s*\$s6,\s*\$t7.*FI-ACCUM", "reg", "$s6", False),
        ("FI-INNER", r"addiu\s+\$s5,\s*\$s5,\s*1.*FI-INNER",    "reg", "$s5", False),
        ("FI-COL",   r"addiu\s+\$s4,\s*\$s4,\s*1.*FI-COL",      "reg", "$s4", False),
        ("FI-OUTER", r"addiu\s+\$s3,\s*\$s3,\s*1.*FI-OUTER",    "reg", "$s3", False),
        ("FI-RA",    r"jr\s+\$ra",                                 "reg", "$ra", True),
    ],
}

def find_baseline(prog: str) -> Path:
    matches = [p for p in BASE_DIR.rglob(f"{prog}.asm")]
    if not matches:
        raise FileNotFoundError(f"Baseline not found for {prog} in {BASE_DIR}")
    return matches[0]

def inject(src: str, pattern: str, mode: str, reg: str, insert_before: bool, mask: str, tag: str) -> str:
    rx = re.compile(pattern)
    lines = src.splitlines(keepends=True)
    # Match the LAST occurrence for jr $ra (procedure return) to avoid abft_encode/abft_verify
    matches = [i for i, ln in enumerate(lines) if rx.search(ln)]
    if not matches:
        raise ValueError(f"Anchor not found: {pattern}")
    idx = matches[-1] if "jr" in pattern else matches[0]
    snippet = fi_mem(reg, mask, tag) if mode == "mem" else fi_reg(reg, mask, tag)
    if insert_before:
        lines.insert(idx, snippet)
    else:
        lines.insert(idx + 1, snippet)
    return ensure_flag("".join(lines))

def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    count = 0
    for prog, targets in TARGETS.items():
        sources = [("none", find_baseline(prog))]
        for p in sorted(PROT_DIR.glob(f"{prog}__*__clean.asm")):
            prot = p.stem.split("__")[1]
            sources.append((prot, p))

        for prot, src_path in sources:
            text = src_path.read_text(encoding="utf-8")
            for fi_target, pat, mode, reg, before in targets:
                for bit, mask in MASKS.items():
                    tag = f"{prog}_{prot}_{fi_target}_{bit}".replace("-", "_")
                    out_name = f"{prog}__{prot}__{fi_target}__{bit}.asm"
                    out_path = OUT_DIR / out_name
                    injected = inject(text, pat, mode, reg, before, mask, tag)
                    out_path.write_text(injected, encoding="utf-8")
                    count += 1
    print(f"Generated {count} fault-injected .asm files in: {OUT_DIR}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
