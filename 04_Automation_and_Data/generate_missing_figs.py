#!/usr/bin/env python3
"""
Regenerates the three remaining figures referenced in 06_IEEE_Paper/main.tex:
  - fig2_outcome_by_program.png/.pdf
  - fig3_protection_effectiveness.png/.pdf
  - fig5_target_bit_heatmap.png/.pdf
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

OUTCOMES = ["Detected", "SDC", "Crash", "Hang", "Masked"]
OUTCOME_COLORS = {
    "Detected": "#2E7D6F",
    "SDC": "#C47D2B",
    "Crash": "#A63A3A",
    "Hang": "#5E4B8B",
    "Masked": "#6E7F91",
}
PROGRAMS = ["bubble_sort", "fibonacci", "matrix_multiplication", "array_checksum"]
PROG_LABELS = {
    "bubble_sort": "Bubble Sort",
    "fibonacci": "Fibonacci",
    "matrix_multiplication": "MatMul",
    "array_checksum": "Checksum",
}
PROTECTIONS = ["none", "redundancy", "abft_checksum", "pointer_val"]
PROT_LABELS = {
    "none": "Unprotected",
    "redundancy": "Redundancy\n(EDDI)",
    "abft_checksum": "ABFT\nChecksum",
    "pointer_val": "Pointer\nValidation",
}
TARGET_ORDER = [
    "FI-DATA", "FI-ACCUM", "FI-ARITH", "FI-COUNTER",
    "FI-INNER", "FI-PTR", "FI-RA", "FI-OUTER", "FI-COL",
]


def norm_bit(val) -> str:
    s = str(val or "").strip().lower()
    if s in ("0", "bit0", "bit 0"):
        return "bit0"
    if s in ("31", "bit31", "bit 31"):
        return "bit31"
    return s


def load_fi_df(csv_path: Path) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    mode_col = "run_mode" if "run_mode" in df.columns else ("run_type" if "run_type" in df.columns else None)
    if mode_col:
        df = df[df[mode_col].astype(str).str.strip() == "fault_injected"]
    if "status" in df.columns:
        df = df[df["status"].astype(str).str.strip().str.upper() == "OK"]
    df = df.copy()
    df["_bit"] = df["bit_position"].apply(norm_bit)
    df = df[df["_bit"].isin(["bit0", "bit31"])]
    return df


def pct_map(sub: pd.DataFrame) -> dict[str, float]:
    n = len(sub)
    return {o: (float((sub["outcome"] == o).sum()) / n * 100.0 if n > 0 else 0.0) for o in OUTCOMES}


def plot_fig2(fi: pd.DataFrame, out_dir: Path) -> None:
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.edgecolor": "#222222", "axes.linewidth": 0.9})
    fig, ax = plt.subplots(figsize=(10.2, 5.4), dpi=300)

    x_centers = np.arange(len(PROGRAMS)) * 1.15
    bar_w = 0.38
    offsets = {"bit0": -bar_w / 2 - 0.02, "bit31": bar_w / 2 + 0.02}

    tick_pos = []
    tick_lbl = []
    for i, prog in enumerate(PROGRAMS):
        for bit, short in [("bit0", "B0"), ("bit31", "B31")]:
            sub = fi[(fi["program"] == prog) & (fi["_bit"] == bit)]
            pm = pct_map(sub)
            xpos = x_centers[i] + offsets[bit]
            bottom = 0.0
            for o in OUTCOMES:
                h = pm[o]
                if h > 0:
                    ax.bar(
                        xpos, h, bar_w, bottom=bottom,
                        color=OUTCOME_COLORS[o], edgecolor="white", linewidth=0.5,
                        label=o if (i == 0 and bit == "bit0") else None,
                        zorder=3,
                    )
                    if h >= 8.0:
                        ax.text(xpos, bottom + h / 2, f"{h:.0f}%",
                                ha="center", va="center", fontsize=7.6, color="white", fontweight="bold", zorder=4)
                    bottom += h
            tick_pos.append(xpos)
            tick_lbl.append(f"{short}\n(n={len(sub)})")
        ax.text(x_centers[i], -14.0, PROG_LABELS[prog], ha="center", va="top", fontsize=10.0, fontweight="bold")

    ax.set_xticks(tick_pos)
    ax.set_xticklabels(tick_lbl, fontsize=8.3)
    ax.set_ylim(0, 102)
    ax.set_ylabel("Share of Injected Runs (%)", fontsize=10.8, fontweight="bold")
    ax.set_title("Outcome Distribution by Benchmark and Injected Bit (B0 vs. B31)",
                 fontsize=12.6, fontweight="bold", pad=28)
    handles = [plt.Rectangle((0, 0), 1, 1, color=OUTCOME_COLORS[o]) for o in OUTCOMES]
    ax.legend(handles, OUTCOMES, loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=5, frameon=False, fontsize=9.2)
    ax.grid(axis="y", linestyle="--", alpha=0.45, color="#AAAAAA", zorder=0)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    plt.subplots_adjust(bottom=0.20, top=0.84, left=0.08, right=0.98)
    plt.savefig(out_dir / "fig2_outcome_by_program.png", dpi=300)
    plt.savefig(out_dir / "fig2_outcome_by_program.pdf")
    plt.close(fig)


def plot_fig3(fi: pd.DataFrame, out_dir: Path) -> None:
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.edgecolor": "#222222", "axes.linewidth": 0.9})
    fig, ax = plt.subplots(figsize=(9.2, 5.2), dpi=300)

    x = np.arange(len(PROTECTIONS))
    w = 0.56
    bottoms = np.zeros(len(PROTECTIONS))

    for o in OUTCOMES:
        vals = []
        for prot in PROTECTIONS:
            sub = fi[fi["protection"] == prot]
            vals.append(pct_map(sub)[o])
        vals = np.array(vals)
        bars = ax.bar(x, vals, w, bottom=bottoms, color=OUTCOME_COLORS[o],
                      edgecolor="white", linewidth=0.6, label=o, zorder=3)
        for b, v, bot in zip(bars, vals, bottoms):
            if v >= 6.0:
                ax.text(b.get_x() + b.get_width() / 2, bot + v / 2, f"{v:.1f}%",
                        ha="center", va="center", fontsize=8.5, color="white", fontweight="bold", zorder=4)
        bottoms += vals

    ns = [int((fi["protection"] == p).sum()) for p in PROTECTIONS]
    ax.set_xticks(x)
    ax.set_xticklabels([f"{PROT_LABELS[p]}\n(n={n:,})" for p, n in zip(PROTECTIONS, ns)], fontsize=9.8)
    ax.set_ylim(0, 102)
    ax.set_ylabel("Share of Injected Runs (%)", fontsize=10.8, fontweight="bold")
    ax.set_title("Outcome Distribution Across Software-Protection Schemes",
                 fontsize=12.6, fontweight="bold", pad=28)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=5, frameon=False, fontsize=9.2)
    ax.grid(axis="y", linestyle="--", alpha=0.45, color="#AAAAAA", zorder=0)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    plt.tight_layout()
    plt.savefig(out_dir / "fig3_protection_effectiveness.png", dpi=300)
    plt.savefig(out_dir / "fig3_protection_effectiveness.pdf")
    plt.close(fig)


def plot_fig5(fi: pd.DataFrame, out_dir: Path) -> None:
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.edgecolor": "#222222", "axes.linewidth": 0.9})
    present = list(fi["fi_target"].dropna().astype(str).str.strip().unique())
    targets = [t for t in TARGET_ORDER if t in present] + sorted(t for t in present if t not in TARGET_ORDER)
    bits = [("bit0", "Bit 0 (LSB)"), ("bit31", "Bit 31 (MSB)")]

    mat = np.zeros((len(targets), 2))
    labels = []
    for r_idx, t in enumerate(targets):
        row_lbls = []
        for c_idx, (bit, _) in enumerate(bits):
            sub = fi[(fi["fi_target"] == t) & (fi["_bit"] == bit)]
            n = len(sub)
            if n == 0:
                mat[r_idx, c_idx] = 0.0
                row_lbls.append("N/A")
                continue
            unmit = int(sub["outcome"].isin(["SDC", "Crash", "Hang"]).sum())
            rate = unmit / n * 100.0
            mat[r_idx, c_idx] = rate
            vc = sub["outcome"].value_counts()
            dom = sorted(vc.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
            row_lbls.append(f"{rate:.1f}%\n({dom}, n={n})")
        labels.append(row_lbls)

    fig, ax = plt.subplots(figsize=(6.4, max(5.2, len(targets) * 0.62)), dpi=300)
    im = ax.imshow(mat, cmap="YlOrRd", vmin=0, vmax=100, aspect="auto")

    for r_idx in range(len(targets)):
        for c_idx in range(2):
            val = mat[r_idx, c_idx]
            txt_color = "white" if val >= 60.0 else "#1A1A1A"
            ax.text(c_idx, r_idx, labels[r_idx][c_idx],
                    ha="center", va="center", fontsize=8.8, fontweight="bold", color=txt_color)

    ax.set_xticks([0, 1])
    ax.set_xticklabels([b[1] for b in bits], fontsize=10.2, fontweight="bold")
    ax.set_yticks(range(len(targets)))
    ax.set_yticklabels(targets, fontsize=9.8, fontweight="bold")
    ax.set_title("Unmitigated Failure Rate (SDC+Crash+Hang)\nby Target Site and Bit Position",
                 fontsize=11.4, fontweight="bold", pad=12)

    cbar = fig.colorbar(im, ax=ax, fraction=0.055, pad=0.04)
    cbar.set_label("Unmitigated Failure Rate (%)", fontsize=9.5, fontweight="bold")

    plt.tight_layout()
    plt.savefig(out_dir / "fig5_target_bit_heatmap.png", dpi=300)
    plt.savefig(out_dir / "fig5_target_bit_heatmap.pdf")
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", type=Path, default=Path("raw_results.csv"))
    ap.add_argument("--out-dir", type=Path, default=Path("."))
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    fi = load_fi_df(args.csv)
    plot_fig2(fi, args.out_dir)
    plot_fig3(fi, args.out_dir)
    plot_fig5(fi, args.out_dir)
    print(f"Generated fig2, fig3, fig5 (.png & .pdf) in {args.out_dir.resolve()} from {len(fi)} FI runs.")


if __name__ == "__main__":
    main()