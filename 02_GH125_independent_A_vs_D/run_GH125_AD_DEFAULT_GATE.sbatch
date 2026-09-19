#!/bin/bash
#SBATCH --job-name=GH125_AD_GATE
#SBATCH --partition=gpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=16G
#SBATCH --time=04:00:00
#SBATCH --output=GH125_AD_GATE.%j.out
#SBATCH --error=GH125_AD_GATE.%j.err

set -eo pipefail
cd "$SLURM_SUBMIT_DIR"
ROOT="$PWD"; JOB="$SLURM_JOB_ID"; WORK="$ROOT/AD_COMPARE_${JOB}"; STRUCT="$WORK/structural"; ANALYSIS="$WORK/AD_analysis"
mkdir -p "$WORK" "$STRUCT" "$ANALYSIS"

set +u
source /software/amber22/amber.sh
VENV="${GPU4PYSCF_VENV:-$HOME/venvs/gpu4pyscf-cu12}"
source "$VENV/bin/activate"
set -u
export PATH=/software/PLUMED_2.8.0/bin:$ROOT:$PATH
export LD_LIBRARY_PATH=/software/PLUMED_2.8.0/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
export PLUMED_KERNEL=/software/PLUMED_2.8.0/lib/libplumedKernel.so
export CUDA_HOME=/usr/local/cuda-12.1
export PATH="$CUDA_HOME/bin:$PATH"
export LD_LIBRARY_PATH="$CUDA_HOME/lib64:${LD_LIBRARY_PATH:-}"
export OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 MKL_NUM_THREADS=4
PY="$VENV/bin/python"

[[ -x "$AMBERHOME/bin/sander" ]] || { echo 'ERROR: sander missing'; exit 20; }
command -v cpptraj >/dev/null || { echo 'ERROR: cpptraj missing'; exit 21; }
chmod +x "$ROOT/terachem" "$ROOT/run_cpptraj_ad.sh"
[[ "$(readlink -f "$(which terachem)")" == "$(readlink -f "$ROOT/terachem")" ]] || { echo 'ERROR: local terachem shim not first in PATH'; exit 22; }

export G4P_USE_DF=1
export G4P_DM_PREDICTOR=previous
unset G4P_DIIS_SPACE || true
export G4P_SYNC_TIMING=0
export G4P_MAX_CYCLE=100
export G4P_CHECKPOINT_STRIDE=100
export G4P_LIVE_STRIDE=10
export G4P_BRIDGE_TIMEOUT=900

cat <<EOT
================================================================================
GH125 A vs D PAIRED NVT1000 DEFAULT GATE | job $JOB
================================================================================
A: conv_tol=1e-10, grid level 3
D: conv_tol=1e-9,  grid level 2
Both branches:
  same GH125_M2_frame0.rst7
  same GH125_QMMM_NVT1000_AD.in
  same Langevin seed ig=71277
  same PBE/def2-SVP + DF + previous-density reuse + daemon/FIFO
  1000 steps x 1 fs, NVT 300 K, PLUMED observational only
Branches run sequentially on the SAME allocated GPU/node.
================================================================================
EOT
nvidia-smi -L

run_branch() (
  set -eo pipefail
  LABEL="$1"; TOL="$2"; GRID="$3"; DIR="$WORK/$LABEL"; BRIDGE="$DIR/bridge"
  mkdir -p "$DIR" "$BRIDGE"
  cp "$ROOT/plumed.dat" "$DIR/plumed.dat"
  cd "$DIR"

  export G4P_CONV_TOL="$TOL"
  export G4P_GRID_LEVEL="$GRID"
  REQ="$BRIDGE/request.fifo"; DONE="$BRIDGE/done.fifo"; RESULT="$BRIDGE/result.fifo"
  ERR="$BRIDGE/last_error.txt"; READY="$BRIDGE/ready.json"; METRICS="$DIR/engine_metrics.json"; LIVE="$DIR/live.json"; LOG="$DIR/daemon.log"
  mkfifo "$REQ" "$DONE" "$RESULT"
  export G4P_BRIDGE_REQ_FIFO="$REQ" G4P_BRIDGE_DONE_FIFO="$DONE" G4P_BRIDGE_RESULT_FIFO="$RESULT" G4P_BRIDGE_ERROR_FILE="$ERR"

  DAEMON_PID=""
  cleanup() {
    set +e
    if [[ -n "${DAEMON_PID:-}" ]] && kill -0 "$DAEMON_PID" 2>/dev/null; then
      printf '__STOP__\n' > "$REQ" 2>/dev/null || true
      for _ in $(seq 1 100); do kill -0 "$DAEMON_PID" 2>/dev/null || break; sleep 0.1; done
      kill "$DAEMON_PID" 2>/dev/null || true; wait "$DAEMON_PID" 2>/dev/null || true
    fi
    rm -f "$REQ" "$DONE" "$RESULT"
  }
  trap cleanup EXIT

  rm -f tc_job.inp tc_job.dat old.tc_job.inp old.tc_job.dat inpfile.xyz ptchrg.xyz startfile qmmm_region.pdb mdinfo \
        PUCK_QMMM_NVT1000_DMREUSE REACTION_QMMM_NVT1000_DMREUSE

  "$PY" -u "$ROOT/direct_extern_daemon.py" \
    --request-fifo "$REQ" --done-fifo "$DONE" --result-fifo "$RESULT" \
    --error-file "$ERR" --ready-file "$READY" --metrics "$METRICS" --live "$LIVE" > "$LOG" 2>&1 &
  DAEMON_PID=$!; export G4P_BRIDGE_PID="$DAEMON_PID"
  for _ in $(seq 1 1200); do
    [[ -f "$READY" ]] && break
    kill -0 "$DAEMON_PID" 2>/dev/null || { echo "ERROR: $LABEL daemon died"; cat "$LOG"; exit 30; }
    sleep 0.1
  done
  [[ -f "$READY" ]] || { echo "ERROR: $LABEL daemon not READY"; exit 31; }

  echo "=== BRANCH $LABEL START tol=$TOL grid=$GRID $(date) ==="
  START=$(date +%s.%N)
  set +e
  "$AMBERHOME/bin/sander" -O \
    -i "$ROOT/GH125_QMMM_NVT1000_AD.in" -o "GH125_${LABEL}.out" \
    -p "$ROOT/GH125_alpha_mannose_tip3p_oct.prmtop" -c "$ROOT/GH125_M2_frame0.rst7" \
    -r "GH125_${LABEL}.rst7" -x "GH125_${LABEL}.nc" -inf "GH125_${LABEL}.mdinfo"
  RC=$?
  set -e
  END=$(date +%s.%N); WALL=$(awk -v a="$START" -v b="$END" 'BEGIN{printf "%.6f",b-a}')
  cleanup; DAEMON_PID=""; trap - EXIT
  "$PY" - "$DIR/run_metadata.json" "$LABEL" "$TOL" "$GRID" "$WALL" "$RC" <<'PY'
import json,sys
p,label,tol,grid,wall,rc=sys.argv[1:]
json.dump({'branch':label,'conv_tol':float(tol),'grid_level':int(grid),'wall_s':float(wall),'sander_rc':int(rc)},open(p,'w'),indent=2)
PY
  echo "=== BRANCH $LABEL END rc=$RC wall=$WALL s $(date) ==="
  if [[ "$RC" -ne 0 ]]; then tail -150 "GH125_${LABEL}.out" || true; exit "$RC"; fi
)

# A and D both start independently from the exact same restart/input/seed.
run_branch A 1e-10 3
run_branch D 1e-9 2

# Structural analysis from production-format trajectories (ntwx=10) and final restarts.
"$ROOT/run_cpptraj_ad.sh" "$ROOT/GH125_alpha_mannose_tip3p_oct.prmtop" "$ROOT/GH125_M2_frame0.rst7" "$WORK/A" "$WORK/D" "$STRUCT"

# Integrated performance + thermodynamics + PLUMED + structural decision analysis.
"$PY" "$ROOT/analyze_ad_md.py" --a-dir "$WORK/A" --d-dir "$WORK/D" --struct-dir "$STRUCT" \
  --ae-reference "$ROOT/AE_D_REFERENCE.json" --outdir "$ANALYSIS"

cp "$ROOT/GH125_QMMM_NVT1000_AD.in" "$WORK/"
cp "$ROOT/plumed.dat" "$WORK/plumed_input.dat"
cp "$ROOT/AE_D_REFERENCE.json" "$WORK/"
cp "$ROOT/README.md" "$WORK/README_pipeline.md"

# Keep the result bundle upload-friendly: derived analyses + metrics + final restarts + PLUMED,
# but omit the two large NetCDF trajectories by default. They remain in AD_COMPARE_JOBID/A,D.
TARBALL="$ROOT/GH125_QMMM_AD_DEFAULT_GATE_v1_results_${JOB}.tar.gz"
COMMON_FILES=(
  AD_analysis structural AE_D_REFERENCE.json GH125_QMMM_NVT1000_AD.in plumed_input.dat README_pipeline.md
  A/GH125_A.out A/GH125_A.rst7 A/GH125_A.mdinfo A/engine_metrics.json A/engine_metrics.csv A/daemon.log A/run_metadata.json A/PUCK_QMMM_NVT1000_DMREUSE A/REACTION_QMMM_NVT1000_DMREUSE
  D/GH125_D.out D/GH125_D.rst7 D/GH125_D.mdinfo D/engine_metrics.json D/engine_metrics.csv D/daemon.log D/run_metadata.json D/PUCK_QMMM_NVT1000_DMREUSE D/REACTION_QMMM_NVT1000_DMREUSE
)
if [[ "${INCLUDE_TRAJ:-0}" == "1" ]]; then
  tar -czf "$TARBALL" -C "$WORK" "${COMMON_FILES[@]}" A/GH125_A.nc D/GH125_D.nc
else
  tar -czf "$TARBALL" -C "$WORK" "${COMMON_FILES[@]}"
fi

echo
cat "$ANALYSIS/AD_report.txt"
echo
printf 'RESULT BUNDLE: %s\n' "$TARBALL"
echo "Raw trajectories retained at: $WORK/A/GH125_A.nc and $WORK/D/GH125_D.nc"
echo "GH125 A vs D DEFAULT GATE: COMPLETED"
