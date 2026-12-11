#!/usr/bin/env bash
# sbatch ONLY. By default targets methionine, never tries busy tryptophane.
# Usage: bash scripts/submit_matrix.sh smoke|benchmark_1ps [methionine|tryptophane|both]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)";cd "$ROOT"
MODE="${1:-smoke}";TARGET="${2:-methionine}"
[[ "$MODE" == smoke || "$MODE" == benchmark_1ps ]] || { echo 'Invalid mode' >&2;exit 2; }
[[ "$TARGET" == methionine || "$TARGET" == tryptophane || "$TARGET" == both ]] || { echo 'Invalid node' >&2;exit 2; }
[[ -s regions/model_summary.csv ]] || { echo 'Generate regions first' >&2;exit 2; }
NODES=(methionine)
[[ "$TARGET" == tryptophane ]] && NODES=(tryptophane)
[[ "$TARGET" == both ]] && NODES=(methionine tryptophane)
mapfile -t MODELS < <(tail -n +2 regions/model_summary.csv | cut -d, -f1 | tr -d '\r')
for m in "${MODELS[@]}";do
  [[ -s "regions/$m/APPROVED_REGION.txt" ]] || { echo "Refusing matrix: approve $m first" >&2;exit 3; }
done
for node in "${NODES[@]}";do
 for model in "${MODELS[@]}";do
  if [[ "$node" == tryptophane ]];then
    echo "H200 ONLY by explicit request: $node $model $MODE"
    sbatch --nodelist=tryptophane --gres=gpu:nvidia_h200_nvl:1 \
      --export="ALL,MODEL=$model,MODE=$MODE,ALLOW_H200=YES" submit_scaling.slurm
  else
    echo "RTX3090: $node $model $MODE"
    sbatch --nodelist=methionine --gres=gpu:1 \
      --export="ALL,MODEL=$model,MODE=$MODE" submit_scaling.slurm
  fi
 done
done
