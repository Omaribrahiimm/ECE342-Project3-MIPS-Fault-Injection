#!/usr/bin/env python3
"""
Populates the 'Raw_Results' tab of experiment_results.xlsx directly from raw_results.csv:
  - Creates a one-time backup (experiment_results_pilot142.xlsx) before overwriting
  - Writes updated headers (including dataset_id, dataset_summary, occurrence_k)
  - Clears old values safely (no delete_rows, reducing #REF! risk)
  - Expands Excel Table ref if Raw_Results uses a structured table
  - Audits formulas in all other tabs for hardcoded row caps (e.g., 156), #REF!, or old "0"/"31" filters

Usage:
  python update_excel_from_csv.py --csv raw_results.csv --xlsx experiment_results.xlsx
"""
from __future__ import annotations

import argparse
import csv
import re
import shutil
from pathlib import Path
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter


def cast_value(val: str):
    if val is None or val == "":
        return None
    s = val.strip()
    low = s.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if re.fullmatch(r"-?\d+\.\d+", s):
        return float(s)
    return val


def audit_formulas(wb, new_last_row: int):
    print("\n=== Workbook Formula Audit (checking tabs other than Raw_Results) ===")
    row_ref_re = re.compile(r"Raw_Results![$]?[A-Z]+[$]?(\d+):[$]?[A-Z]+[$]?(\d+)")
    old_bit_re = re.compile(r',\s*"(?:0|31)"\s*[,)]')
    warnings = 0
    total_formulas = 0

    for name in wb.sheetnames:
        if name == "Raw_Results":
            continue
        ws = wb[name]
        for row in ws.iter_rows():
            for cell in row:
                v = cell.value
                if isinstance(v, str) and v.startswith("="):
                    total_formulas += 1
                    coord = f"{name}!{cell.coordinate}"
                    if "#REF!" in v:
                        print(f"  [REF ERROR] {coord}: {v[:120]}")
                        warnings += 1
                    for m in row_ref_re.finditer(v):
                        end_row = int(m.group(2))
                        if end_row < new_last_row:
                            print(f"  [ROW CAP < {new_last_row}] {coord}: ends at row {end_row} -> {v[:120]}")
                            warnings += 1
                    if "Raw_Results" in v and old_bit_re.search(v):
                        print(f"  [CHECK BIT FILTER] {coord}: uses \"0\"/\"31\" -> {v[:120]}")
                        warnings += 1

    print(f"Checked {total_formulas} formulas across other tabs. Warnings: {warnings}")
    if warnings > 0:
        print("  Tip: Update flagged ranges/filters in Excel (or open & inspect before submitting).")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", type=Path, default=Path("raw_results.csv"))
    ap.add_argument("--xlsx", type=Path, default=Path("experiment_results.xlsx"))
    ap.add_argument("--out", type=Path, default=None, help="Output xlsx (defaults to overwriting --xlsx)")
    args = ap.parse_args()

    out_path = args.out or args.xlsx
    backup_path = args.xlsx.with_name(f"{args.xlsx.stem}_pilot142{args.xlsx.suffix}")
    if out_path.resolve() == args.xlsx.resolve() and args.xlsx.is_file() and not backup_path.is_file():
        shutil.copy2(args.xlsx, backup_path)
        print(f"Backed up existing workbook -> {backup_path.name}")

    wb = load_workbook(args.xlsx)
    ws = wb["Raw_Results"]

    with args.csv.open("r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        headers = next(reader, [])
        data_rows = list(reader)

    old_headers = [ws.cell(row=1, column=c).value for c in range(1, max(ws.max_column, len(headers)) + 1)]
    for c_idx, h in enumerate(headers):
        if c_idx < len(old_headers) and old_headers[c_idx] not in (None, "", h):
            print(f"  [HEADER WARN] col {c_idx + 1}: sheet had {old_headers[c_idx]!r}, CSV has {h!r}")
        ws.cell(row=1, column=c_idx + 1, value=h)

    # Clear old cell values safely (without delete_rows shifting references)
    clear_max_row = ws.max_row
    clear_max_col = max(ws.max_column, len(headers))
    for r_idx in range(2, clear_max_row + 1):
        for c_idx in range(1, clear_max_col + 1):
            if ws.cell(row=r_idx, column=c_idx).value is not None:
                ws.cell(row=r_idx, column=c_idx).value = None

    for i, row in enumerate(data_rows, start=2):
        for c_idx, val in enumerate(row, start=1):
            ws.cell(row=i, column=c_idx, value=cast_value(val))

    new_last_row = len(data_rows) + 1
    last_col_letter = get_column_letter(len(headers))
    for tbl in ws.tables.values():
        if tbl.ref.upper().startswith("A1:"):
            old_ref = tbl.ref
            tbl.ref = f"A1:{last_col_letter}{new_last_row}"
            print(f"Updated Excel table '{tbl.displayName}' ref: {old_ref} -> {tbl.ref}")

    audit_formulas(wb, new_last_row=new_last_row)
    wb.save(out_path)
    print(f"\nImported {len(data_rows)} rows ({len(headers)} columns) from {args.csv} into {out_path} (Raw_Results tab).")


if __name__ == "__main__":
    main()