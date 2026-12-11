#!/usr/bin/env python3
"""
Reproduce the NH3 + CH3Br A-versus-D analysis used for the QM_eMMa manuscript.

Input tree (relative to this script):
  ../03_wtmetaA/{000_025,...,250_275}/raw/
  ../04_wtmetaD/{000_025,...,250_275}/raw/

The script:
  1. concatenates the block-specific COLVAR files onto a global 0-275 ps axis;
  2. finds the first product->reactant xi=0 crossing after product sampling;
  3. truncates the cumulative HILLS history at the corresponding global deposition time;
  4. reconstructs both 1D free-energy profiles on the same xi grid;
  5. reports DeltaG^‡, DeltaG_0, A-D differences and the reactant-aligned RMSD;
  6. writes the manuscript FES+CV figure and a separate distance-vs-time figure.

Important:
PLUMED HILLS time restarts at each scheduler continuation in these calculations.
Therefore the global hill time is reconstructed from deposition order:
    t_global = hill_index * 0.15 ps
because PACE=150 steps and dt=1 fs for the complete reactive trajectory.

The Gaussian summation below uses the hill heights already stored by PLUMED.
It reproduces the PLUMED sum_hills convention used for this data set to within
the grid/interpolation precision relevant to the reported values.
"""

from pathlib import Path
import argparse
import json
import math
import re

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt


BLOCKS = [
    ("000_025", 0, 25),
    ("025_050", 25, 50),
    ("050_075", 50, 75),
    ("075_100", 75, 100),
    ("100_125", 100, 125),
    ("125_150", 125, 150),
    ("150_175", 150, 175),
    ("175_200", 175, 200),
    ("200_225", 200, 225),
    ("225_250", 225, 250),
    ("250_275", 250, 275),
]

HILL_INTERVAL_PS = 0.15
PRODUCT_THRESHOLD_A = 0.5
GRID_MIN_A = -2.6
GRID_MAX_A = 4.4
GRID_DX_A = 0.005


def parse_plumed_table(path: Path) -> pd.DataFrame:
    columns = None
    rows = []
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            if line.startswith("#! FIELDS"):
                columns = line.split()[2:]
                continue
            if line.startswith("#"):
                continue
            rows.append([float(x) for x in line.split()])
    if columns is None:
        raise RuntimeError(f"No '#! FIELDS' header found in {path}")
    return pd.DataFrame(rows, columns=columns)


def find_colvar(raw_dir: Path, start: int, end: int) -> Path:
    expected = raw_dir / f"COLVAR_NH3_CH3Br_{start}_{end}PS"
    if expected.exists():
        return expected

    # Historical first block may use the shorter source name.
    if start == 0:
        fallback = raw_dir / "COLVAR_NH3_CH3Br"
        if fallback.exists():
            return fallback

    candidates = sorted(raw_dir.glob("COLVAR_NH3_CH3Br*"))
    if len(candidates) == 1:
        return candidates[0]
    raise FileNotFoundError(
        f"Could not identify the block-specific COLVAR in {raw_dir}; "
        f"candidates={candidates}"
    )


def load_branch_colvars(branch_dir: Path) -> pd.DataFrame:
    frames = []
    for block, start, end in BLOCKS:
        raw = branch_dir / block / "raw"
        path = find_colvar(raw, start, end)
        df = parse_plumed_table(path).copy()
        required = {"time", "cbr", "cn", "xi"}
        missing = required.difference(df.columns)
        if missing:
            raise RuntimeError(f"{path} lacks columns: {sorted(missing)}")
        df["block"] = block
        df["time_global_ps"] = df["time"] + float(start)
        frames.append(df)

    merged = (
        pd.concat(frames, ignore_index=True)
        .sort_values("time_global_ps", kind="mergesort")
        .reset_index(drop=True)
    )

    # Remove exact duplicate global-time rows only if they are identical;
    # block boundaries normally do not duplicate a frame in these data.
    return merged


def product_to_reactant_crossing(df: pd.DataFrame, product_threshold: float):
    xi = df["xi"].to_numpy()
    time = df["time_global_ps"].to_numpy()

    product_hits = np.flatnonzero(xi > product_threshold)
    if len(product_hits) == 0:
        raise RuntimeError(
            f"Product region xi>{product_threshold:g} A was never sampled."
        )
    first_product = int(product_hits[0])

    cross = None
    for i in range(first_product + 1, len(df)):
        if xi[i - 1] > 0.0 and xi[i] <= 0.0:
            cross = i
            break
    if cross is None:
        raise RuntimeError("No product-to-reactant positive->nonpositive xi crossing found.")

    t1, t2 = time[cross - 1], time[cross]
    x1, x2 = xi[cross - 1], xi[cross]
    t_cross = t1 + (0.0 - x1) * (t2 - t1) / (x2 - x1)

    return {
        "first_product_index": first_product,
        "cross_index": cross,
        "cross_time_ps": float(t_cross),
        "last_positive_time_ps": float(t1),
        "first_nonpositive_time_ps": float(t2),
        "last_positive_xi_A": float(x1),
        "first_nonpositive_xi_A": float(x2),
    }


def load_cumulative_hills(branch_dir: Path) -> pd.DataFrame:
    path = branch_dir / "250_275" / "raw" / "HILLS_NH3_CH3Br"
    if not path.exists():
        raise FileNotFoundError(path)
    hills = parse_plumed_table(path).copy()
    required = {"xi", "sigma_xi", "height"}
    missing = required.difference(hills.columns)
    if missing:
        raise RuntimeError(f"{path} lacks columns: {sorted(missing)}")

    hills["hill_index"] = np.arange(1, len(hills) + 1)
    hills["time_global_ps"] = HILL_INTERVAL_PS * hills["hill_index"]
    return hills


def write_truncated_hills_as_csv(hills: pd.DataFrame, path: Path):
    hills.to_csv(path, index=False)


def reconstruct_fes(hills: pd.DataFrame, xgrid: np.ndarray) -> np.ndarray:
    # Negative accumulated bias from the stored, already tempered PLUMED hills.
    free = np.zeros_like(xgrid, dtype=float)
    for xi0, sigma, height in zip(
        hills["xi"].to_numpy(),
        hills["sigma_xi"].to_numpy(),
        hills["height"].to_numpy(),
    ):
        free -= height * np.exp(-0.5 * ((xgrid - xi0) / sigma) ** 2)

    # Same plotting convention as PLUMED --mintozero.
    free -= np.nanmin(free)
    return free


def characterize_profile(x: np.ndarray, free: np.ndarray):
    react_idx_all = np.flatnonzero(x < 0.0)
    prod_idx_all = np.flatnonzero(x > 0.0)

    i_r = int(react_idx_all[np.argmin(free[react_idx_all])])
    i_p = int(prod_idx_all[np.argmin(free[prod_idx_all])])

    lo, hi = sorted((i_r, i_p))
    i_ts = int(lo + np.argmax(free[lo : hi + 1]))

    dg0 = float(free[i_p] - free[i_r])
    dgdagger = float(free[i_ts] - free[i_r])

    return {
        "i_r": i_r,
        "i_ts": i_ts,
        "i_p": i_p,
        "xi_R_A": float(x[i_r]),
        "xi_TS_A": float(x[i_ts]),
        "xi_P_A": float(x[i_p]),
        "G_R_kcal_mol": float(free[i_r]),
        "G_TS_kcal_mol": float(free[i_ts]),
        "G_P_kcal_mol": float(free[i_p]),
        "dGdagger_kcal_mol": dgdagger,
        "dG0_kcal_mol": dg0,
    }


def insert_time_gaps(df: pd.DataFrame, cols, threshold=0.05):
    t = df["time_global_ps"].to_numpy()
    out = {"time": []}
    for col in cols:
        out[col] = []
    for i in range(len(df)):
        out["time"].append(t[i])
        for col in cols:
            out[col].append(df[col].iloc[i])
        if i < len(df) - 1 and (t[i + 1] - t[i]) > threshold:
            out["time"].append(np.nan)
            for col in cols:
                out[col].append(np.nan)
    return {key: np.asarray(val) for key, val in out.items()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="05_Menshutkin_A_vs_D_WTMetaD directory",
    )
    parser.add_argument(
        "--outdir",
        type=Path,
        default=None,
        help="Output directory (default: <root>/05_analysis/reproduced)",
    )
    parser.add_argument(
        "--product-threshold",
        type=float,
        default=PRODUCT_THRESHOLD_A,
        help="xi threshold used only to establish that the product region was visited",
    )
    args = parser.parse_args()

    root = args.root.resolve()
    outdir = (
        args.outdir.resolve()
        if args.outdir is not None
        else root / "05_analysis" / "reproduced"
    )
    outdir.mkdir(parents=True, exist_ok=True)

    branch_dirs = {
        "A": root / "03_wtmetaA",
        "D": root / "04_wtmetaD",
    }

    colvars = {}
    crossings = {}
    selected_hills = {}
    profiles = {}
    profile_stats = {}

    ngrid = int(round((GRID_MAX_A - GRID_MIN_A) / GRID_DX_A)) + 1
    xgrid = np.linspace(GRID_MIN_A, GRID_MAX_A, ngrid)

    for branch in ("A", "D"):
        col = load_branch_colvars(branch_dirs[branch])
        colvars[branch] = col
        col.to_csv(outdir / f"COLVAR_merged_{branch}.csv", index=False)

        crossing = product_to_reactant_crossing(col, args.product_threshold)
        crossings[branch] = crossing

        hills = load_cumulative_hills(branch_dirs[branch])
        selected = hills[hills["time_global_ps"] <= crossing["cross_time_ps"]].copy()
        selected_hills[branch] = selected
        write_truncated_hills_as_csv(
            selected,
            outdir / f"HILLS_truncated_before_backcross_{branch}.csv",
        )

        free = reconstruct_fes(selected, xgrid)
        profiles[branch] = free
        stats = characterize_profile(xgrid, free)
        stats["cross_time_ps"] = crossing["cross_time_ps"]
        stats["n_hills_used"] = int(len(selected))
        stats["last_hill_time_ps"] = float(selected["time_global_ps"].iloc[-1])
        profile_stats[branch] = stats

        pd.DataFrame(
            {
                "xi_A": xgrid,
                "DeltaG_kcal_mol_mintozero": free,
                "DeltaG_kcal_mol_reactant_aligned": free - free[stats["i_r"]],
            }
        ).to_csv(outdir / f"FES_truncated_{branch}.csv", index=False)

    # Pointwise RMSD after placing the reactant minimum of each profile at zero.
    A0 = profiles["A"] - profiles["A"][profile_stats["A"]["i_r"]]
    D0 = profiles["D"] - profiles["D"][profile_stats["D"]["i_r"]]
    rmsd = float(np.sqrt(np.mean((A0 - D0) ** 2)))

    comparison = {
        "RMSD_DeltaG_kcal_mol_reactant_aligned": rmsd,
        "DeltaDeltaGdagger_A_minus_D_kcal_mol":
            profile_stats["A"]["dGdagger_kcal_mol"]
            - profile_stats["D"]["dGdagger_kcal_mol"],
        "DeltaDeltaG0_A_minus_D_kcal_mol":
            profile_stats["A"]["dG0_kcal_mol"]
            - profile_stats["D"]["dG0_kcal_mol"],
    }

    summary_rows = []
    for branch in ("A", "D"):
        row = {"simulation": branch}
        row.update(profile_stats[branch])
        summary_rows.append(row)
    summary_rows.append({"simulation": "A_vs_D", **comparison})
    pd.DataFrame(summary_rows).to_csv(
        outdir / "A_vs_D_backcross_comparison_summary.csv", index=False
    )

    with (outdir / "crossing_times.json").open("w") as handle:
        json.dump(crossings, handle, indent=2)

    with (outdir / "A_vs_D_backcross_comparison_summary.txt").open("w") as handle:
        for branch in ("A", "D"):
            s = profile_stats[branch]
            handle.write(f"Simulation {branch}\n")
            handle.write(f"  return xi=0 crossing: {s['cross_time_ps']:.6f} ps\n")
            handle.write(f"  hills used: {s['n_hills_used']}\n")
            handle.write(f"  last retained hill: {s['last_hill_time_ps']:.2f} ps\n")
            handle.write(f"  R:  xi={s['xi_R_A']:.3f} A\n")
            handle.write(f"  TS: xi={s['xi_TS_A']:.3f} A\n")
            handle.write(f"  P:  xi={s['xi_P_A']:.3f} A\n")
            handle.write(f"  DeltaG^‡: {s['dGdagger_kcal_mol']:.3f} kcal/mol\n")
            handle.write(f"  DeltaG_0: {s['dG0_kcal_mol']:.3f} kcal/mol\n\n")

        handle.write("A vs D\n")
        handle.write(
            f"  RMSD(DeltaG), reactant aligned: "
            f"{comparison['RMSD_DeltaG_kcal_mol_reactant_aligned']:.3f} kcal/mol\n"
        )
        handle.write(
            f"  DeltaDeltaG^‡ (A-D): "
            f"{comparison['DeltaDeltaGdagger_A_minus_D_kcal_mol']:.3f} kcal/mol\n"
        )
        handle.write(
            f"  DeltaDeltaG_0 (A-D): "
            f"{comparison['DeltaDeltaG0_A_minus_D_kcal_mol']:.3f} kcal/mol\n"
        )

    # Manuscript figure: FES + complete CV histories.
    Ag = insert_time_gaps(colvars["A"], ["xi", "cbr", "cn"])
    Dg = insert_time_gaps(colvars["D"], ["xi", "cbr", "cn"])

    fig = plt.figure(figsize=(8.2, 8.4))
    ax1 = fig.add_axes([0.12, 0.56, 0.82, 0.38])
    ax2 = fig.add_axes([0.12, 0.10, 0.82, 0.34])

    ax1.plot(xgrid, profiles["A"], linewidth=2.0, label="WT-MetaD A")
    ax1.plot(xgrid, profiles["D"], linewidth=2.0, label="WT-MetaD D")
    ax1.axvline(0.0, linestyle="--", linewidth=1.4)

    point_colors = {
        "A-R": "#2ca02c",
        "D-R": "#8c564b",
        "A-TS": "#d62728",
        "D-TS": "#e377c2",
        "A-P": "#9467bd",
        "D-P": "#7f7f7f",
    }

    point_xy = {}
    for branch in ("A", "D"):
        st = profile_stats[branch]
        for kind, idx_key in (("R", "i_r"), ("TS", "i_ts"), ("P", "i_p")):
            idx = st[idx_key]
            label = f"{branch}-{kind}"
            x = xgrid[idx]
            y = profiles[branch][idx]
            point_xy[label] = (x, y)
            ax1.plot(
                [x], [y],
                marker="o", markersize=8,
                color=point_colors[label],
                linestyle="None", zorder=4,
            )

    # Publication-approved placement: R and A-TS below; products above.
    label_pos = {
        "D-R":  (point_xy["D-R"][0] + 0.06, point_xy["D-R"][1] - 1.4),
        "A-R":  (point_xy["A-R"][0] + 0.06, point_xy["A-R"][1] - 1.4),
        "A-TS": (point_xy["A-TS"][0] + 0.06, point_xy["A-TS"][1] - 4.5),
        "D-TS": (point_xy["D-TS"][0] + 0.06, point_xy["D-TS"][1] + 1.1),
        "A-P":  (point_xy["A-P"][0] + 0.06, point_xy["A-P"][1] + 1.6),
        "D-P":  (point_xy["D-P"][0] + 0.06, point_xy["D-P"][1] + 1.6),
    }
    for label, (lx, ly) in label_pos.items():
        ax1.text(
            lx, ly, label,
            fontsize=10, ha="left", va="center",
            bbox=dict(
                boxstyle="round,pad=0.14",
                facecolor="white",
                edgecolor="none",
                alpha=0.85,
            ),
            zorder=5,
        )

    ax1.set_xlim(GRID_MIN_A, GRID_MAX_A)
    ax1.set_xlabel(
        r"CV $\xi = d(\mathrm{C{-}Br}) - d(\mathrm{C{-}N})$ / $\AA$"
    )
    ax1.set_ylabel(r"$\Delta G$ / kcal mol$^{-1}$")
    ax1.legend(frameon=False, loc="upper left", fontsize=12)

    metrics_text = (
        f"Cutoff times: A {crossings['A']['cross_time_ps']:.2f} ps, "
        f"D {crossings['D']['cross_time_ps']:.2f} ps\n"
        f"RMSD($\\Delta G$): {rmsd:.2f} kcal mol$^{{-1}}$\n"
        f"$\\Delta\\Delta G^\\ddagger$ [A-D]: "
        f"{comparison['DeltaDeltaGdagger_A_minus_D_kcal_mol']:.2f} "
        f"kcal mol$^{{-1}}$\n"
        f"$\\Delta\\Delta G_0$ [A-D]: "
        f"{comparison['DeltaDeltaG0_A_minus_D_kcal_mol']:.2f} "
        f"kcal mol$^{{-1}}$"
    )
    ax1.text(
        0.98, 0.98, metrics_text,
        transform=ax1.transAxes,
        ha="right", va="top", fontsize=9,
        bbox=dict(
            boxstyle="round,pad=0.2",
            facecolor="white",
            edgecolor="none",
            alpha=0.75,
        ),
    )

    ax2.plot(Ag["time"], Ag["xi"], linewidth=1.6, label="WT-MetaD A")
    ax2.plot(Dg["time"], Dg["xi"], linewidth=1.6, label="WT-MetaD D")
    ax2.axvline(crossings["A"]["cross_time_ps"], linestyle="--", linewidth=1.2)
    ax2.axvline(crossings["D"]["cross_time_ps"], linestyle="--", linewidth=1.2)
    ax2.axhline(0.0, linestyle="--", linewidth=1.2)
    ax2.set_xlim(0, 275)
    ax2.set_xlabel("Simulation time / ps")
    ax2.set_ylabel(r"CV $\xi$ / $\AA$")
    ax2.legend(frameon=False, loc="lower center", fontsize=12)

    fig.savefig(outdir / "NH3_CH3Br_FES_A_vs_D_with_CV_timeseries.png",
                dpi=300, bbox_inches="tight")
    fig.savefig(outdir / "NH3_CH3Br_FES_A_vs_D_with_CV_timeseries.pdf",
                bbox_inches="tight")
    plt.close(fig)

    # Distance figure used to inspect the two components of xi.
    fig = plt.figure(figsize=(8.2, 8.5))
    ax3 = fig.add_axes([0.12, 0.57, 0.82, 0.34])
    ax4 = fig.add_axes([0.12, 0.12, 0.82, 0.34])

    for ax, branch, g in ((ax3, "A", Ag), (ax4, "D", Dg)):
        ax.plot(g["time"], g["cbr"], label="d(C-Br)")
        ax.plot(g["time"], g["cn"], label="d(C-N)")
        ax.axvline(crossings[branch]["cross_time_ps"], linestyle="--")
        ax.set_ylabel("Distance / Å")
        ax.set_xlim(0, 275)
        ax.text(
            0.98, 0.95, f"WT-MetaD {branch}",
            transform=ax.transAxes,
            ha="right", va="top", fontsize=10,
        )
        ax.legend(frameon=False, loc="upper left")

    ax4.set_xlabel("Simulation time / ps")

    fig.savefig(outdir / "NH3_CH3Br_distances_A_and_D_vs_time.png",
                dpi=300, bbox_inches="tight")
    fig.savefig(outdir / "NH3_CH3Br_distances_A_and_D_vs_time.pdf",
                bbox_inches="tight")
    plt.close(fig)

    print((outdir / "A_vs_D_backcross_comparison_summary.txt").read_text())


if __name__ == "__main__":
    main()

