#!/usr/bin/env bash
# Non-destructive, offline staging. NEVER publishes to GitHub; no remote mutations.
# Usage: stage_v2_release.sh /path/to/cloned/QM_eMMa_reproducibility [output_v2_stage]
set -euo pipefail
[[ $# -ge 1 && $# -le 2 ]] || { echo 'Usage: stage_v2_release.sh ORIGINAL_V1_REPO [OUT_DIR]' >&2;exit 2;}
ROOT="$(cd "$(dirname "$0")/.." && pwd)";SRC="$(realpath "$1")";OUT="$(realpath -m "${2:-$ROOT/release_v2/QM_eMMa_reproducibility_v2_stage}")"
[[ -s "$ROOT/regions/model_summary.csv" ]] || { echo "Generate GH125 regions before staging v2" >&2;exit 2;}
[[ -d "$SRC/05_Menshutkin_A_vs_D_WTMetaD" && -d "$SRC/01_GH125_AE_numerical_replay" ]] || { echo 'Not the expected published v1 staging/repository tree' >&2;exit 2;}
[[ ! -e "$OUT" ]] || { echo "Destination already exists; refusing overwrite $OUT" >&2;exit 3;}
mkdir -p "$OUT"
for item in 00_software_and_interface 01_GH125_AE_numerical_replay 02_GH125_independent_A_vs_D 05_Menshutkin_A_vs_D_WTMetaD;do
 cp -a "$SRC/$item" "$OUT/$item"
done
# Retain exploratory GH125 only with an unambiguous label; the new paper may move it fully into SI.
if [[ -d "$SRC/03_GH125_WTMetaD" ]];then cp -a "$SRC/03_GH125_WTMetaD" "$OUT/03_GH125_WTMetaD_exploratory_legacy";fi
mkdir -p "$OUT/04_GH125_QM_region_scaling" "$OUT/06_Ace_Ala_Nme_WTMetaD" "$OUT/07_NVE_force_validation"
cp -a "$ROOT/regions" "$OUT/04_GH125_QM_region_scaling/"
cp -a "$ROOT/scripts/amber_model.py" "$ROOT/scripts/build_regions.py" "$ROOT/scripts/analyze_scaling.py" "$OUT/04_GH125_QM_region_scaling/"
cp -a "$ROOT/submit_scaling.slurm" "$OUT/04_GH125_QM_region_scaling/"
if [[ -f "$ROOT/inputs/gh125.prmtop" && -f "$ROOT/inputs/gh125_start.rst7" ]];then
 mkdir -p "$OUT/04_GH125_QM_region_scaling/inputs"
 cp -a "$ROOT/inputs/gh125.prmtop" "$ROOT/inputs/gh125_start.rst7" "$OUT/04_GH125_QM_region_scaling/inputs/"
fi
if [[ -d "$ROOT/analysis" ]];then cp -a "$ROOT/analysis" "$OUT/04_GH125_QM_region_scaling/";fi
# Raw metrics/logs can be large; preserve traceable inputs/metrics, exclude only trajectories and runtime FIFOs.
if [[ -d "$ROOT/runs" ]];then
 mkdir -p "$OUT/04_GH125_QM_region_scaling/runs"
 (cd "$ROOT" && find runs -type f ! -name '*.nc' ! -name '*.mdcrd' ! -name '*.fifo' ! -name '*checkpoint*' -print0 | while IFS= read -r -d '' rel;do mkdir -p "$OUT/04_GH125_QM_region_scaling/$(dirname "$rel")";cp "$rel" "$OUT/04_GH125_QM_region_scaling/$rel";done)
fi
cat > "$OUT/README.md" <<'EOF'
# QM_eMMa reproducibility — Revision v2 staging (not yet a GitHub release)

This staging tree preserves the published v1 GH125 A–E, GH125 A/D and the **unmodified Menshutkin reactive benchmark**, adds the new GH125 nested-QM-region scaling study, and provides placeholders for alanine-dipeptide WT-MetaD and force/NVE validation.

The historic XccOpgD data were not copied into v2's active scientific datasets; they remain in the permanently accessible v1 release/tag. The 145 ps GH125 metadynamics remains only as clearly labeled exploratory legacy data, not proof of a converged FES.

Do not label this v2 release complete until all new results, manifests, plots, environment captures, output checks, inventory, and checksums are present. Do not publish empty placeholder folders as results.

For each scaling run archive topology, exact mask, SHA-256 of input restart, AMBER input, GPU/MIG identity, QM_eMMa commit, daemon metrics.csv, AMBER output, walltime.json, and generated analysis. No full trajectories are required for the reported timing statistics if reproducibility restarts, metrics, and sufficient protocol information are included.
EOF
for item in 06_Ace_Ala_Nme_WTMetaD 07_NVE_force_validation;do echo 'PENDING: Populate only after verified simulations. Do not claim results yet.' > "$OUT/$item/STATUS.txt";done
(
 cd "$OUT"
 find . -type f -not -name 'SHA256SUMS.txt' -not -name 'FILE_INVENTORY.tsv' -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS.txt
 printf 'path\tsize_bytes\n' > FILE_INVENTORY.tsv
 find . -type f -not -name 'FILE_INVENTORY.tsv' -printf '%P\t%s\n' | sort >> FILE_INVENTORY.tsv
)
echo "Created v2 staging tree at $OUT (no remote modifications)"
