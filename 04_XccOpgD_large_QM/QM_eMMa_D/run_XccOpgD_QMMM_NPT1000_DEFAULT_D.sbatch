#!/bin/bash
#SBATCH --job-name=Xcc_D
#SBATCH --partition=gpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=64G
#SBATCH --output=XccOpgD_D.%j.out
#SBATCH --error=XccOpgD_D.%j.err

set -eo pipefail
cd "$SLURM_SUBMIT_DIR"

set +u
source /software/amber22/amber.sh
VENV="${GPU4PYSCF_VENV:-$HOME/venvs/gpu4pyscf-cu12}"
source "$VENV/bin/activate"
set -u

export PATH=/software/PLUMED_2.8.0/bin${PATH:+:${PATH}}
export LD_LIBRARY_PATH=/software/PLUMED_2.8.0/lib${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}
export PLUMED_KERNEL=/software/PLUMED_2.8.0/lib/libplumedKernel.so

export CUDA_HOME=/usr/local/cuda-12.1
export PATH="$CUDA_HOME/bin:$PATH"
export LD_LIBRARY_PATH="$CUDA_HOME/lib64:${LD_LIBRARY_PATH:-}"
export OMP_NUM_THREADS=4
export OPENBLAS_NUM_THREADS=4
export MKL_NUM_THREADS=4

PY="$VENV/bin/python"
ROOT="$PWD"
JOB="$SLURM_JOB_ID"

[[ -x "$AMBERHOME/bin/sander" ]] || { echo "ERROR: sander missing"; exit 20; }
[[ -f "$PLUMED_KERNEL" ]] || { echo "ERROR: PLUMED kernel missing"; exit 21; }

chmod +x "$ROOT/terachem"
export PATH="$ROOT:$PATH"
[[ "$(readlink -f "$(which terachem)")" == "$(readlink -f "$ROOT/terachem")" ]] || {
  echo "ERROR: optimized local EXTERN shim is not first in PATH"; exit 22;
}

# Configuration D selected by the GH125 A-E benchmark (candidate production default).
export G4P_USE_DF=1
export G4P_DM_PREDICTOR=previous
unset G4P_DIIS_SPACE || true
export G4P_SYNC_TIMING=0
export G4P_CONV_TOL=1e-9
export G4P_MAX_CYCLE=100
export G4P_GRID_LEVEL=2
export G4P_CHECKPOINT_STRIDE=100
export G4P_LIVE_STRIDE=10
export G4P_BRIDGE_TIMEOUT=1800
# 107 real qmmask atoms + 8 covalent QM/MM boundaries = expected 115 centers.
export G4P_EXPECT_NQM=115

"$PY" "$ROOT/validate_setup_optimized.py" \
  --top "$ROOT/XccOpgD.top" \
  --rst "$ROOT/XccOpgD.prod.rst" \
  --mdin "$ROOT/XccOpgD_QMMM_NPT1000.in" \
  --plumed "$ROOT/plumed.dat" \
  --output "$ROOT/setup_check_${JOB}.json"

BRIDGE_DIR="$ROOT/bridge_XccOpgD_NPT1000_D_${JOB}"
REQ_FIFO="$BRIDGE_DIR/request.fifo"
DONE_FIFO="$BRIDGE_DIR/done.fifo"
RESULT_FIFO="$BRIDGE_DIR/result.fifo"
ERROR_FILE="$BRIDGE_DIR/last_error.txt"
READY="$BRIDGE_DIR/ready.json"
METRICS="$BRIDGE_DIR/engine_metrics.json"
LIVE="$BRIDGE_DIR/live.json"
DAEMON_LOG="$ROOT/bridge_XccOpgD_NPT1000_D_${JOB}.log"

MDOUT="XccOpgD_QMMM_NPT1000_D_${JOB}.out"
RST="XccOpgD_QMMM_NPT1000_D_${JOB}.rst7"
NC="XccOpgD_QMMM_NPT1000_D_${JOB}.nc"
MDINFO="XccOpgD_QMMM_NPT1000_D_${JOB}.mdinfo"
SUMMARY="XccOpgD_QMMM_NPT1000_D_${JOB}_summary.json"

rm -rf "$BRIDGE_DIR"; mkdir -p "$BRIDGE_DIR"
mkfifo "$REQ_FIFO" "$RESULT_FIFO" "$DONE_FIFO"

export G4P_BRIDGE_REQ_FIFO="$REQ_FIFO"
export G4P_BRIDGE_RESULT_FIFO="$RESULT_FIFO"
export G4P_BRIDGE_DONE_FIFO="$DONE_FIFO"
export G4P_BRIDGE_ERROR_FILE="$ERROR_FILE"

cleanup() {
  set +e
  if [[ -n "${DAEMON_PID:-}" ]]; then
    if kill -0 "$DAEMON_PID" 2>/dev/null; then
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

rm -f REACTION PUCK META tc_job.inp tc_job.dat old.tc_job.inp old.tc_job.dat \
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
========================================================================
XccOpgD QM/MM NPT1000 DEFAULT_D_v1
========================================================================
Date: $(date)
Host: $(hostname)
Python daemon: $PY
MD: NPT 300 K / 1 bar; 1000 x 1 fs = 1 ps; no SHAKE
QM mask: 107 real atoms; topology boundary bonds: 8
Expected electronic centers after Amber link insertion: 115
QM/MM boundary: lnk_method=1, adjust_q=2, qxd=.true.
Embedding: qmcut=12.0 A, qm_ewald=0, qm_pme=1
Electronic method: PBE/def2-SVP, charge=-1, singlet, no D3
GPU4PySCF D: density fitting; conv_tol=1e-9; max_cycle=100; grid level=2
Density guess: previous converged AO density + cold fallback
Transport: persistent Python/GPU daemon + local FIFO
Per-step Python startup/TCP/HELLO/STATUS polling: REMOVED
Fresh MF/DF/QMMM object each geometry: YES
CPU Mole/basis parsing cache: ENABLED
========================================================================
EOF
nvidia-smi -L
plumed --version || true

START=$(date +%s.%N)
set +e
"$AMBERHOME/bin/sander" -O \
  -i "$ROOT/XccOpgD_QMMM_NPT1000.in" \
  -o "$MDOUT" \
  -p "$ROOT/XccOpgD.top" \
  -c "$ROOT/XccOpgD.prod.rst" \
  -r "$RST" \
  -x "$NC" \
  -inf "$MDINFO"
SANDER_RC=$?
set -e
END=$(date +%s.%N)
WALL=$(awk -v a="$START" -v b="$END" 'BEGIN{printf "%.6f",b-a}')
echo "sander return code: $SANDER_RC"
echo "measured sander wall: $WALL s"

cleanup
DAEMON_PID=""
trap - EXIT

if [[ -f "$METRICS" ]]; then
  "$PY" "$ROOT/summarize_default_D.py" \
    --metrics "$METRICS" --mdout "$MDOUT" --wall "$WALL" \
    --plumed-files REACTION PUCK META \
    --output "$SUMMARY" || true
fi

TARBALL="XccOpgD_QMMM_NPT1000_DEFAULT_D_v1_results_${JOB}.tar.gz"
tar -czf "$TARBALL" \
  "$MDOUT" "$RST" "$NC" "$MDINFO" "$SUMMARY" "setup_check_${JOB}.json" \
  REACTION PUCK META "$DAEMON_LOG" \
  "$BRIDGE_DIR"/engine_metrics.json "$BRIDGE_DIR"/engine_metrics.csv \
  XccOpgD_QMMM_NPT1000.in plumed.dat tc_job.tpl \
  persistent_engine_optimized.py direct_extern_daemon.py terachem summarize_default_D.py \
  2>/dev/null || true
echo "Results bundle: $TARBALL"

if [[ "$SANDER_RC" -ne 0 ]]; then
  echo "XccOpgD DEFAULT_D production failed: sander rc=$SANDER_RC"
  tail -180 "$MDOUT" || true
  exit "$SANDER_RC"
fi
echo "XccOpgD QM/MM NPT1000 DEFAULT_D_v1: COMPLETED"
