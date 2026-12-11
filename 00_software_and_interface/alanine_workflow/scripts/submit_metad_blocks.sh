#!/usr/bin/env bash
# Submit a dependency chain of independent SLURM jobs: no MD runs in shell.
# Usage: bash scripts/submit_metad_blocks.sh <block_count> <replica_label> <seed>
set -euo pipefail
[[ $# == 3 ]] || { echo 'Usage: submit_metad_blocks.sh BLOCKS replica01 17001' >&2;exit 2; }
blocks="$1";replica="$2";seed="$3"
[[ "$blocks" =~ ^[1-9][0-9]*$ && "$replica" =~ ^[A-Za-z0-9_-]+$ && "$seed" =~ ^[1-9][0-9]*$ ]] || exit 2
ROOT="$(cd "$(dirname "$0")/.." && pwd)";cd "$ROOT"
[[ -s runs/equil_D/end.rst7 && -s plumed.dat ]] || { echo 'Need successful equil_D and plumed.dat first' >&2;exit 3; }
start='runs/equil_D/end.rst7'; hills='';prev=''
for ((i=1;i<=blocks;i++)); do
  printf -v block '%03d' "$i"
  label="metad_${replica}_b${block}"
  args=(--parsable)
  [[ -z "$prev" ]] || args+=("--dependency=afterok:$prev")
  env="ALL,JOB_LABEL=$label,CONFIG=D,AMBER_IN=qmmm/02_metad.in,START_RST=$start,PLUMED_IN=plumed.dat,IG_SEED=$((seed+i))"
  [[ -z "$hills" ]] || env+=",PREVIOUS_HILLS=$hills"
  id="$(sbatch "${args[@]}" --export="$env" submit_gpu.slurm)"
  id="${id%%;*}"
  echo "block=$block job=$id start=$start previous_hills=${hills:-none}"
  prev="$id"
  start="runs/${label}_D/end.rst7"
  hills="runs/${label}_D/HILLS"
done
printf 'Submitted %s blocks (last job %s) to methionine; dependencies stop on failure.\n' "$blocks" "$prev"
