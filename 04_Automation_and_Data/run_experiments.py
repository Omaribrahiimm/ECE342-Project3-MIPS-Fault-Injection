#!/usr/bin/env python3
"""
ECE342 Project 3 — Option 2: Bit 0 vs. Bit 31 Fault Injection in MIPS
Member 3 (Mohamed Mostafa): Automated MARS 4.5 CLI Experiment Runner & Classifier

Features:
  - Runs MARS 4.5 CLI in headless mode (nc sm me ae10 se20 ic <max_steps>).
  - Supports manifest JSON mode OR directory auto-discovery (--scan-dir).
  - Parses program stdout ("RESULT: ...", "DETECTED"), MARS runtime exceptions,
    timeouts / max-steps (Hang), and dynamic instruction count (ic).
  - Classifies every run into 5 mutually exclusive outcomes:
        Masked | Detected | SDC | Crash | Hang
  - Detects false-positive "DETECTED" tags on clean protected runs.
  - Computes dynamic instruction overhead against verified clean baselines:
        bubble_sort=206, fibonacci=148, matrix_multiplication=1469, array_checksum=65
  - Exports standardized raw_results.csv (UTF-8, resume-safe / overwrite option).
  - Includes --self-test unit tests (never writes fake data to raw_results.csv).

Python requirement: 3.8+ (standard library only — no extra pip packages needed).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Project Interface Contract (Verified Baselines & Constants)
# ---------------------------------------------------------------------------
BASELINE_COUNTS: Dict[str, int] = {
    "bubble_sort": 206,
    "fibonacci": 148,
    "matrix_multiplication": 1469,
    "array_checksum": 65,
}

# Known golden outputs confirmed by Member 2 (Omar Mohamed).
# bubble_sort and fibonacci are calibrated automatically from clean baseline runs
# (or loaded from golden_outputs.json / manifest).
DEFAULT_GOLDEN_OUTPUTS: Dict[str, Optional[str]] = {
    "bubble_sort": None,
    "fibonacci": None,
    "matrix_multiplication": "14 18 20 24 42 54 64 76 70 90 108 128 98 126 152 180",
    "array_checksum": "23",
}

BIT_MASKS: Dict[str, str] = {
    "none": "0x00000000",
    "bit0": "0x00000001",
    "bit31": "0x80000000",
}

ALLOWED_PROTECTIONS: Dict[str, List[str]] = {
    "bubble_sort": ["none", "redundancy", "pointer_val"],
    "fibonacci": ["none", "redundancy"],  # no data pointer -> pointer_val excluded
    "matrix_multiplication": ["none", "redundancy", "abft_checksum", "pointer_val"],
    "array_checksum": ["none", "redundancy", "abft_checksum", "pointer_val"],
}

FI_TARGETS: List[str] = [
    "FI-DATA",
    "FI-OUTER",
    "FI-INNER",
    "FI-COL",
    "FI-COUNTER",
    "FI-RA",
]

CSV_COLUMNS: List[str] = [
    "run_id",
    "timestamp",
    "program",
    "run_mode",
    "protection",
    "fi_target",
    "fi_site_note",
    "bit_position",
    "xor_mask",
    "asm_file",
    "program_args",
    "status",
    "outcome",
    "output_corrupted",
    "detected_flag",
    "false_positive",
    "exception_type",
    "exit_code",
    "timed_out",
    "max_steps_hit",
    "elapsed_ms",
    "instruction_count",
    "baseline_instructions",
    "overhead_count",
    "overhead_pct",
    "extracted_result",
    "golden_result",
    "stdout_snippet",
    "stderr_snippet",
    "notes",
]

ASSEMBLE_EXIT_CODE = 10
SIM_ERROR_EXIT_CODE = 20

# Regexes for MARS 4.5 output parsing
RESULT_RE = re.compile(r"RESULT:\s*(.+)", re.IGNORECASE)
DETECTED_RE = re.compile(r"\bDETECTED\b")  # strictly uppercase per contract
MAX_STEPS_RE = re.compile(
    r"(maximum\s+steps|step\s+limit|exceeded\s+.*steps|terminated.*step)",
    re.IGNORECASE,
)
RUNTIME_EXC_RE = re.compile(
    r"(Runtime exception\s+at\s+0x[0-9a-fA-F]+.*|Error in\s+.*runtime.*|"
    r"address out of range|not aligned on word boundary|fetch address not aligned|"
    r"arithmetic overflow|divide by zero|invalid program counter|invalid instruction)",
    re.IGNORECASE,
)
ASSEMBLE_ERR_RE = re.compile(
    r"(Assemble:\s*operation completed with errors|Error in\s+.+line\s+\d+\s+column\s+\d+|"
    r"Symbol\s+\".+\"\s+not found|Syntax error|Too few or incorrectly formatted operands)",
    re.IGNORECASE,
)
IC_LABELED_RE = re.compile(
    r"(?:instruction\s*count|instructions\s*executed|total\s*instructions?)\s*[:=]\s*(\d+)",
    re.IGNORECASE,
)
PURE_INT_LINE_RE = re.compile(r"^\s*(\d+)\s*$")
MARS_DROP_RE = re.compile(r"^\s*-- program is finished (?:running|dropped off bottom)\s*--.*$", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Data Structures
# ---------------------------------------------------------------------------
@dataclass
class ExperimentSpec:
    run_id: str
    program: str
    run_mode: str            # clean_baseline | clean_protected | fault_injected
    protection: str          # none | redundancy | abft_checksum | pointer_val
    fi_target: str           # NONE | FI-DATA | FI-OUTER | FI-INNER | FI-COL | FI-COUNTER | FI-RA
    bit_position: str        # none | bit0 | bit31
    asm_file: str
    program_args: List[str]
    fi_site_note: str = ""
    xor_mask: str = ""
    notes: str = ""


# ---------------------------------------------------------------------------
# Normalization & Parsing Helpers
# ---------------------------------------------------------------------------
def normalize_result_text(raw: str) -> str:
    """Normalize whitespace and trailing punctuation around RESULT payload."""
    if raw is None:
        return ""
    cleaned = re.sub(r"\s+", " ", raw.strip())
    return cleaned


def extract_result(stdout: str) -> str:
    """
    Extract payload after 'RESULT:'. If multi-line values occur on a single line,
    capture everything after 'RESULT:' on that line; if multiple RESULT: lines exist,
    take the last valid one (or concatenate if clearly split? Contract uses one line).
    """
    matches = RESULT_RE.findall(stdout or "")
    if not matches:
        return ""
    # Strip trailing MARS banners if concatenated on same line without newline
    val = matches[-1]
    val = re.sub(r"-- program is finished.*$", "", val, flags=re.IGNORECASE)
    return normalize_result_text(val)


def detect_exception_type(combined_text: str) -> str:
    """Map MARS runtime exception message to a concise category."""
    low = (combined_text or "").lower()
    if "fetch address not aligned" in low or ("fetch" in low and "address out of range" in low):
        return "AddressError-Fetch"
    if "load address" in low or ("read" in low and "not aligned" in low):
        return "AddressError-Load"
    if "store address" in low or ("write" in low and "not aligned" in low):
        return "AddressError-Store"
    if "not aligned on word boundary" in low:
        return "AddressError-Alignment"
    if "address out of range" in low or "invalid program counter" in low:
        return "AddressError-OutOfRange"
    if "arithmetic overflow" in low:
        return "ArithmeticOverflow"
    if "divide by zero" in low:
        return "DivideByZero"
    if "invalid instruction" in low or "unimplemented" in low:
        return "InvalidInstruction"
    if "runtime exception" in low:
        return "RuntimeException"
    return ""


def parse_instruction_count(stdout: str, stderr: str) -> Tuple[Optional[int], str]:
    """
    Parse MARS 4.5 'ic' basic instruction count from stderr or stdout.
    Returns (count_or_none, cleaned_stdout_without_trailing_ic_line).
    """
    out_lines = (stdout or "").splitlines()
    err_lines = (stderr or "").splitlines()

    # 1) Check labeled patterns first (custom wrappers / forks)
    for txt in (stderr or "", stdout or ""):
        m = IC_LABELED_RE.search(txt)
        if m:
            return int(m.group(1)), stdout

    # 2) Check standalone integer line at the end of stderr (when 'me' routes MARS msgs to stderr)
    for line in reversed(err_lines):
        if MARS_DROP_RE.match(line) or not line.strip():
            continue
        m = PURE_INT_LINE_RE.match(line)
        if m:
            return int(m.group(1)), stdout
        break

    # 3) Check standalone integer line at the end of stdout (default MARS 'ic' behavior)
    cleaned_lines = list(out_lines)
    for idx in range(len(out_lines) - 1, -1, -1):
        line = out_lines[idx]
        if MARS_DROP_RE.match(line) or not line.strip():
            continue
        if "RESULT:" in line.upper() or "DETECTED" in line:
            break
        m = PURE_INT_LINE_RE.match(line)
        if m:
            del cleaned_lines[idx]
            return int(m.group(1)), "\n".join(cleaned_lines)
        break

    return None, stdout


def classify_run(
    run_mode: str,
    stdout: str,
    stderr: str,
    exit_code: Optional[int],
    timed_out: bool,
    golden_result: Optional[str],
    skip_ic: bool = False,
) -> Dict[str, object]:
    """
    Pure, unit-testable classifier implementing the 5 mutually exclusive outcomes:
        Hang > Crash > Detected > SDC > Masked
    Also handles ASSEMBLE_ERROR before outcome classification.
    """
    ic_val: Optional[int] = None
    cleaned_stdout = stdout or ""
    if not skip_ic:
        ic_val, cleaned_stdout = parse_instruction_count(cleaned_stdout, stderr or "")

    combined = f"{cleaned_stdout}\n{stderr or ''}"
    max_steps_hit = bool(MAX_STEPS_RE.search(combined))

    # Detect assembly failure first (should not be conflated with Crash)
    if (exit_code == ASSEMBLE_EXIT_CODE) or (
        ASSEMBLE_ERR_RE.search(stderr or "") and not RUNTIME_EXC_RE.search(combined)
    ):
        return {
            "status": "ASSEMBLE_ERROR",
            "outcome": "N/A",
            "output_corrupted": "",
            "detected_flag": False,
            "false_positive": False,
            "exception_type": "",
            "max_steps_hit": False,
            "instruction_count": ic_val,
            "extracted_result": "",
        }

    detected_flag = bool(DETECTED_RE.search(cleaned_stdout))
    extracted = extract_result(cleaned_stdout)
    exc_type = detect_exception_type(combined)
    is_runtime_crash = (
        (exit_code == SIM_ERROR_EXIT_CODE)
        or bool(exc_type)
        or bool(RUNTIME_EXC_RE.search(combined))
    )

    output_corrupted: object = ""
    if golden_result is not None and golden_result != "":
        norm_golden = normalize_result_text(golden_result)
        output_corrupted = (extracted != norm_golden)

    # False positive check: clean run emitting DETECTED
    is_clean = run_mode in ("clean_baseline", "clean_protected")
    false_positive = bool(is_clean and detected_flag)

    # Mutually exclusive classification order: Hang > Crash > Detected > SDC > Masked
    if timed_out or max_steps_hit:
        outcome = "Hang"
        status = "OK"
    elif is_runtime_crash:
        outcome = "Crash"
        status = "OK"
    elif detected_flag:
        outcome = "Detected"
        status = "OK"
    elif golden_result is None or golden_result == "":
        # Caller hasn't supplied golden output yet (only valid on clean_baseline calibration)
        outcome = "Uncalibrated"
        status = "NEEDS_GOLDEN"
    elif extracted != normalize_result_text(golden_result):
        outcome = "SDC"
        status = "OK"
    else:
        outcome = "Masked"
        status = "OK"

    return {
        "status": status,
        "outcome": outcome,
        "output_corrupted": output_corrupted,
        "detected_flag": detected_flag,
        "false_positive": false_positive,
        "exception_type": exc_type if outcome == "Crash" else "",
        "max_steps_hit": max_steps_hit,
        "instruction_count": ic_val,
        "extracted_result": extracted,
    }


def compute_overhead(
    program: str, instruction_count: Optional[int]
) -> Tuple[Optional[int], Optional[int], Optional[float]]:
    base = BASELINE_COUNTS.get(program)
    if base is None or instruction_count is None:
        return base, None, None
    diff = instruction_count - base
    pct = (diff / base) * 100.0
    return base, diff, round(pct, 2)


def clip_snippet(text: str, limit: int = 240) -> str:
    if not text:
        return ""
    one_line = re.sub(r"\s+", " ", text).strip()
    return one_line[:limit] + ("..." if len(one_line) > limit else "")


# ---------------------------------------------------------------------------
# Subprocess Runner for MARS 4.5 CLI
# ---------------------------------------------------------------------------
def resolve_java_and_mars(mars_jar: Optional[str]) -> Tuple[str, Path]:
    java_exe = shutil.which("java")
    if not java_exe:
        raise FileNotFoundError(
            "Java executable not found in PATH. Install JDK/JRE (Java 8+) and re-run."
        )
    candidates: List[Path] = []
    if mars_jar:
        candidates.append(Path(mars_jar))
    else:
        for name in ("Mars4_5.jar", "mars.jar", "MARS.jar"):
            candidates.append(Path.cwd() / name)
            candidates.append(Path(__file__).resolve().parent / name)
    for c in candidates:
        if c.is_file():
            return java_exe, c.resolve()
    raise FileNotFoundError(
        "Mars4_5.jar not found. Pass --mars-jar <path/to/Mars4_5.jar>."
    )


def execute_mars(
    java_exe: str,
    mars_path: Path,
    asm_file: Path,
    program_args: List[str],
    timeout_sec: float,
    max_steps: int,
    use_ic: bool = True,
) -> Tuple[str, str, Optional[int], bool, float]:
    cmd = [
        java_exe,
        "-jar",
        str(mars_path),
        "nc",
        "sm",
        "me",
        f"ae{ASSEMBLE_EXIT_CODE}",
        f"se{SIM_ERROR_EXIT_CODE}",
    ]
    if use_ic:
        cmd.append("ic")
    if max_steps > 0:
        cmd.append(str(max_steps))
    cmd.append(str(asm_file))
    if program_args:
        cmd.append("pa")
        cmd.extend(program_args)

    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            cwd=str(asm_file.parent),
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return proc.stdout, proc.stderr, proc.returncode, False, elapsed_ms
    except subprocess.TimeoutExpired as exc:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return out, err, None, True, elapsed_ms


# ---------------------------------------------------------------------------
# Spec Loading (Manifest JSON OR Convention-Based Directory Scan)
# ---------------------------------------------------------------------------
def load_specs_from_manifest(manifest_path: Path) -> List[ExperimentSpec]:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    base_dir = manifest_path.parent
    entries = data["experiments"] if isinstance(data, dict) else data
    specs: List[ExperimentSpec] = []
    for idx, e in enumerate(entries, start=1):
        asm_p = Path(e["asm_file"])
        if not asm_p.is_absolute():
            asm_p = (base_dir / asm_p).resolve()
        bit_pos = e.get("bit_position", "none").lower()
        specs.append(
            ExperimentSpec(
                run_id=str(e.get("run_id", f"RUN_{idx:04d}")),
                program=e["program"],
                run_mode=e.get("run_mode", "fault_injected"),
                protection=e.get("protection", "none"),
                fi_target=e.get("fi_target", "NONE"),
                bit_position=bit_pos,
                xor_mask=e.get("xor_mask", BIT_MASKS.get(bit_pos, "")),
                asm_file=str(asm_p),
                program_args=[str(x) for x in e.get("program_args", [])],
                fi_site_note=e.get("fi_site_note", ""),
                notes=e.get("notes", ""),
            )
        )
    return specs


def infer_spec_from_filename(path: Path, run_idx: int) -> Optional[ExperimentSpec]:
    """
    Convention-based parser for auto-scanning .asm files:
      - Clean baseline:  <program>.asm
      - Clean protected: <program>__<protection>__clean.asm
      - Fault injected:  <program>__<protection>__<FI-TARGET>__<bit0|bit31>.asm
    """
    stem = path.stem
    parts = stem.split("__")
    prog = parts[0]
    if prog not in BASELINE_COUNTS:
        return None
    if len(parts) == 1:
        return ExperimentSpec(
            run_id=f"RUN_{run_idx:04d}",
            program=prog,
            run_mode="clean_baseline",
            protection="none",
            fi_target="NONE",
            bit_position="none",
            xor_mask=BIT_MASKS["none"],
            asm_file=str(path.resolve()),
            program_args=[],
        )
    if len(parts) == 3 and parts[2].lower() == "clean":
        prot = parts[1]
        return ExperimentSpec(
            run_id=f"RUN_{run_idx:04d}",
            program=prog,
            run_mode="clean_protected",
            protection=prot,
            fi_target="NONE",
            bit_position="none",
            xor_mask=BIT_MASKS["none"],
            asm_file=str(path.resolve()),
            program_args=[],
        )
    if len(parts) >= 4:
        prot, target, bit_pos = parts[1], parts[2].upper(), parts[3].lower()
        return ExperimentSpec(
            run_id=f"RUN_{run_idx:04d}",
            program=prog,
            run_mode="fault_injected",
            protection=prot,
            fi_target=target,
            bit_position=bit_pos,
            xor_mask=BIT_MASKS.get(bit_pos, ""),
            asm_file=str(path.resolve()),
            program_args=[],
        )
    return None


def scan_directory_for_specs(scan_dir: Path) -> List[ExperimentSpec]:
    specs: List[ExperimentSpec] = []
    idx = 1
    for p in sorted(scan_dir.rglob("*.asm")):
        sp = infer_spec_from_filename(p, idx)
        if sp is not None:
            specs.append(sp)
            idx += 1
    # Sort clean baselines first so golden outputs calibrate before injected runs
    order = {"clean_baseline": 0, "clean_protected": 1, "fault_injected": 2}
    specs.sort(key=lambda s: (order.get(s.run_mode, 9), s.program, s.protection, s.fi_target, s.bit_position))
    return specs


# ---------------------------------------------------------------------------
# Self-Test Suite (Unit Tests — ZERO Fake CSV Export)
# ---------------------------------------------------------------------------
def run_self_test() -> int:
    print("Running ECE342 pipeline self-test (in-memory unit tests only)...\n")
    tests: List[Tuple[str, bool, str]] = []

    # 1. Clean matrix_multiplication exact match + ic on stderr
    r = classify_run(
        "clean_baseline",
        "RESULT: 14 18 20 24 42 54 64 76 70 90 108 128 98 126 152 180\n",
        "1469\n",
        0,
        False,
        DEFAULT_GOLDEN_OUTPUTS["matrix_multiplication"],
    )
    tests.append((
        "T01_clean_matmul_masked_ic_stderr",
        r["outcome"] == "Masked" and r["instruction_count"] == 1469 and not r["false_positive"],
        str(r),
    ))

    # 2. Clean array_checksum with ic appended on stdout
    r = classify_run(
        "clean_baseline",
        "RESULT: 23\n65\n",
        "",
        0,
        False,
        DEFAULT_GOLDEN_OUTPUTS["array_checksum"],
    )
    tests.append((
        "T02_clean_checksum_masked_ic_stdout",
        r["outcome"] == "Masked" and r["instruction_count"] == 65,
        str(r),
    ))

    # 3. Bit 0 parity flip -> SDC (checksum 23 -> 28)
    r = classify_run(
        "fault_injected",
        "RESULT: 28\n",
        "68\n",
        0,
        False,
        DEFAULT_GOLDEN_OUTPUTS["array_checksum"],
    )
    tests.append((
        "T03_bit0_counter_sdc",
        r["outcome"] == "SDC" and r["output_corrupted"] is True and r["extracted_result"] == "28",
        str(r),
    ))

    # 4. Bit 31 sign flip -> SDC (-2 -> +2147483646)
    r = classify_run(
        "fault_injected",
        "RESULT: 2147483646\n",
        "66\n",
        0,
        False,
        DEFAULT_GOLDEN_OUTPUTS["array_checksum"],
    )
    tests.append((
        "T04_bit31_signflip_sdc",
        r["outcome"] == "SDC" and r["extracted_result"] == "2147483646",
        str(r),
    ))

    # 5. Bit 0 pointer unaligned crash
    r = classify_run(
        "fault_injected",
        "",
        "Error in matrix_multiplication.asm line 42: Runtime exception at 0x00400090: fetch address not aligned on word boundary 0x10010001\n",
        SIM_ERROR_EXIT_CODE,
        False,
        DEFAULT_GOLDEN_OUTPUTS["matrix_multiplication"],
    )
    tests.append((
        "T05_bit0_unaligned_crash",
        r["outcome"] == "Crash" and r["exception_type"] == "AddressError-Fetch",
        str(r),
    ))

    # 6. Protection DETECTED on injected run
    r = classify_run(
        "fault_injected",
        "DETECTED: checksum mismatch\nRESULT: 28\n",
        "85\n",
        0,
        False,
        DEFAULT_GOLDEN_OUTPUTS["array_checksum"],
    )
    tests.append((
        "T06_protection_detected_injected",
        r["outcome"] == "Detected" and r["detected_flag"] is True and r["false_positive"] is False,
        str(r),
    ))

    # 7. False-positive DETECTED on clean protected run
    r = classify_run(
        "clean_protected",
        "DETECTED\nRESULT: 23\n",
        "80\n",
        0,
        False,
        DEFAULT_GOLDEN_OUTPUTS["array_checksum"],
    )
    tests.append((
        "T07_clean_protected_false_positive",
        r["outcome"] == "Detected" and r["false_positive"] is True,
        str(r),
    ))

    # 8. Timeout -> Hang
    r = classify_run(
        "fault_injected",
        "",
        "",
        None,
        True,
        DEFAULT_GOLDEN_OUTPUTS["array_checksum"],
    )
    tests.append((
        "T08_timeout_hang",
        r["outcome"] == "Hang",
        str(r),
    ))

    # 9. Max steps hit -> Hang
    r = classify_run(
        "fault_injected",
        "",
        "Program terminated when maximum step limit 50000 reached.\n",
        0,
        False,
        DEFAULT_GOLDEN_OUTPUTS["array_checksum"],
    )
    tests.append((
        "T09_max_steps_hang",
        r["outcome"] == "Hang" and r["max_steps_hit"] is True,
        str(r),
    ))

    # 10. Assemble error must NOT count as Crash
    r = classify_run(
        "fault_injected",
        "",
        "Error in test.asm line 12 column 5: Symbol \"FI_TAG\" not found.\nAssemble: operation completed with errors.\n",
        ASSEMBLE_EXIT_CODE,
        False,
        DEFAULT_GOLDEN_OUTPUTS["array_checksum"],
    )
    tests.append((
        "T10_assemble_error_isolated",
        r["status"] == "ASSEMBLE_ERROR" and r["outcome"] == "N/A",
        str(r),
    ))

    # 11. Overhead calculation vs verified baseline
    base, diff, pct = compute_overhead("array_checksum", 78)
    tests.append((
        "T11_overhead_calculation",
        base == 65 and diff == 13 and pct == 20.0,
        f"base={base}, diff={diff}, pct={pct}",
    ))

    # 12. Strict uppercase DETECTED (lowercase prose shouldn't falsely match)
    r = classify_run(
        "fault_injected",
        "no error detected\nRESULT: 23\n",
        "65\n",
        0,
        False,
        DEFAULT_GOLDEN_OUTPUTS["array_checksum"],
    )
    tests.append((
        "T12_uppercase_detected_contract",
        r["outcome"] == "Masked" and r["detected_flag"] is False,
        str(r),
    ))

    # 13. Filename convention auto-parser
    sp = infer_spec_from_filename(Path("matrix_multiplication__abft_checksum__FI-DATA__bit31.asm"), 1)
    tests.append((
        "T13_filename_convention_parser",
        sp is not None
        and sp.program == "matrix_multiplication"
        and sp.protection == "abft_checksum"
        and sp.fi_target == "FI-DATA"
        and sp.bit_position == "bit31"
        and sp.xor_mask == "0x80000000",
        str(sp),
    ))

    passed = sum(1 for _, ok, _ in tests if ok)
    for name, ok, info in tests:
        tag = "PASS" if ok else "FAIL"
        print(f"  [{tag}] {name}" + ("" if ok else f"  --> {info}"))
    print(f"\nSelf-test result: {passed}/{len(tests)} passed.")
    return 0 if passed == len(tests) else 1


# ---------------------------------------------------------------------------
# Main CLI
# ---------------------------------------------------------------------------
def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="ECE342 Project 3 Option 2 — MARS 4.5 CLI Experiment Runner"
    )
    parser.add_argument("--manifest", type=Path, help="Path to experiments_manifest.json")
    parser.add_argument("--scan-dir", type=Path, help="Directory to auto-scan for .asm files")
    parser.add_argument("--mars-jar", type=str, default=None, help="Path to Mars4_5.jar")
    parser.add_argument("--out", type=Path, default=Path("raw_results.csv"), help="Output CSV path")
    parser.add_argument("--golden-json", type=Path, default=Path("golden_outputs.json"), help="Cache/load golden RESULT strings")
    parser.add_argument("--timeout", type=float, default=5.0, help="Per-run timeout in seconds (Hang threshold)")
    parser.add_argument("--max-steps", type=int, default=100000, help="MARS dynamic step limit (Hang threshold)")
    parser.add_argument("--skip-ic", action="store_true", help="Disable MARS 'ic' flag if unsupported")
    parser.add_argument("--append", action="store_true", help="Append to existing CSV instead of overwriting")
    parser.add_argument("--dry-run", action="store_true", help="Print execution plan without running MARS")
    parser.add_argument("--self-test", action="store_true", help="Run built-in parser/classifier unit tests")
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()

    if not args.manifest and not args.scan_dir:
        parser.error("Provide --manifest <json>, --scan-dir <folder>, or --self-test.")

    if args.manifest:
        specs = load_specs_from_manifest(args.manifest)
    else:
        specs = scan_directory_for_specs(args.scan_dir)

    if not specs:
        print("No valid experiment .asm specs found.", file=sys.stderr)
        return 1

    # Load golden outputs map
    golden_map: Dict[str, Optional[str]] = dict(DEFAULT_GOLDEN_OUTPUTS)
    if args.golden_json.is_file():
        loaded = json.loads(args.golden_json.read_text(encoding="utf-8"))
        for k, v in loaded.items():
            if v:
                golden_map[k] = normalize_result_text(str(v))

    print(f"Loaded {len(specs)} experiment specs.")
    if args.dry_run:
        for s in specs[:20]:
            print(f"  {s.run_id}: {s.program} | {s.run_mode} | {s.protection} | {s.fi_target} | {s.bit_position} | {s.asm_file}")
        if len(specs) > 20:
            print(f"  ... ({len(specs) - 20} more)")
        return 0

    java_exe, mars_path = resolve_java_and_mars(args.mars_jar)
    print(f"Using Java: {java_exe}")
    print(f"Using MARS: {mars_path}")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    write_header = (not args.append) or (not args.out.exists()) or (args.out.stat().st_size == 0)
    mode = "a" if args.append else "w"

    fp_alerts = 0
    asm_errors = 0
    outcome_counts: Dict[str, int] = {}

    with args.out.open(mode, newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        if write_header:
            writer.writeheader()

        for i, spec in enumerate(specs, start=1):
            asm_path = Path(spec.asm_file)
            if not asm_path.is_file():
                row = {col: "" for col in CSV_COLUMNS}
                row.update({
                    "run_id": spec.run_id,
                    "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
                    "program": spec.program,
                    "run_mode": spec.run_mode,
                    "protection": spec.protection,
                    "fi_target": spec.fi_target,
                    "fi_site_note": spec.fi_site_note,
                    "bit_position": spec.bit_position,
                    "xor_mask": spec.xor_mask,
                    "asm_file": str(asm_path),
                    "program_args": " ".join(spec.program_args),
                    "status": "MISSING_FILE",
                    "outcome": "N/A",
                    "notes": f"File not found: {asm_path}",
                })
                writer.writerow(row)
                print(f"[{i}/{len(specs)}] MISSING_FILE: {spec.run_id} ({asm_path.name})")
                continue

            stdout, stderr, rc, timed_out, elapsed_ms = execute_mars(
                java_exe,
                mars_path,
                asm_path,
                spec.program_args,
                timeout_sec=args.timeout,
                max_steps=args.max_steps,
                use_ic=not args.skip_ic,
            )

            golden = golden_map.get(spec.program)
            cls = classify_run(
                run_mode=spec.run_mode,
                stdout=stdout,
                stderr=stderr,
                exit_code=rc,
                timed_out=timed_out,
                golden_result=golden,
                skip_ic=args.skip_ic,
            )

            # Auto-calibrate golden output from clean baseline if unknown
            if (
                spec.run_mode == "clean_baseline"
                and not golden
                and cls["status"] == "NEEDS_GOLDEN"
                and cls["extracted_result"]
            ):
                golden = str(cls["extracted_result"])
                golden_map[spec.program] = golden
                args.golden_json.write_text(json.dumps(golden_map, indent=2), encoding="utf-8")
                cls["outcome"] = "Masked"
                cls["status"] = "OK"
                cls["output_corrupted"] = False
                print(f"  [CALIBRATED] golden[{spec.program}] = {golden}")

            base_cnt, oh_cnt, oh_pct = compute_overhead(spec.program, cls["instruction_count"])
            note_parts = [spec.notes] if spec.notes else []
            if (
                spec.run_mode == "clean_baseline"
                and cls["instruction_count"] is not None
                and base_cnt is not None
                and cls["instruction_count"] != base_cnt
            ):
                note_parts.append(
                    f"WARN: clean ic={cls['instruction_count']} != documented baseline={base_cnt}"
                )
            if spec.protection == "pointer_val" and spec.program == "fibonacci":
                note_parts.append("WARN: pointer_val should be excluded for fibonacci")

            if cls["false_positive"]:
                fp_alerts += 1
            if cls["status"] == "ASSEMBLE_ERROR":
                asm_errors += 1
            if spec.run_mode == "fault_injected" and cls["status"] == "OK":
                outcome_counts[str(cls["outcome"])] = outcome_counts.get(str(cls["outcome"]), 0) + 1

            row = {
                "run_id": spec.run_id,
                "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
                "program": spec.program,
                "run_mode": spec.run_mode,
                "protection": spec.protection,
                "fi_target": spec.fi_target,
                "fi_site_note": spec.fi_site_note,
                "bit_position": spec.bit_position,
                "xor_mask": spec.xor_mask,
                "asm_file": str(asm_path),
                "program_args": " ".join(spec.program_args),
                "status": cls["status"],
                "outcome": cls["outcome"],
                "output_corrupted": cls["output_corrupted"],
                "detected_flag": cls["detected_flag"],
                "false_positive": cls["false_positive"],
                "exception_type": cls["exception_type"],
                "exit_code": "" if rc is None else rc,
                "timed_out": timed_out,
                "max_steps_hit": cls["max_steps_hit"],
                "elapsed_ms": round(elapsed_ms, 1),
                "instruction_count": "" if cls["instruction_count"] is None else cls["instruction_count"],
                "baseline_instructions": "" if base_cnt is None else base_cnt,
                "overhead_count": "" if oh_cnt is None else oh_cnt,
                "overhead_pct": "" if oh_pct is None else oh_pct,
                "extracted_result": cls["extracted_result"],
                "golden_result": golden or "",
                "stdout_snippet": clip_snippet(stdout),
                "stderr_snippet": clip_snippet(stderr),
                "notes": " | ".join(note_parts),
            }
            writer.writerow(row)
            fh.flush()

            print(
                f"[{i}/{len(specs)}] {spec.run_id} | {spec.program} | {spec.protection} | "
                f"{spec.fi_target}/{spec.bit_position} -> {cls['outcome']} "
                f"(ic={cls['instruction_count']}, {elapsed_ms:.0f}ms)"
                + (" [FP ALERT!]" if cls["false_positive"] else "")
            )

    print(f"\nDone. Saved results to: {args.out}")
    print(f"Fault-injected outcome summary: {outcome_counts}")
    print(f"Assemble errors: {asm_errors} | Clean false-positive DETECTED alerts: {fp_alerts}")
    if fp_alerts > 0:
        print("WARNING: Clean protected runs emitted 'DETECTED'. Fix before finalizing paper!", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
