#!/bin/bash
#SBATCH --job-name=GH125_OPT_SAFE
#SBATCH --partition=gpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=12G
#SBATCH --output=GH125_OPT_SAFE.%j.out
#SBATCH --error=GH125_OPT_SAFE.%j.err

set -eo pipefail
cd "$SLURM_SUBMIT_DIR"

# Amber22's amber.sh reads variables that may initially be unset.  Do not use
# nounset while sourcing the software environments.
set +u
source /software/amber22/amber.sh
source "$HOME/venvs/gpu4pyscf-cu12/bin/activate"
set -u

# Same PLUMED 2.8.0 installation as the validated GH125 runs.
export PATH=/software/PLUMED_2.8.0/bin${PATH:+:${PATH}}
export LD_LIBRARY_PATH=/software/PLUMED_2.8.0/lib${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}
export PLUMED_KERNEL=/software/PLUMED_2.8.0/lib/libplumedKernel.so

# Same CUDA / CPU threading setup.
export CUDA_HOME=/usr/local/cuda-12.1
export PATH="$CUDA_HOME/bin:$PATH"
export LD_LIBRARY_PATH="$CUDA_HOME/lib64:${LD_LIBRARY_PATH:-}"
export OMP_NUM_THREADS=4
export OPENBLAS_NUM_THREADS=4
export MKL_NUM_THREADS=4

PY="$HOME/venvs/gpu4pyscf-cu12/bin/python"
ROOT="$PWD"
JOB="$SLURM_JOB_ID"

[[ -x "$AMBERHOME/bin/sander" ]] || { echo "ERROR: sander missing"; exit 20; }
[[ -x /software/PLUMED_2.8.0/bin/plumed ]] || { echo "ERROR: PLUMED 2.8.0 missing"; exit 21; }
[[ -f "$PLUMED_KERNEL" ]] || { echo "ERROR: PLUMED kernel missing"; exit 22; }

chmod +x "$ROOT/terachem"
export PATH="$ROOT:$PATH"
[[ "$(readlink -f "$(which terachem)")" == "$(readlink -f "$ROOT/terachem")" ]] || {
  echo "ERROR: optimized local EXTERN shim is not first in PATH"; exit 23;
}

# ---------------------------------------------------------------------------
# PRODUCTION-SAFE optimization settings.
# These explicitly preserve the electronic method of DMREUSE_SAFE.
# ---------------------------------------------------------------------------
export G4P_USE_DF=1                 # SAME density fitting as original
export G4P_DM_PREDICTOR=previous   # SAME previous converged density dm0
unset G4P_DIIS_SPACE || true       # SAME library-default DIIS settings
export G4P_SYNC_TIMING=0           # remove diagnostic-only CUDA barriers
export G4P_CONV_TOL=1e-10          # SAME
export G4P_MAX_CYCLE=100           # SAME
export G4P_GRID_LEVEL=3            # SAME
export G4P_CHECKPOINT_STRIDE=100   # only 10 metrics checkpoints / 1000 steps
export G4P_LIVE_STRIDE=10          # tiny monitor file every 10 requests
export G4P_BRIDGE_TIMEOUT=900

BRIDGE_DIR="$ROOT/bridge_QMMM_NVT1000_OPT_${JOB}"
REQ_FIFO="$BRIDGE_DIR/request.fifo"
DONE_FIFO="$BRIDGE_DIR/done.fifo"
RESULT_FIFO="$BRIDGE_DIR/result.fifo"
ERROR_FILE="$BRIDGE_DIR/last_error.txt"
READY="$BRIDGE_DIR/ready.json"
METRICS="$BRIDGE_DIR/engine_metrics.json"
LIVE="$BRIDGE_DIR/live.json"
DAEMON_LOG="$ROOT/bridge_QMMM_NVT1000_OPT_${JOB}.log"

MDOUT="GH125_QMMM_NVT1000_OPT_${JOB}.out"
RST="GH125_QMMM_NVT1000_OPT_${JOB}.rst7"
NC="GH125_QMMM_NVT1000_OPT_${JOB}.nc"
MDINFO="GH125_QMMM_NVT1000_OPT_${JOB}.mdinfo"
SUMMARY="GH125_QMMM_NVT1000_OPT_${JOB}_summary.json"

rm -rf "$BRIDGE_DIR"
mkdir -p "$BRIDGE_DIR"
mkfifo "$REQ_FIFO" "$RESULT_FIFO" "$DONE_FIFO"

export G4P_BRIDGE_REQ_FIFO="$REQ_FIFO"
export G4P_BRIDGE_RESULT_FIFO="$RESULT_FIFO"
export G4P_BRIDGE_DONE_FIFO="$DONE_FIFO"
export G4P_BRIDGE_ERROR_FILE="$ERROR_FILE"

cleanup() {
  set +e
  if [[ -n "${DAEMON_PID:-}" ]]; then
    if kill -0 "$DAEMON_PID" 2>/dev/null; then
      # Opening the request FIFO succeeds because the daemon is waiting on it.
      printf '__STOP__\n' > "$REQ_FIFO" 2>/dev/null || true
      for _ in $(seq 1 50); do
        kill -0 "$DAEMON_PID" 2>/dev/null || break
        sleep 0.1
      done
      kill "$DAEMON_PID" 2>/dev/null || true
      wait "$DAEMON_PID" 2>/dev/null || true
    fi
  fi
  rm -f "$REQ_FIFO" "$RESULT_FIFO" "$DONE_FIFO"
}
trap cleanup EXIT

rm -f PUCK_QMMM_NVT1000_DMREUSE REACTION_QMMM_NVT1000_DMREUSE \
      tc_job.inp tc_job.dat old.tc_job.inp old.tc_job.dat \
      inpfile.xyz ptchrg.xyz startfile qmmm_region.pdb mdinfo

"$PY" -u "$ROOT/direct_extern_daemon.py" \
  --request-fifo "$REQ_FIFO" \
  --done-fifo "$DONE_FIFO" \
  --result-fifo "$RESULT_FIFO" \
  --error-file "$ERROR_FILE" \
  --ready-file "$READY" \
  --metrics "$METRICS" \
  --live "$LIVE" \
  > "$DAEMON_LOG" 2>&1 &
DAEMON_PID=$!
export G4P_BRIDGE_PID="$DAEMON_PID"

for i in $(seq 1 1200); do
  [[ -f "$READY" ]] && break
  kill -0 "$DAEMON_PID" 2>/dev/null || {
    echo "ERROR: direct GPU4PySCF daemon died before READY"
    cat "$DAEMON_LOG" || true
    exit 30
  }
  sleep 0.1
done
[[ -f "$READY" ]] || { echo "ERROR: direct daemon not READY"; exit 31; }

cat <<EOF
================================================================
GH125 QM/MM NVT1000 OPTIMIZED_SAFE_v3
================================================================
Date: $(date)
Host: $(hostname)
sander: $AMBERHOME/bin/sander
Python daemon: $PY
PLUMED_KERNEL=$PLUMED_KERNEL
MD: 1000 steps x 1 fs = 1 ps; NVT 300 K
QM: :426-427, PBE/def2-SVP + SAME density fitting
SCF: conv_tol=1e-10, max_cycle=100, grid level=3
Density guess: previous converged dm (same as DMREUSE_SAFE)
EXTERN transport: persistent Python/GPU daemon + local FIFOs
Per-request TCP/HELLO/STATUS polling: REMOVED
Per-request compressed NPZ/JSON diagnostics: REMOVED
Explicit profiling CUDA synchronizations: REMOVED
Fresh MF/DF/QMMM object each geometry: YES (DF auxmol-safe)
CPU Mole/basis parsing cache: ENABLED
================================================================
EOF
plumed --version || true
nvidia-smi -L

echo "=== Starting optimized production MD ==="
START=$(date +%s.%N)
set +e
"$AMBERHOME/bin/sander" -O \
  -i "$ROOT/GH125_QMMM_NVT1000_DMREUSE_SAFE.in" \
  -o "$MDOUT" \
  -p "$ROOT/GH125_alpha_mannose_tip3p_oct.prmtop" \
  -c "$ROOT/GH125_M2_frame0.rst7" \
  -r "$RST" \
  -x "$NC" \
  -inf "$MDINFO"
SANDER_RC=$?
set -e
END=$(date +%s.%N)
WALL=$(awk -v a="$START" -v b="$END" 'BEGIN{printf "%.6f",b-a}')
echo "sander return code: $SANDER_RC"
echo "measured sander wall: $WALL s"

# Stop the daemon cleanly so the in-memory per-step metrics are written once.
cleanup
DAEMON_PID=""
trap - EXIT

if [[ -f "$METRICS" ]]; then
  "$PY" "$ROOT/summarize_optimized.py" \
    --metrics "$METRICS" --mdout "$MDOUT" \
    --puck PUCK_QMMM_NVT1000_DMREUSE \
    --reaction REACTION_QMMM_NVT1000_DMREUSE \
    --wall "$WALL" --output "$SUMMARY" || true
fi

echo
echo "=== Comparison to completed baseline 705879 ==="
if [[ -f "$SUMMARY" ]]; then
  "$PY" "$ROOT/compare_optimized.py" "$SUMMARY" --baseline "$ROOT/baseline_705879.json" || true
fi

TARBALL="GH125_QMMM_NVT1000_OPTIMIZED_SAFE_v3_results_${JOB}.tar.gz"
tar -czf "$TARBALL" \
  "$MDOUT" "$RST" "$NC" "$MDINFO" \
  PUCK_QMMM_NVT1000_DMREUSE REACTION_QMMM_NVT1000_DMREUSE \
  "$SUMMARY" "$DAEMON_LOG" "$BRIDGE_DIR"/engine_metrics.json "$BRIDGE_DIR"/engine_metrics.csv \
  GH125_QMMM_NVT1000_DMREUSE_SAFE.in plumed.dat \
  persistent_engine_optimized.py direct_extern_daemon.py terachem \
  baseline_705879.json \
  2>/dev/null || true

echo "Results bundle: $TARBALL"

if [[ "$SANDER_RC" -ne 0 ]]; then
  echo "OPTIMIZED PRODUCTION FAILED: sander rc=$SANDER_RC"
  tail -150 "$MDOUT" || true
  exit "$SANDER_RC"
fi

echo "GH125 QM/MM NVT1000 OPTIMIZED_SAFE_v3: COMPLETED"
