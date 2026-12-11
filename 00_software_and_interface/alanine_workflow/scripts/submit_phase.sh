#!/usr/bin/env bash
# SLURM submission helper. Does not run MD; default always methionine/RTX3090.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)";cd "$ROOT"
MODE="${1:-}"; shift || true
case "$MODE" in
  classical) exec sbatch submit_classical.slurm;;
  smoke)
    exec sbatch --export=ALL,JOB_LABEL=smoke,CONFIG=D,AMBER_IN=qmmm/00_smoke.in,START_RST=classical/03_npt.rst7 submit_gpu.slurm;;
  equil)
    exec sbatch --export=ALL,JOB_LABEL=equil,CONFIG=D,AMBER_IN=qmmm/01_qmmm_equil.in,START_RST=runs/smoke_D/end.rst7 submit_gpu.slurm;;
  metad100)
    [[ -s runs/equil_D/end.rst7 ]] || { echo 'Missing completed 5-ps QM/MM equilibration restart' >&2; exit 2; }
    exec sbatch --export=ALL,JOB_LABEL=metad100,CONFIG=D,AMBER_IN=qmmm/02_metad_100ps.in,START_RST=runs/equil_D/end.rst7,PLUMED_IN=plumed.dat submit_gpu.slurm;;
  *) echo 'Usage: bash scripts/submit_phase.sh classical|smoke|equil|metad100' >&2;exit 2;;
esac
