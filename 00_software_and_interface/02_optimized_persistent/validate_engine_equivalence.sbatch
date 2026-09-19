#!/bin/bash
#SBATCH --job-name=GH125_EQUIV
#SBATCH --partition=gpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=12G
#SBATCH --output=GH125_EQUIV.%j.out
#SBATCH --error=GH125_EQUIV.%j.err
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
SERVER_DIR="${1:?usage: sbatch validate_engine_equivalence.sbatch /path/to/server_QMMM_NVT1000_PROFILE_731214 [prev] [cur]}"
PREV="${2:-100}"; CUR="${3:-101}"
python validate_engine_equivalence.py "$SERVER_DIR" "$PREV" "$CUR" --output "equivalence_${PREV}_${CUR}_${SLURM_JOB_ID}.json"
