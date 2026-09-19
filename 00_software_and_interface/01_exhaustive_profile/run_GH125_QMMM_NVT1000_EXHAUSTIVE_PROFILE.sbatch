#!/bin/bash
#SBATCH --job-name=GH125_PROF1000
#SBATCH --partition=gpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=12G
#SBATCH --output=GH125_PROFILE.%j.out
#SBATCH --error=GH125_PROFILE.%j.err

set -eo pipefail
cd "$SLURM_SUBMIT_DIR"

# -----------------------------------------------------------------------------
# EXACT SAME SOFTWARE STACK AS THE SAFE-DM-REUSE PRODUCTION PACKAGE
# Amber22 amber.sh references variables such as PERL5LIB before defining them,
# so Bash nounset (-u) must be disabled while sourcing the environments.
# -----------------------------------------------------------------------------
set +u
source /software/amber22/amber.sh
source "$HOME/venvs/gpu4pyscf-cu12/bin/activate"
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

PY="$HOME/venvs/gpu4pyscf-cu12/bin/python"
ROOT="$PWD"
export G4P_PYTHON="$PY"

[[ -x "$AMBERHOME/bin/sander" ]] || { echo "ERROR: sander missing"; exit 20; }
[[ -x /software/PLUMED_2.8.0/bin/plumed ]] || { echo "ERROR: PLUMED 2.8.0 missing"; exit 21; }
[[ -f "$PLUMED_KERNEL" ]] || { echo "ERROR: PLUMED kernel missing"; exit 22; }
[[ -f "$ROOT/terachem_client.py" ]] || { echo "ERROR: terachem_client.py missing"; exit 23; }
[[ -f "$ROOT/analyze_exhaustive_profile.py" ]] || { echo "ERROR: analyzer missing"; exit 24; }

chmod +x "$ROOT/terachem" "$ROOT/terachem_client.py" "$ROOT/analyze_exhaustive_profile.py"
export PATH="$ROOT:$PATH"
[[ "$(readlink -f "$(which terachem)")" == "$(readlink -f "$ROOT/terachem")" ]] || {
  echo "ERROR: local profiling EXTERN wrapper is not first in PATH"
  exit 25
}

JOB="${SLURM_JOB_ID}"
PORT=$((36000 + JOB % 2000))

SERVER_DIR="server_QMMM_NVT1000_PROFILE_${JOB}"
SERVER_LOG="server_QMMM_NVT1000_PROFILE_${JOB}.log"
READY="server_QMMM_NVT1000_PROFILE_${JOB}.ready.json"
CLIENT_LOG="client_profile_${JOB}.jsonl"
WRAPPER_LOG="wrapper_profile_${JOB}.tsv"
GPU_LOG="gpu_profile_${JOB}.csv"
RUN_METRICS="run_metrics_${JOB}.json"

MDOUT="GH125_QMMM_NVT1000_PROFILE_${JOB}.out"
RST="GH125_QMMM_NVT1000_PROFILE_${JOB}.rst7"
NC="GH125_QMMM_NVT1000_PROFILE_${JOB}.nc"
MDINFO="GH125_QMMM_NVT1000_PROFILE_${JOB}.mdinfo"
OLD_SUMMARY="GH125_QMMM_NVT1000_PROFILE_${JOB}_production_summary.json"
PROFILE_PREFIX="GH125_QMMM_NVT1000_PROFILE_${JOB}"

export G4P_EXTERN_HOST=127.0.0.1
export G4P_EXTERN_PORT="$PORT"
export G4P_EXTERN_TIMEOUT=900
export G4P_CONV_TOL=1e-10
export G4P_MAX_CYCLE=100
export G4P_GRID_LEVEL=3
export G4P_POLL_INTERVAL=0.05
export G4P_CLIENT_PROFILE_LOG="$ROOT/$CLIENT_LOG"
export G4P_WRAPPER_PROFILE_LOG="$ROOT/$WRAPPER_LOG"

cleanup() {
  set +e
  if [[ -n "${GPU_MON_PID:-}" ]]; then
    kill "$GPU_MON_PID" 2>/dev/null || true
    wait "$GPU_MON_PID" 2>/dev/null || true
  fi
  if [[ -n "${SERVER_PID:-}" ]]; then
    "$PY" "$ROOT/shutdown_server.py" \
      --host "$G4P_EXTERN_HOST" \
      --port "$G4P_EXTERN_PORT" >/dev/null 2>&1 || true
    sleep 0.3
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT

rm -rf "$SERVER_DIR"
rm -f "$READY" "$CLIENT_LOG" "$WRAPPER_LOG" "$GPU_LOG" "$RUN_METRICS" \
      PUCK_QMMM_NVT1000_DMREUSE REACTION_QMMM_NVT1000_DMREUSE \
      tc_job.inp tc_job.dat old.tc_job.inp old.tc_job.dat \
      inpfile.xyz ptchrg.xyz startfile qmmm_region.pdb mdinfo

cat <<EOF
========================================================================
GH125 QM/MM NVT1000 — EXHAUSTIVE END-TO-END PROFILE
========================================================================
Date: $(date)
Host: $(hostname)
Job:  $JOB
sander: $AMBERHOME/bin/sander
Python: $PY
PLUMED_KERNEL=$PLUMED_KERNEL
EXTERN wrapper: $(which terachem)

PHYSICS: UNCHANGED from SAFE-DM-REUSE
  1000 steps x 1 fs = 1 ps
  NVT 300 K, Langevin gamma_ln=2 ps^-1
  ntc=1 ntf=1 qmshake=0
  QM :426-427, PBE/def2-SVP, EXTERN
  qmmm_int=1 qmcut=10.0 A qm_ewald=0
  PLUMED observables only, STRIDE=1
  SAFE previous-density reuse + cold fallback only on nonconvergence

PROFILING ADDED:
  complete Amber->terachem process lifetime
  client parsing/connect/HELLO/SUBMIT/poll/result/output
  server request diagnostic I/O + orchestration
  synchronized GPU4PySCF build/SCF/QM-grad/MM-grad/D2H
  nMM-change correlation + GPU/CuPy memory
  1-s GPU utilization/memory trace
========================================================================
EOF

plumed --version || true
nvidia-smi -L

# -----------------------------------------------------------------------------
# Start persistent GPU4PySCF server
# -----------------------------------------------------------------------------
"$PY" -u "$ROOT/extern_qm_server.py" \
  --host "$G4P_EXTERN_HOST" \
  --port "$G4P_EXTERN_PORT" \
  --ready-file "$READY" \
  --output "$SERVER_DIR" \
  > "$SERVER_LOG" 2>&1 &
SERVER_PID=$!

for i in $(seq 1 1200); do
  [[ -f "$READY" ]] && break
  kill -0 "$SERVER_PID" 2>/dev/null || {
    echo "ERROR: GPU4PySCF server died before READY"
    cat "$SERVER_LOG" || true
    exit 30
  }
  sleep 0.1
done
[[ -f "$READY" ]] || { echo "ERROR: server not READY"; exit 31; }

# -----------------------------------------------------------------------------
# Low-frequency GPU trace. It is diagnostic only; failure does not stop MD.
# -----------------------------------------------------------------------------
(
  echo "epoch_s,util_gpu_pct,util_mem_pct,memory_used_MiB,memory_free_MiB,power_W,sm_clock_MHz,mem_clock_MHz"
  while true; do
    EPOCH=$(date +%s.%N)
    LINE=$(nvidia-smi --query-gpu=utilization.gpu,utilization.memory,memory.used,memory.free,power.draw,clocks.sm,clocks.mem \
      --format=csv,noheader,nounits 2>/dev/null | head -1)
    [[ -n "$LINE" ]] && echo "$EPOCH,$LINE"
    sleep 1
  done
) > "$GPU_LOG" &
GPU_MON_PID=$!

# -----------------------------------------------------------------------------
# Production MD: exact same mdin/topology/restart as SAFE-DM-REUSE.
# High-resolution wall time is measured around sander itself.
# -----------------------------------------------------------------------------
echo
echo "=== Starting profiled production MD ==="
START_NS=$(date +%s%N)
START_ISO=$(date --iso-8601=seconds 2>/dev/null || date)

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

END_NS=$(date +%s%N)
END_ISO=$(date --iso-8601=seconds 2>/dev/null || date)
ELAPSED_S=$(awk -v a="$START_NS" -v b="$END_NS" 'BEGIN{printf "%.9f",(b-a)/1e9}')

# Stop background diagnostics before analysis.
kill "$GPU_MON_PID" 2>/dev/null || true
wait "$GPU_MON_PID" 2>/dev/null || true
GPU_MON_PID=""

cleanup
SERVER_PID=""
trap - EXIT

"$PY" - "$RUN_METRICS" "$SANDER_RC" "$ELAPSED_S" "$START_ISO" "$END_ISO" <<'PY'
import json,sys
out,rc,elapsed,start,end=sys.argv[1:]
x={
 "sander_rc":int(rc),
 "sander_wall_s":float(elapsed),
 "nstlim":1000,
 "dt_ps":0.001,
 "simulated_ps":1.0,
 "start":start,
 "end":end,
}
open(out,"w").write(json.dumps(x,indent=2))
PY

echo "sander return code: $SANDER_RC"
echo "sander wall time:   $ELAPSED_S s"

# Keep the old production summary for direct continuity with the previous run.
if [[ -d "$SERVER_DIR" ]]; then
  "$PY" "$ROOT/summarize_production.py" \
    --server-dir "$SERVER_DIR" \
    --mdout "$MDOUT" \
    --puck PUCK_QMMM_NVT1000_DMREUSE \
    --reaction REACTION_QMMM_NVT1000_DMREUSE \
    --output "$OLD_SUMMARY" || true
fi

# New exhaustive end-to-end analysis.
"$PY" "$ROOT/analyze_exhaustive_profile.py" \
  --server-dir "$SERVER_DIR" \
  --client-log "$CLIENT_LOG" \
  --wrapper-log "$WRAPPER_LOG" \
  --mdout "$MDOUT" \
  --run-metrics "$RUN_METRICS" \
  --baseline "$ROOT/baseline_705879.json" \
  --output-prefix "$PROFILE_PREFIX" || true

echo
echo "=== Comparison to completed baseline job 705879 ==="
"$PY" "$ROOT/compare_to_705879.py" "$OLD_SUMMARY" \
  --baseline "$ROOT/baseline_705879.json" || true

echo
echo "=== Main profile report ==="
cat "${PROFILE_PREFIX}_report.txt" 2>/dev/null || true

# Compact review bundle: all timings/results, but exclude request_*.npz payloads
# because their timing is already recorded and 1001 files make upload bulky.
TARBALL="GH125_QMMM_NVT1000_EXHAUSTIVE_PROFILE_results_${JOB}.tar.gz"
tar -czf "$TARBALL" \
  "$MDOUT" "$RST" "$NC" "$MDINFO" \
  PUCK_QMMM_NVT1000_DMREUSE REACTION_QMMM_NVT1000_DMREUSE \
  "$RUN_METRICS" "$CLIENT_LOG" "$WRAPPER_LOG" "$GPU_LOG" "$SERVER_LOG" \
  "$OLD_SUMMARY" \
  "${PROFILE_PREFIX}_summary.json" "${PROFILE_PREFIX}_report.txt" "${PROFILE_PREFIX}_merged.csv" \
  "$SERVER_DIR"/server_profile.jsonl "$SERVER_DIR"/server_transport_summary.json \
  "$SERVER_DIR"/result_*.json \
  GH125_QMMM_NVT1000_DMREUSE_SAFE.in plumed.dat baseline_705879.json \
  2>/dev/null || true

echo
echo "Results bundle: $TARBALL"
echo "Upload THIS tar.gz back for analysis."

if [[ "$SANDER_RC" -ne 0 ]]; then
  echo "PRODUCTION FAILED: sander rc=$SANDER_RC"
  tail -150 "$MDOUT" || true
  exit "$SANDER_RC"
fi

echo "GH125 QM/MM NVT1000 EXHAUSTIVE PROFILE: COMPLETED"
