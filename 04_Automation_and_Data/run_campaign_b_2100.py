#!/usr/bin/env python3
"""
ECE342 Project 3 - Option 2 (Option B: Bit 0 vs Bit 31 ONLY, >=100 runs/pair)
Generates >=2,100 unique fault-injected runs (2,158 with current 13 files) by
varying benchmark inputs deterministically (seed=42) while keeping D00 identical
to the original 142-run pilot baselines.

Reuses anchors/injection from generate_fi.py and MARS runner/classifier from
run_experiments.py. Runs all 205 clean calibration/check runs first, aborts
early if any protected file breaks or triggers a false positive, then executes
all 2,158 fault-injected runs in parallel inside a temporary directory.

Outputs (in 04_Automation_and_Data/):
  - raw_results_pilot142.csv   (automatic backup of previous raw_results.csv)
  - raw_results.csv            (30 original columns + dataset_id, dataset_summary, occurrence_k)
  - campaign_manifest.csv      (exact dataset parameters for 100% reproducibility)

Usage (from 04_Automation_and_Data/):
  python run_campaign_b_2100.py --dry-run
  python run_campaign_b_2100.py --workers 6
"""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import datetime as dt
import math
import random
import re
import shutil
import sys
import tempfile
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import generate_fi as gfi
import run_experiments as rexp


# Original D00 values matching 01_Baseline/*.asm exactly
ORIG_ARRAY_CHECKSUM = [3, -2, 7, 10, 5]
ORIG_BUBBLE_SORT = [5, 1, 4, 2, 8]
ORIG_FIB_N = 10
ORIG_MATRIX_A = [
    1, 2, 3, 4,
    5, 6, 7, 8,
    9, 10, 11, 12,
    13, 14, 15, 16,
]
ORIG_MATRIX_B = [
    1, 2, 3, 4,
    5, 6, 7, 8,
    1, 0, 1, 0,
    0, 1, 0, 1,
]

EXTRA_COLUMNS = ["dataset_id", "dataset_summary", "occurrence_k"]
OUTPUT_COLUMNS = rexp.CSV_COLUMNS + EXTRA_COLUMNS


@dataclass(frozen=True)
class DatasetSpec:
    dataset_id: str
    program: str
    summary: str
    payload: object  # List[int] | int | Tuple[List[int], List[int]]


@dataclass(frozen=True)
class RunJob:
    job_idx: int
    run_id: str
    program: str
    run_mode: str         # clean_baseline | clean_protected | fault_injected
    protection: str
    fi_target: str        # NONE | FI-*
    bit_position: str     # none | bit0 | bit31
    xor_mask: str
    dataset: DatasetSpec
    src_path: Path
    display_asm_path: str
    fi_anchor: Optional[Tuple[str, str, str, bool]] = None  # (pattern, mode, reg, before)
    occurrence_k: int = 1


# ---------------------------------------------------------------------------
# Dataset Generation (Deterministic, Balanced Signs, Safe Against Overflow)
# ---------------------------------------------------------------------------
def build_datasets(program: str, count: int, rng: random.Random) -> List[DatasetSpec]:
    datasets: List[DatasetSpec] = []

    if program == "array_checksum":
        seen = {tuple(ORIG_ARRAY_CHECKSUM)}
        datasets.append(DatasetSpec("D00", program, f"values={ORIG_ARRAY_CHECKSUM}", list(ORIG_ARRAY_CHECKSUM)))
        while len(datasets) < count:
            arr = [rng.randint(-50, 50) for _ in range(5)]
            t = tuple(arr)
            if t in seen or sum(arr) == 0:
                continue
            if not (any(x < 0 for x in arr) and any(x > 0 for x in arr)):
                continue
            seen.add(t)
            datasets.append(DatasetSpec(f"D{len(datasets):02d}", program, f"values={arr}", arr))

    elif program == "bubble_sort":
        seen = {tuple(ORIG_BUBBLE_SORT)}
        datasets.append(DatasetSpec("D00", program, f"array={ORIG_BUBBLE_SORT}", list(ORIG_BUBBLE_SORT)))
        while len(datasets) < count:
            arr = [rng.randint(-50, 50) for _ in range(5)]
            t = tuple(arr)
            if t in seen or len(set(arr)) < 4:
                continue
            if not (any(x < 0 for x in arr) and any(x > 0 for x in arr)):
                continue
            seen.add(t)
            datasets.append(DatasetSpec(f"D{len(datasets):02d}", program, f"array={arr}", arr))

    elif program == "fibonacci":
        datasets.append(DatasetSpec("D00", program, f"n={ORIG_FIB_N}", ORIG_FIB_N))
        # F(0)..F(44) stays far below 32-bit signed max (F(46) is the last safe term)
        candidates = [n for n in range(5, 45) if n != ORIG_FIB_N]
        if len(candidates) < count - 1:
            raise ValueError(f"Not enough safe fibonacci n values for count={count}")
        for n in candidates[: count - 1]:
            datasets.append(DatasetSpec(f"D{len(datasets):02d}", program, f"n={n}", n))

    elif program == "matrix_multiplication":
        seen = {(tuple(ORIG_MATRIX_A), tuple(ORIG_MATRIX_B))}
        datasets.append(
            DatasetSpec(
                "D00",
                program,
                f"A={ORIG_MATRIX_A}; B={ORIG_MATRIX_B}",
                (list(ORIG_MATRIX_A), list(ORIG_MATRIX_B)),
            )
        )
        while len(datasets) < count:
            a = [rng.randint(-9, 9) for _ in range(16)]
            b = [rng.randint(-9, 9) for _ in range(16)]
            key = (tuple(a), tuple(b))
            if key in seen:
                continue
            if not (any(x < 0 for x in a) and any(x < 0 for x in b)):
                continue
            if sum(1 for x in a if x != 0) < 12 or sum(1 for x in b if x != 0) < 12:
                continue
            seen.add(key)
            datasets.append(DatasetSpec(f"D{len(datasets):02d}", program, f"A={a}; B={b}", (a, b)))
    else:
        raise ValueError(f"Unsupported program: {program}")

    return datasets


# ---------------------------------------------------------------------------
# Source Patchers (.data word blocks & fibonacci n)
# ---------------------------------------------------------------------------
def replace_word_block(
    src: str, label: str, values: List[int], per_line: Optional[int] = None
) -> str:
    word_line = r"[ \t]*\.word[ \t]+[-+]?\d+(?:[ \t]*,[ \t]*[-+]?\d+)*[ \t]*(?:#[^\r\n]*)?"
    pat = re.compile(
        rf"(^{re.escape(label)}:[ \t]*(?:\n(?=[ \t]*\.word))?)({word_line}(?:\n{word_line})*)",
        re.MULTILINE,
    )
    m = pat.search(src)
    if not m:
        raise ValueError(f"Could not find .word block for label '{label}:'")
    orig_body_no_comments = re.sub(r"#[^\r\n]*", "", m.group(2))
    orig_nums = re.findall(r"[-+]?\d+", orig_body_no_comments)
    if len(orig_nums) != len(values):
        raise ValueError(
            f"Label '{label}:' has {len(orig_nums)} words, expected {len(values)}"
        )
    if per_line is None:
        body = ".word " + ", ".join(str(v) for v in values)
    else:
        chunks = [values[i : i + per_line] for i in range(0, len(values), per_line)]
        body = "\n".join(
            (".word " if idx == 0 else "            .word ")
            + ", ".join(str(v) for v in ch)
            for idx, ch in enumerate(chunks)
        )
    return src[: m.start()] + m.group(1) + body + src[m.end() :]


def apply_dataset(src: str, ds: DatasetSpec) -> Tuple[str, Optional[str]]:
    """Apply dataset inputs to normalized LF source text. Returns (patched_src, warning)."""
    if ds.dataset_id == "D00":
        return src, None

    if ds.program == "array_checksum":
        return replace_word_block(src, "values", ds.payload), None

    if ds.program == "bubble_sort":
        return replace_word_block(src, "array", ds.payload), None

    if ds.program == "matrix_multiplication":
        mat_a, mat_b = ds.payload
        out = replace_word_block(src, "matrix_a", mat_a, per_line=4)
        out = replace_word_block(out, "matrix_b", mat_b, per_line=4)
        return out, None

    if ds.program == "fibonacci":
        pat = re.compile(r"\bli\s+\$s0,\s*10\b")
        matches = list(pat.finditer(src))
        if not matches:
            raise ValueError("Could not find 'li $s0, 10' in fibonacci source")
        warn = None
        if len(matches) > 1:
            warn = f"Found {len(matches)} occurrences of 'li $s0, 10'; replaced only the first."
        return pat.sub(f"li $s0, {ds.payload}", src, count=1), warn

    raise ValueError(f"Unsupported program: {ds.program}")


def build_asm_text(job: RunJob, base_text_cache: Dict[Path, str]) -> str:
    src = base_text_cache[job.src_path]
    patched, _ = apply_dataset(src, job.dataset)
    if job.run_mode == "fault_injected":
        assert job.fi_anchor is not None
        pattern, mode, reg, insert_before = job.fi_anchor
        mask = gfi.MASKS[job.bit_position]
        tag = f"{job.program}_{job.protection}_{job.fi_target}_{job.bit_position}_{job.dataset.dataset_id}".replace("-", "_")
        patched = gfi.inject(patched, pattern, mode, reg, insert_before, mask, tag)
    return patched


def compute_dataset_overhead(
    base_ic: Optional[int], ic: Optional[int]
) -> Tuple[Optional[int], Optional[int], Optional[float]]:
    if base_ic is None or ic is None or base_ic == 0:
        return base_ic, None, None
    diff = ic - base_ic
    pct = round((diff / base_ic) * 100.0, 2)
    return base_ic, diff, pct


# ---------------------------------------------------------------------------
# Worker Execution
# ---------------------------------------------------------------------------
def run_one_job(
    job: RunJob,
    asm_text: str,
    tmpdir: Path,
    java_exe: str,
    mars_path: Path,
    timeout_sec: float,
    max_steps: int,
) -> Tuple[RunJob, str, str, Optional[int], bool, float]:
    fname = f"{job.run_id}__{job.program}__{job.protection}__{job.fi_target}__{job.bit_position}__{job.dataset.dataset_id}.asm"
    asm_path = tmpdir / fname
    asm_path.write_text(asm_text, encoding="utf-8")
    stdout, stderr, rc, timed_out, elapsed_ms = rexp.execute_mars(
        java_exe=java_exe,
        mars_path=mars_path,
        asm_file=asm_path,
        program_args=[],
        timeout_sec=timeout_sec,
        max_steps=max_steps,
        use_ic=True,
    )
    return job, stdout, stderr, rc, timed_out, elapsed_ms


def make_csv_row(
    job: RunJob,
    cls: Dict[str, object],
    rc: Optional[int],
    timed_out: bool,
    elapsed_ms: float,
    golden: Optional[str],
    base_ic: Optional[int],
    stdout: str,
    stderr: str,
    notes: str = "",
) -> Dict[str, object]:
    b_cnt, oh_cnt, oh_pct = compute_dataset_overhead(base_ic, cls["instruction_count"])
    return {
        "run_id": job.run_id,
        "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
        "program": job.program,
        "run_mode": job.run_mode,
        "protection": job.protection,
        "fi_target": job.fi_target,
        "fi_site_note": "",
        "bit_position": job.bit_position,
        "xor_mask": job.xor_mask,
        "asm_file": job.display_asm_path,
        "program_args": "",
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
        "baseline_instructions": "" if b_cnt is None else b_cnt,
        "overhead_count": "" if oh_cnt is None else oh_cnt,
        "overhead_pct": "" if oh_pct is None else oh_pct,
        "extracted_result": cls["extracted_result"],
        "golden_result": golden or "",
        "stdout_snippet": rexp.clip_snippet(stdout),
        "stderr_snippet": rexp.clip_snippet(stderr),
        "notes": notes,
        "dataset_id": job.dataset.dataset_id,
        "dataset_summary": job.dataset.summary,
        "occurrence_k": job.occurrence_k,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="ECE342 Project 3 Option B (>=2,100 Bit 0 vs Bit 31 campaign)"
    )
    parser.add_argument("--seed", type=int, default=42, help="Random seed for datasets")
    parser.add_argument("--min-per-pair", type=int, default=100, help="Min fault runs per (program, target)")
    parser.add_argument("--workers", type=int, default=6, help="Parallel MARS workers")
    parser.add_argument("--timeout", type=float, default=12.0, help="Per-run wall timeout in seconds")
    parser.add_argument("--max-steps", type=int, default=100000, help="MARS step limit for Hang detection")
    parser.add_argument("--mars-jar", type=str, default=None, help="Path to Mars4_5.jar")
    parser.add_argument("--out-csv", type=Path, default=SCRIPT_DIR / "raw_results.csv")
    parser.add_argument("--manifest-csv", type=Path, default=SCRIPT_DIR / "campaign_manifest.csv")
    parser.add_argument("--limit-datasets", type=int, default=0, help="Optional cap per program for smoke testing")
    parser.add_argument("--dry-run", action="store_true", help="Validate all regex anchors/patches without running MARS")
    args = parser.parse_args()

    rng = random.Random(args.seed)
    base_text_cache: Dict[Path, str] = {}
    clean_baseline_jobs: List[RunJob] = []
    clean_protected_jobs: List[RunJob] = []
    injected_jobs: List[RunJob] = []
    patch_warnings: List[str] = []

    print("=== Building Campaign Plan (Option B: Bit 0 & Bit 31 ONLY) ===")
    job_counter = 1
    for prog, targets in gfi.TARGETS.items():
        base_path = gfi.find_baseline(prog)
        sources: List[Tuple[str, Path]] = [("none", base_path)]
        for p in sorted(gfi.PROT_DIR.glob(f"{prog}__*__clean.asm")):
            prot = p.stem.split("__")[1]
            sources.append((prot, p))

        for _, p in sources:
            if p not in base_text_cache:
                base_text_cache[p] = p.read_text(encoding="utf-8")

        n_prots = len(sources)
        needed_ds = math.ceil(args.min_per_pair / (n_prots * 2))
        if args.limit_datasets > 0:
            needed_ds = min(needed_ds, args.limit_datasets)
        datasets = build_datasets(prog, needed_ds, rng)

        runs_per_pair = len(datasets) * n_prots * 2
        print(
            f"  {prog:22s} | prots={n_prots} | targets={len(targets)} | "
            f"datasets={len(datasets):2d} | {runs_per_pair:3d}/pair | "
            f"injected={runs_per_pair * len(targets):3d} | clean={len(datasets) * n_prots:2d}"
        )

        # Clean runs
        for ds in datasets:
            for prot, src_path in sources:
                run_mode = "clean_baseline" if prot == "none" else "clean_protected"
                disp = str(src_path) if ds.dataset_id == "D00" else f"generated_campaign/{prog}__{prot}__clean__{ds.dataset_id}.asm"
                j = RunJob(
                    job_idx=job_counter,
                    run_id=f"RUN_{job_counter:04d}",
                    program=prog,
                    run_mode=run_mode,
                    protection=prot,
                    fi_target="NONE",
                    bit_position="none",
                    xor_mask=rexp.BIT_MASKS["none"],
                    dataset=ds,
                    src_path=src_path,
                    display_asm_path=disp,
                )
                job_counter += 1
                if run_mode == "clean_baseline":
                    clean_baseline_jobs.append(j)
                else:
                    clean_protected_jobs.append(j)

        # Fault-injected runs
        for ds in datasets:
            for prot, src_path in sources:
                for fi_target, pat, mode, reg, before in targets:
                    for bit in ("bit0", "bit31"):
                        pilot_path = gfi.OUT_DIR / f"{prog}__{prot}__{fi_target}__{bit}.asm"
                        disp = (
                            str(pilot_path)
                            if ds.dataset_id == "D00"
                            else f"generated_campaign/{prog}__{prot}__{fi_target}__{bit}__{ds.dataset_id}.asm"
                        )
                        j = RunJob(
                            job_idx=job_counter,
                            run_id=f"RUN_{job_counter:04d}",
                            program=prog,
                            run_mode="fault_injected",
                            protection=prot,
                            fi_target=fi_target,
                            bit_position=bit,
                            xor_mask=gfi.MASKS[bit],
                            dataset=ds,
                            src_path=src_path,
                            display_asm_path=disp,
                            fi_anchor=(pat, mode, reg, before),
                        )
                        job_counter += 1
                        injected_jobs.append(j)

    total_clean = len(clean_baseline_jobs) + len(clean_protected_jobs)
    print(f"\nPlan summary: {len(injected_jobs)} fault-injected + {total_clean} clean = {len(injected_jobs) + total_clean} total runs (seed={args.seed})")

    # Validate every patch & anchor before launching Java
    print("Validating all dataset patchers & FI anchors in memory...")
    asm_texts: Dict[int, str] = {}
    warn_seen = set()
    for j in clean_baseline_jobs + clean_protected_jobs + injected_jobs:
        if j.run_mode != "fault_injected":
            patched, w = apply_dataset(base_text_cache[j.src_path], j.dataset)
            if w and (j.src_path.name, w) not in warn_seen:
                warn_seen.add((j.src_path.name, w))
                patch_warnings.append(f"{j.src_path.name}: {w}")
        asm_texts[j.job_idx] = build_asm_text(j, base_text_cache)

    print(f"All {len(asm_texts)} assembly variants generated and anchor-verified cleanly.")
    if patch_warnings:
        print("Patch warnings:")
        for w in patch_warnings:
            print(f"  [WARN] {w}")

    if args.dry_run:
        print("\nDry-run complete. Re-run without --dry-run to execute on MARS 4.5.")
        return 0

    java_exe, mars_path = rexp.resolve_java_and_mars(args.mars_jar)
    print(f"\nUsing Java: {java_exe}")
    print(f"Using MARS: {mars_path}")
    print(f"Workers: {args.workers} | Timeout: {args.timeout}s | Max steps: {args.max_steps}")

    # Backup existing raw_results.csv once so pilot data is never lost
    backup_path = SCRIPT_DIR / "raw_results_pilot142.csv"
    if args.out_csv.resolve() == (SCRIPT_DIR / "raw_results.csv").resolve() and args.out_csv.is_file() and not backup_path.is_file():
        shutil.copy2(args.out_csv, backup_path)
        print(f"Backed up existing raw_results.csv -> {backup_path.name}")

    t_start = time.perf_counter()
    all_rows_by_idx: Dict[int, Dict[str, object]] = {}
    golden_by_key: Dict[Tuple[str, str], str] = {}
    base_ic_by_key: Dict[Tuple[str, str], int] = {}

    with tempfile.TemporaryDirectory(prefix="ece342_b_") as tmp_str:
        tmpdir = Path(tmp_str)

        # ---- Phase 1a: Clean Baselines (Calibrate Golden Outputs & Baseline ICs) ----
        print(f"\n[Phase 1/3] Running {len(clean_baseline_jobs)} clean baseline runs...")
        base_errors = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = [
                ex.submit(run_one_job, j, asm_texts[j.job_idx], tmpdir, java_exe, mars_path, args.timeout, args.max_steps)
                for j in clean_baseline_jobs
            ]
            for fut in concurrent.futures.as_completed(futs):
                j, stdout, stderr, rc, timed_out, elapsed_ms = fut.result()
                cls = rexp.classify_run(j.run_mode, stdout, stderr, rc, timed_out, golden_result=None, skip_ic=False)
                key = (j.program, j.dataset.dataset_id)
                if cls["status"] == "NEEDS_GOLDEN" and cls["extracted_result"] and cls["instruction_count"] is not None:
                    golden = str(cls["extracted_result"])
                    golden_by_key[key] = golden
                    base_ic_by_key[key] = int(cls["instruction_count"])
                    cls["status"] = "OK"
                    cls["outcome"] = "Masked"
                    cls["output_corrupted"] = False
                else:
                    base_errors += 1
                    golden = str(cls["extracted_result"] or "")
                    print(f"  [BASE FAIL] {j.program}/{j.dataset.dataset_id} status={cls['status']} outcome={cls['outcome']} err={rexp.clip_snippet(stderr, 120)}")
                all_rows_by_idx[j.job_idx] = make_csv_row(
                    j, cls, rc, timed_out, elapsed_ms, golden, base_ic_by_key.get(key), stdout, stderr
                )

        if base_errors > 0:
            print(f"\nABORT: {base_errors} clean baseline run(s) failed calibration.", file=sys.stderr)
            return 2

        # ---- Phase 1b: Clean Protected Pre-Flight Check ----
        print(f"[Phase 2/3] Pre-flight checking {len(clean_protected_jobs)} clean protected runs...")
        prot_failures = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = [
                ex.submit(run_one_job, j, asm_texts[j.job_idx], tmpdir, java_exe, mars_path, args.timeout, args.max_steps)
                for j in clean_protected_jobs
            ]
            for fut in concurrent.futures.as_completed(futs):
                j, stdout, stderr, rc, timed_out, elapsed_ms = fut.result()
                key = (j.program, j.dataset.dataset_id)
                golden = golden_by_key[key]
                cls = rexp.classify_run(j.run_mode, stdout, stderr, rc, timed_out, golden_result=golden, skip_ic=False)
                if cls["status"] != "OK" or cls["outcome"] != "Masked" or cls["false_positive"]:
                    prot_failures += 1
                    print(
                        f"  [PROT FAIL] {j.program}/{j.protection}/{j.dataset.dataset_id} "
                        f"status={cls['status']} outcome={cls['outcome']} fp={cls['false_positive']} "
                        f"got={cls['extracted_result']!r} expected={golden!r}"
                    )
                all_rows_by_idx[j.job_idx] = make_csv_row(
                    j, cls, rc, timed_out, elapsed_ms, golden, base_ic_by_key.get(key), stdout, stderr
                )

        if prot_failures > 0:
            print(
                f"\nABORT: {prot_failures} clean protected run(s) failed pre-flight check "
                f"(mismatch, crash, or false-positive DETECTED). Fix before running 2,158 fault runs!",
                file=sys.stderr,
            )
            return 3
        print("  Pre-flight OK: 0 mismatches, 0 false positives across all clean protected runs!")

        # ---- Phase 2: Full Fault-Injection Campaign ----
        print(f"[Phase 3/3] Executing {len(injected_jobs)} fault-injected runs on {args.workers} workers...")
        done = 0
        t_fi = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = [
                ex.submit(run_one_job, j, asm_texts[j.job_idx], tmpdir, java_exe, mars_path, args.timeout, args.max_steps)
                for j in injected_jobs
            ]
            for fut in concurrent.futures.as_completed(futs):
                j, stdout, stderr, rc, timed_out, elapsed_ms = fut.result()
                key = (j.program, j.dataset.dataset_id)
                golden = golden_by_key[key]
                cls = rexp.classify_run(j.run_mode, stdout, stderr, rc, timed_out, golden_result=golden, skip_ic=False)
                all_rows_by_idx[j.job_idx] = make_csv_row(
                    j, cls, rc, timed_out, elapsed_ms, golden, base_ic_by_key.get(key), stdout, stderr
                )
                done += 1
                if done % 200 == 0 or done == len(injected_jobs):
                    elapsed_fi = time.perf_counter() - t_fi
                    rate = done / max(elapsed_fi, 0.001)
                    eta = (len(injected_jobs) - done) / max(rate, 0.001)
                    print(f"  Progress: {done}/{len(injected_jobs)} ({elapsed_fi:.1f}s elapsed, {rate:.1f} runs/s, ETA ~{eta:.0f}s)")

    # Write deterministic CSV outputs
    ordered_rows = [all_rows_by_idx[k] for k in sorted(all_rows_by_idx.keys())]
    args.out_csv.parent.mkdir(parents=True, exist_ok=True)
    with args.out_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=OUTPUT_COLUMNS)
        w.writeheader()
        w.writerows(ordered_rows)

    manifest_cols = [
        "run_id", "program", "run_mode", "protection", "fi_target",
        "bit_position", "xor_mask", "dataset_id", "dataset_summary",
        "occurrence_k", "seed", "golden_result", "baseline_instructions",
    ]
    with args.manifest_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=manifest_cols)
        w.writeheader()
        for r in ordered_rows:
            w.writerow({
                "run_id": r["run_id"],
                "program": r["program"],
                "run_mode": r["run_mode"],
                "protection": r["protection"],
                "fi_target": r["fi_target"],
                "bit_position": r["bit_position"],
                "xor_mask": r["xor_mask"],
                "dataset_id": r["dataset_id"],
                "dataset_summary": r["dataset_summary"],
                "occurrence_k": r["occurrence_k"],
                "seed": args.seed,
                "golden_result": r["golden_result"],
                "baseline_instructions": r["baseline_instructions"],
            })

    # ---- Quality Gate Verification ----
    fi_rows = [r for r in ordered_rows if r["run_mode"] == "fault_injected"]
    clean_rows = [r for r in ordered_rows if r["run_mode"] != "fault_injected"]
    dup_check = set()
    dups = 0
    pair_counts: Counter = Counter()
    pair_bit_counts: Dict[Tuple[str, str], Counter] = defaultdict(Counter)
    outcome_all: Counter = Counter()
    outcome_by_bit: Dict[str, Counter] = defaultdict(Counter)
    asm_errs = 0
    fps = 0

    for r in ordered_rows:
        if r["status"] != "OK":
            asm_errs += 1
        if r["false_positive"] is True or str(r["false_positive"]).lower() == "true":
            fps += 1
    for r in fi_rows:
        key = (r["program"], r["protection"], r["fi_target"], r["bit_position"], r["dataset_id"], r["occurrence_k"])
        if key in dup_check:
            dups += 1
        dup_check.add(key)
        pk = (r["program"], r["fi_target"])
        pair_counts[pk] += 1
        pair_bit_counts[pk][r["bit_position"]] += 1
        outcome_all[r["outcome"]] += 1
        outcome_by_bit[r["bit_position"]][r["outcome"]] += 1

    min_pair_actual = min(pair_counts.values()) if pair_counts else 0
    max_pair_actual = max(pair_counts.values()) if pair_counts else 0
    unbalanced_pairs = [
        pk for pk, bc in pair_bit_counts.items() if bc["bit0"] != bc["bit31"]
    ]
    total_sec = time.perf_counter() - t_start

    print("\n=== QUALITY GATE SUMMARY ===")
    print(f"Elapsed total      : {total_sec:.1f}s ({total_sec/60.0:.2f} min)")
    print(f"Saved results CSV  : {args.out_csv}")
    print(f"Saved manifest CSV : {args.manifest_csv}")
    print(f"Clean rows         : {len(clean_rows)} | False positives: {fps}")
    print(f"Fault-injected rows: {len(fi_rows)} (unique tuples: {len(dup_check)}, duplicates: {dups})")
    print(f"Program x Target   : {len(pair_counts)} pairs | min={min_pair_actual}, max={max_pair_actual} | unbalanced bit0/bit31={len(unbalanced_pairs)}")
    print(f"Non-OK status rows : {asm_errs}")
    print(f"Outcomes (ALL)     : {dict(sorted(outcome_all.items()))}")
    print(f"Outcomes (bit0)    : {dict(sorted(outcome_by_bit['bit0'].items()))}")
    print(f"Outcomes (bit31)   : {dict(sorted(outcome_by_bit['bit31'].items()))}")

    if args.limit_datasets == 0 and (dups > 0 or asm_errs > 0 or fps > 0 or min_pair_actual < args.min_per_pair or unbalanced_pairs):
        print("WARNING: One or more quality gates failed! Inspect output above.", file=sys.stderr)
        return 4
    print("ALL QUALITY GATES PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())