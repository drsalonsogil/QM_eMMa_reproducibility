#!/usr/bin/env bash
# Slurm submission ONLY; never run sander/tleap on the login shell.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)";cd "$ROOT"
exec sbatch submit_classical.slurm
