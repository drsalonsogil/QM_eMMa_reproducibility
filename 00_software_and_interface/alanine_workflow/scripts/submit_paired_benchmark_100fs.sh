#!/usr/bin/env bash
# One GPU per job; serial dependency avoids sharing the RTX 3090.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$ROOT"
command -v sbatch >/dev/null || { echo 'sbatch missing' >&2; exit 71; }
[[ -f scripts/prepare_qmemma_quick_100fs.sh ]] || { echo 'Preparation script missing' >&2; exit 72; }
[[ -f scripts/submit_quick_benchmark_100fs.slurm ]] || { echo 'QUICK script missing' >&2; exit 73; }
[[ -f submit_gpu.slurm ]] || { echo 'Original QM_eMMa submit_gpu.slurm missing' >&2; exit 74; }
set +u
source /software/amber22/amber.sh
set -u
if ! command -v sander.quick.cuda >/dev/null 2>&1; then
    echo 'QUICK GPU API not available under /software/amber22/amber.sh.' >&2
    echo 'No jobs submitted. This installation must provide sander.quick.cuda.' >&2
    exit 75
fi
printf '[QUICK] %s\n' "$(command -v sander.quick.cuda)"
ldd "$(command -v sander.quick.cuda)" 2>/dev/null | grep 'not found' && { echo 'Unresolved QUICK library; aborting' >&2; exit 76; } || true
bash scripts/prepare_qmemma_quick_100fs.sh
jid1="$(sbatch --parsable --job-name=AA100FS_QMEMMA --nodelist=methionine --gres=gpu:1 --time=0 \
 --export=ALL,JOB_LABEL=bench100fs,CONFIG=D,AMBER_IN=qmmm/benchmark_100fs_QMEMMA.in,START_RST=runs/equil_D/end.rst7 \
 submit_gpu.slurm)"
jid1="${jid1%%;*}"
printf '[SUBMITTED] QM_eMMa job %s\n' "$jid1"
jid2="$(sbatch --parsable --dependency="afterok:$jid1" scripts/submit_quick_benchmark_100fs.slurm)"
jid2="${jid2%%;*}"
printf '[SUBMITTED] QUICK job %s (starts only after successful QM_eMMa completion)\n' "$jid2"
printf 'Output QM_eMMa: runs/bench100fs_D\nOutput QUICK:   runs/bench100fs_QUICK\n'
echo 'Monitor using: squeue -u "$USER"'
