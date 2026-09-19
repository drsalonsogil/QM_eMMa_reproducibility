#!/bin/bash
#SBATCH --job-name=GH125_AE_STUDY
#SBATCH --partition=gpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=16G
#SBATCH --time=02:00:00
#SBATCH --output=GH125_AE_STUDY.%j.out
#SBATCH --error=GH125_AE_STUDY.%j.err

set -eo pipefail
cd "$SLURM_SUBMIT_DIR"
ROOT="$PWD"
JOB="$SLURM_JOB_ID"

# Amber's setup script may read initially-unset variables.
set +u
source /software/amber22/amber.sh
VENV="${GPU4PYSCF_VENV:-$HOME/venvs/gpu4pyscf-cu12}"
source "$VENV/bin/activate"
set -u

export PATH=/software/PLUMED_2.8.0/bin${PATH:+:${PATH}}
export LD_LIBRARY_PATH=/software/PLUMED_2.8.0/lib${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}
export PLUMED_KERNEL=/software/PLUMED_2.8.0/lib/libplumedKernel.so
export CUDA_HOME=/usr/local/cuda-12.1
export PATH="$CUDA_HOME/bin:$ROOT:$PATH"
export LD_LIBRARY_PATH="$CUDA_HOME/lib64:${LD_LIBRARY_PATH:-}"
export OMP_NUM_THREADS=4
export OPENBLAS_NUM_THREADS=4
export MKL_NUM_THREADS=4
PY="$VENV/bin/python"

# Same validated electronic method as current GH125 reference for the capture.
export G4P_USE_DF=1
export G4P_DM_PREDICTOR=previous
unset G4P_DIIS_SPACE || true
export G4P_SYNC_TIMING=0
export G4P_CONV_TOL=1e-10
export G4P_MAX_CYCLE=100
export G4P_GRID_LEVEL=3
export G4P_CHECKPOINT_STRIDE=0
export G4P_LIVE_STRIDE=10
export G4P_BRIDGE_TIMEOUT=900

# Self-contained preflight.
[[ -x "$AMBERHOME/bin/sander" ]] || { echo "ERROR: sander missing"; exit 20; }
[[ -x "$ROOT/terachem" ]] || chmod +x "$ROOT/terachem"
[[ "$(readlink -f "$(which terachem)")" == "$(readlink -f "$ROOT/terachem")" ]] || { echo "ERROR: local terachem shim not first in PATH"; exit 21; }
"$PY" - <<'PY'
import sys, numpy, cupy, pyscf, gpu4pyscf
print('Python:',sys.executable,sys.version.split()[0])
print('NumPy:',numpy.__version__,'CuPy:',cupy.__version__,'PySCF:',pyscf.__version__,'GPU4PySCF:',getattr(gpu4pyscf,'__version__','n/a'))
PY
nvidia-smi -L

WORK="$ROOT/AE_STUDY_${JOB}"
CAPRUN="$WORK/capture_run"
CAPTURE="$WORK/captured_requests"
BRIDGE="$WORK/bridge"
ANALYSIS="$WORK/AE_analysis"
mkdir -p "$CAPRUN" "$CAPTURE" "$BRIDGE" "$ANALYSIS"
cp "$ROOT/plumed.dat" "$CAPRUN/plumed.dat"

REQ_FIFO="$BRIDGE/request.fifo"
DONE_FIFO="$BRIDGE/done.fifo"
RESULT_FIFO="$BRIDGE/result.fifo"
ERROR_FILE="$BRIDGE/last_error.txt"
READY="$BRIDGE/ready.json"
METRICS="$BRIDGE/capture_metrics.json"
LIVE="$BRIDGE/live.json"
DAEMON_LOG="$BRIDGE/capture_daemon.log"
mkfifo "$REQ_FIFO" "$DONE_FIFO" "$RESULT_FIFO"

export G4P_BRIDGE_REQ_FIFO="$REQ_FIFO"
export G4P_BRIDGE_RESULT_FIFO="$RESULT_FIFO"
export G4P_BRIDGE_DONE_FIFO="$DONE_FIFO"
export G4P_BRIDGE_ERROR_FILE="$ERROR_FILE"
export G4P_CAPTURE_DIR="$CAPTURE"

DAEMON_PID=""
cleanup_daemon() {
  set +e
  if [[ -n "${DAEMON_PID:-}" ]] && kill -0 "$DAEMON_PID" 2>/dev/null; then
    printf '__STOP__\n' > "$REQ_FIFO" 2>/dev/null || true
    for _ in $(seq 1 100); do
      kill -0 "$DAEMON_PID" 2>/dev/null || break
      sleep 0.1
    done
    kill "$DAEMON_PID" 2>/dev/null || true
    wait "$DAEMON_PID" 2>/dev/null || true
  fi
  DAEMON_PID=""
}
trap cleanup_daemon EXIT

"$PY" -u "$ROOT/direct_extern_daemon_capture.py" \
  --request-fifo "$REQ_FIFO" --done-fifo "$DONE_FIFO" --result-fifo "$RESULT_FIFO" \
  --error-file "$ERROR_FILE" --ready-file "$READY" --metrics "$METRICS" --live "$LIVE" \
  > "$DAEMON_LOG" 2>&1 &
DAEMON_PID=$!
export G4P_BRIDGE_PID="$DAEMON_PID"
for _ in $(seq 1 1200); do
  [[ -f "$READY" ]] && break
  kill -0 "$DAEMON_PID" 2>/dev/null || { echo "ERROR: capture daemon died"; cat "$DAEMON_LOG"; exit 30; }
  sleep 0.1
done
[[ -f "$READY" ]] || { echo "ERROR: capture daemon not READY"; exit 31; }

cat <<EOF
===============================================================================
GH125 A-E SCF / DFT GRID STUDY | job $JOB
===============================================================================
Stage 1: 70-step real GH125 NVT capture, current validated A settings
Stage 2: replay every captured frame with five configurations:
 A = conv_tol 1e-10, grid 3  [current reference]
 B = conv_tol 1e-9,  grid 3  [SCF tolerance effect]
 C = conv_tol 1e-10, grid 2  [grid effect at strict SCF]
 D = conv_tol 1e-9,  grid 2  [combined]
 E = conv_tol 1e-9,  grid 1  [aggressive grid]
All: PBE/def2-SVP, density fitting, previous-dm reuse, default DIIS, max_cycle=100
First 10 replay frames build realistic density history but are excluded from stats.
Execution order rotates A-E frame by frame to reduce GPU order/thermal bias.
===============================================================================
EOF

# ------------------------------ STAGE 1 --------------------------------------
echo "=== STAGE 1/3: capture 70 real GH125 QM/MM frames ==="
cd "$CAPRUN"
rm -f tc_job.inp tc_job.dat inpfile.xyz ptchrg.xyz startfile qmmm_region.pdb mdinfo \
      PUCK_QMMM_NVT1000_DMREUSE REACTION_QMMM_NVT1000_DMREUSE
set +e
"$AMBERHOME/bin/sander" -O \
  -i "$ROOT/GH125_AE_CAPTURE.in" \
  -o "GH125_AE_CAPTURE_${JOB}.out" \
  -p "$ROOT/GH125_alpha_mannose_tip3p_oct.prmtop" \
  -c "$ROOT/GH125_M2_frame0.rst7" \
  -r "GH125_AE_CAPTURE_${JOB}.rst7" \
  -x "GH125_AE_CAPTURE_${JOB}.nc" \
  -inf "GH125_AE_CAPTURE_${JOB}.mdinfo"
RC=$?
set -e
cleanup_daemon
trap - EXIT
if [[ "$RC" -ne 0 ]]; then
  echo "ERROR: capture MD failed rc=$RC"; tail -120 "GH125_AE_CAPTURE_${JOB}.out" || true; exit "$RC"
fi
NREQ=$(find "$CAPTURE" -maxdepth 1 -name 'request_*.npz' | wc -l)
echo "Captured requests: $NREQ"
[[ "$NREQ" -ge 50 ]] || { echo "ERROR: too few requests captured"; exit 40; }

# ------------------------------ STAGE 2 --------------------------------------
echo "=== STAGE 2/3: interleaved A-E electronic replay ==="
cd "$ROOT"
# No capture settings leak into replay.
unset G4P_CAPTURE_DIR G4P_BRIDGE_REQ_FIFO G4P_BRIDGE_RESULT_FIFO G4P_BRIDGE_DONE_FIFO G4P_BRIDGE_PID || true
"$PY" "$ROOT/run_ae_benchmark.py" "$CAPTURE" --warmup 10 --output "$WORK/AE_raw_results.json"

# ------------------------------ STAGE 3 --------------------------------------
echo "=== STAGE 3/3: paired statistical analysis ==="
"$PY" "$ROOT/analyze_ae_study.py" "$WORK/AE_raw_results.json" --outdir "$ANALYSIS"

cp "$ROOT/GH125_AE_CAPTURE.in" "$WORK/"
cp "$ROOT/README.md" "$WORK/README_pipeline.md"

TARBALL="$ROOT/GH125_AE_SCF_GRID_STUDY_v1_results_${JOB}.tar.gz"
tar -czf "$TARBALL" -C "$WORK" \
  AE_raw_results.json AE_analysis capture_run bridge GH125_AE_CAPTURE.in README_pipeline.md captured_requests

echo
cat "$ANALYSIS/AE_report.txt"
echo
printf 'RESULT BUNDLE: %s\n' "$TARBALL"
echo "GH125 A-E SCF/grid study: COMPLETED"
