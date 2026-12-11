#!/usr/bin/env bash
#SBATCH --job-name=GH125_analysis
#SBATCH --partition=gpu
#SBATCH --nodelist=methionine
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=16G
#SBATCH --time=01:00:00
#SBATCH --output=GH125-analysis-%j.out
#SBATCH --error=GH125-analysis-%j.err
set -euo pipefail
[[ -n "${SLURM_JOB_ID:-}" ]] || exit 71
cd "$SLURM_SUBMIT_DIR"
source config/site.env
source "$QM_EMMA_VENV/bin/activate"
python scripts/analyze_scaling.py --runs runs --out analysis --skip 100
