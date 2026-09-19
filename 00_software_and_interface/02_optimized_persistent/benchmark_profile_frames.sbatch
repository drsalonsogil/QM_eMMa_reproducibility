#!/bin/bash
#SBATCH --job-name=GH125_MODE_TUNE
#SBATCH --partition=gpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=12G
#SBATCH --output=GH125_MODE_TUNE.%j.out
#SBATCH --error=GH125_MODE_TUNE.%j.err
set -eo pipefail
cd "$SLURM_SUBMIT_DIR"
set +u
source /software/amber22/amber.sh
source "$HOME/venvs/gpu4pyscf-cu12/bin/activate"
set -u
export CUDA_HOME=/usr/local/cuda-12.1
export PATH="$CUDA_HOME/bin:$PATH"
export LD_LIBRARY_PATH="$CUDA_HOME/lib64:${LD_LIBRARY_PATH:-}"
export OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 MKL_NUM_THREADS=4
SERVER_DIR="${1:?usage: sbatch benchmark_profile_frames.sbatch /path/to/server_QMMM_NVT1000_PROFILE_731214 [pairs]}"
PAIRS="${2:-20:21,50:51,100:101}"
python benchmark_profile_frames.py "$SERVER_DIR" --pairs "$PAIRS" --output "engine_mode_benchmark_${SLURM_JOB_ID}.json"
