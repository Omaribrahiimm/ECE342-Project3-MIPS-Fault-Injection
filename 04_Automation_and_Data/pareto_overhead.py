#!/usr/bin/env python3
"""
Compute detection-per-overhead, SDC reduction, and Pareto optimality from summary_stats.json.
Fixed for updated analyze_and_plot.py:
  - Supports mean_overhead_pct_macro_by_program (default) and mean_overhead_pct_run_weighted
  - Computes percentages directly from raw counts/n (no double rounding)
  - Saves both PNG (300 dpi) and PDF
  - Uses clean labels & avoids annotation clipping
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

PROT_LABELS = {
    "none": "Unprotected",
    "redundancy": "Redundancy (EDDI)",
    "abft_checksum": "ABFT Checksum",
    "pointer_val": "Pointer Validation",
}

OFFSETS = {
    "none": (10, 6),
    "pointer_val": (-12, -26),
    "abft_checksum": (10, -18),
    "redundancy": (-85, -24),
}


def pick_overhead(info: dict, oh_mode: str) -> float:
    if oh_mode == "macro" and "mean_overhead_pct_macro_by_program" in info:
        return float(info["mean_overhead_pct_macro_by_program"])
    if oh_mode == "run_weighted" and "mean_overhead_pct_run_weighted" in info:
        return float(info["mean_overhead_pct_run_weighted"])
    if "mean_overhead_pct" in info:
        return float(info["mean_overhead_pct"])
    raise KeyError(f"Overhead key not found for mode '{oh_mode}'. Keys: {list(info.keys())}")


def raw_pct(info: dict, outcome: str) -> float:
    n = int(info["n"])
    if n <= 0:
        return 0.0
    if "counts" in info and outcome in info["counts"]:
        return float(info["counts"][outcome]) / n * 100.0
    return float(info["pcts"][outcome])


def main() -> None:
    parser = argparse.ArgumentParser(description="Compute detection-per-overhead and SDC reduction metrics.")
    parser.add_argument("--stats", default="summary_stats.json", help="Path to summary_stats.json")
    parser.add_argument("--out-dir", default="extensions_out", help="Output directory")
    parser.add_argument("--oh-mode", choices=["macro", "run_weighted"], default="macro",
                        help="Overhead aggregation across programs (default: macro = equal weight per program)")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    stats = json.loads(Path(args.stats).read_text(encoding="utf-8"))
    by_prot = stats["by_protection"]
    baseline_sdc_raw = raw_pct(by_prot["none"], "SDC")

    rows = []
    for scheme, info in by_prot.items():
        oh = pick_overhead(info, args.oh_mode)
        det = raw_pct(info, "Detected")
        sdc = raw_pct(info, "SDC")
        crash = raw_pct(info, "Crash")
        hang = raw_pct(info, "Hang")
        masked = raw_pct(info, "Masked")

        sdc_red_pp = baseline_sdc_raw - sdc
        sdc_red_rel = (sdc_red_pp / baseline_sdc_raw * 100.0) if baseline_sdc_raw > 0 else 0.0
        det_per_10_oh = (det / (oh / 10.0)) if oh > 0 else 0.0
        sdc_red_per_10_oh = (sdc_red_pp / (oh / 10.0)) if oh > 0 else 0.0

        rows.append({
            "scheme": scheme,
            "n": int(info["n"]),
            "oh_raw": oh,
            "det_raw": det,
            "sdc_raw": sdc,
            "crash_raw": crash,
            "hang_raw": hang,
            "masked_raw": masked,
            "sdc_red_pp_raw": sdc_red_pp,
            "sdc_red_rel_raw": sdc_red_rel,
            "det_per_10_oh_raw": det_per_10_oh,
            "sdc_red_per_10_oh_raw": sdc_red_per_10_oh,
        })

    df = pd.DataFrame(rows)

    # Pareto optimality on raw (unrounded) metrics: higher Detected, lower SDC, lower Overhead
    pareto_flags = []
    for i, r_i in df.iterrows():
        dominated = False
        for j, r_j in df.iterrows():
            if i == j:
                continue
            better_or_eq = (
                r_j["det_raw"] >= r_i["det_raw"]
                and r_j["sdc_raw"] <= r_i["sdc_raw"]
                and r_j["oh_raw"] <= r_i["oh_raw"]
            )
            strictly_better = (
                r_j["det_raw"] > r_i["det_raw"]
                or r_j["sdc_raw"] < r_i["sdc_raw"]
                or r_j["oh_raw"] < r_i["oh_raw"]
            )
            if better_or_eq and strictly_better:
                dominated = True
                break
        pareto_flags.append(not dominated)

    df["pareto_optimal"] = pareto_flags

    # Rounded CSV export
    csv_df = pd.DataFrame({
        "scheme": df["scheme"],
        "n": df["n"],
        "oh_mode": args.oh_mode,
        "mean_overhead_pct": df["oh_raw"].round(2),
        "detected_pct": df["det_raw"].round(2),
        "sdc_pct": df["sdc_raw"].round(2),
        "crash_pct": df["crash_raw"].round(2),
        "hang_pct": df["hang_raw"].round(2),
        "masked_pct": df["masked_raw"].round(2),
        "sdc_reduction_pp": df["sdc_red_pp_raw"].round(2),
        "sdc_reduction_rel_pct": df["sdc_red_rel_raw"].round(2),
        "det_per_10pct_oh": df["det_per_10_oh_raw"].round(3),
        "sdc_red_per_10pct_oh": df["sdc_red_per_10_oh_raw"].round(3),
        "pareto_optimal": df["pareto_optimal"],
    })
    csv_df.to_csv(out_dir / "pareto_summary.csv", index=False)

    # Scatter plot (PNG + PDF)
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.edgecolor": "#222222", "axes.linewidth": 0.9})
    fig, ax = plt.subplots(figsize=(8.6, 5.2), dpi=300)

    colors = {
        "none": "#6E7F91",
        "redundancy": "#2E5F8A",
        "abft_checksum": "#2E7D6F",
        "pointer_val": "#C47D2B",
    }

    for _, r in df.iterrows():
        s = r["scheme"]
        marker = "o" if r["pareto_optimal"] else "X"
        ax.scatter(
            r["oh_raw"], r["det_raw"],
            s=max(r["n"] * 0.6, 90),
            color=colors.get(s, "#444444"),
            edgecolor="#1A1A1A", linewidth=0.9, marker=marker, zorder=4,
        )
        dx, dy = OFFSETS.get(s, (8, 6))
        label = f"{PROT_LABELS.get(s, s)}\n({r['sdc_raw']:.1f}% SDC, n={int(r['n'])})"
        ax.annotate(
            label, (r["oh_raw"], r["det_raw"]),
            xytext=(dx, dy), textcoords="offset points",
            fontsize=8.6, fontweight="bold" if r["pareto_optimal"] else "normal",
            bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="#CCCCCC", alpha=0.9),
            zorder=5,
        )

    pareto_df = df[df["pareto_optimal"]].sort_values("oh_raw")
    if len(pareto_df) >= 2:
        ax.plot(
            pareto_df["oh_raw"], pareto_df["det_raw"],
            linestyle="--", color="#222222", linewidth=1.4, label="Pareto Frontier", zorder=3,
        )
        ax.legend(loc="upper left", frameon=True, facecolor="white", edgecolor="#DDDDDD")

    max_oh = max(df["oh_raw"].max(), 10.0)
    max_det = max(df["det_raw"].max(), 10.0)
    ax.set_xlim(-8.0, max_oh * 1.18 + 8.0)
    ax.set_ylim(-10.0, min(108.0, max_det * 1.2 + 8.0))
    ax.set_xlabel(f"Mean Dynamic Instruction Overhead ({'Macro' if args.oh_mode == 'macro' else 'Run-Weighted'}, %)",
                  fontsize=10.5, fontweight="bold")
    ax.set_ylabel("Fault Detection Rate (%)", fontsize=10.5, fontweight="bold")
    ax.set_title("Protection Efficiency: Detection vs. Mean Instruction Overhead",
                 fontsize=12.2, fontweight="bold", pad=12)
    ax.grid(True, linestyle=":", alpha=0.65, color="#AAAAAA", zorder=0)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    plt.tight_layout()
    plt.savefig(out_dir / "pareto_detection_vs_overhead.png", dpi=300)
    plt.savefig(out_dir / "pareto_detection_vs_overhead.pdf")
    plt.close(fig)

    # LaTeX table (direct 2-decimal formatting from raw floats)
    tex_lines = [
        f"% Auto-generated by pareto_overhead.py (oh_mode={args.oh_mode})",
        "\\begin{table}[!htbp]",
        "\\caption{Cost-Effectiveness and Pareto Analysis of Software Protections}",
        "\\label{tab:pareto_efficiency}",
        "\\centering",
        "\\resizebox{\\columnwidth}{!}{%",
        "\\begin{tabular}{lrrrrr}",
        "\\toprule",
        "Scheme & OH\\% & Det.\\% & SDC Red.\\ (pp) & Det./10\\% OH & Pareto \\\\",
        "\\midrule",
    ]
    for _, r in df.iterrows():
        esc_scheme = str(r["scheme"]).replace("_", "\\_")
        p_flag = "Yes" if r["pareto_optimal"] else "No"
        tex_lines.append(
            f"{esc_scheme} & {r['oh_raw']:.2f} & {r['det_raw']:.2f} & "
            f"{r['sdc_red_pp_raw']:.2f} & {r['det_per_10_oh_raw']:.2f} & {p_flag} \\\\"
        )
    tex_lines += [
        "\\bottomrule",
        "\\end{tabular}%",
        "}",
        "\\end{table}",
        "",
    ]
    (out_dir / "pareto_table.tex").write_text("\n".join(tex_lines), encoding="utf-8")

    print(csv_df[["scheme", "n", "mean_overhead_pct", "detected_pct", "sdc_pct", "sdc_reduction_pp", "det_per_10pct_oh", "pareto_optimal"]].to_string(index=False))
    print(f"Saved pareto artifacts to {out_dir.resolve()} (oh_mode={args.oh_mode})")


if __name__ == "__main__":
    main()