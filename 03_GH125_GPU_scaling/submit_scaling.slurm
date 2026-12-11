#!/usr/bin/env bash
#SBATCH --job-name=GH125_QMscale
#SBATCH --partition=gpu
#SBATCH --nodelist=methionine
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=64G
#SBATCH --time=2-00:00:00
#SBATCH --output=GH125scale-%j.out
#SBATCH --error=GH125scale-%j.err
set -euo pipefail
[[ -n "${SLURM_JOB_ID:-}" ]] || { echo 'Use sbatch';exit 71; }
cd "$SLURM_SUBMIT_DIR"
: "${MODEL:?Set MODEL}"
: "${MODE:?Set MODE=smoke|benchmark_1ps}"
source scripts/runtime_qmemma.sh
qme_require_slurm
bash scripts/run_single.sh "$MODEL" "$MODE"
