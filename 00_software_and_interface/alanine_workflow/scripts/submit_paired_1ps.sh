#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$ROOT"
command -v sbatch >/dev/null || { echo 'Missing SLURM sbatch' >&2; exit 1; }
set +u
source /software/amber22/amber.sh
set -u
command -v sander.quick.cuda >/dev/null || { echo 'Missing sander.quick.cuda' >&2; exit 2; }
python3 scripts/prepare_qmemma_quick_1ps.py
# QM_eMMa on this node first, QUICK after success to avoid simultaneous GPU contention.
jid1="$(sbatch --parsable --job-name=AA1PS_QMEMMA --nodelist=methionine --gres=gpu:1 --time=0 \
  --export=ALL,JOB_LABEL=bench1ps,CONFIG=D,AMBER_IN=qmmm/benchmark_1ps_QMEMMA.in,START_RST=runs/equil_D/end.rst7 \
  submit_gpu.slurm)"
jid1="${jid1%%;*}"
echo "[SUBMITTED] QM_eMMa $jid1"
jid2="$(sbatch --parsable --dependency="afterok:$jid1" scripts/run_quick_1ps.slurm)"
jid2="${jid2%%;*}"
echo "[SUBMITTED] QUICK $jid2 (after QM_eMMa succeeds)"
echo '[INPUT] Same runs/equil_D/end.rst7 for both, 1000 steps each.'
echo '[OUTPUT] runs/bench1ps_D and runs/bench1ps_QUICK'
echo '[MONITOR] squeue -u "$USER"'
