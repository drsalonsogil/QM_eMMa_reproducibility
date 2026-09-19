#!/bin/bash
#SBATCH --job-name=emma_Menshutkin_A_250_275_BF45
#SBATCH --partition=gpu
#SBATCH --nodelist=methionine
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=16G
#SBATCH --output=qm_emma_NH3_CH3Br_WTMETA_A_250_275PS_BF45.%j.out
#SBATCH --error=qm_emma_NH3_CH3Br_WTMETA_A_250_275PS_BF45.%j.err

# Intentionally no #SBATCH --time directive.

set -eo pipefail
cd "$SLURM_SUBMIT_DIR"

ROOT="$PWD"
JOB="$SLURM_JOB_ID"
WORK="$ROOT/QM_EMMA_WTMETA_A_250_275PS_BF45_${JOB}"
BRIDGE="$WORK/bridge"
mkdir -p "$WORK" "$BRIDGE"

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
export OMP_NUM_THREADS=4
export OPENBLAS_NUM_THREADS=4
export MKL_NUM_THREADS=4
PY="$VENV/bin/python"

GHROOT="${QMEMMA_ENGINE_ROOT:-/home/santi/tests_QMMM/qm_emma/qm_emma_GH125_EQ10PS_D_TRYPTOPHANE_v2}"
export PYTHONPATH="$GHROOT${PYTHONPATH:+:$PYTHONPATH}"

[[ "$(hostname -s)" == methionine* ]] || {
  echo "ERROR: wrong node $(hostname)"
  exit 10
}
[[ -x "$AMBERHOME/bin/sander" ]] || {
  echo "ERROR: sander missing"
  exit 11
}
[[ -f "$GHROOT/persistent_engine_optimized.py" ]] || {
  echo "ERROR: persistent_engine_optimized.py missing from $GHROOT"
  exit 15
}

TOP="$ROOT/NH3_CH3Br_tip3p_14A.prmtop"
START="$ROOT/NH3_CH3Br_WTMETA_A_250PS_START.rst7"
MDIN="$ROOT/NH3_CH3Br_WTMETA_A_250_275PS_BF45.in"
PLUMED_SRC="$ROOT/plumed_NH3_CH3Br_wtmeta_restart.dat"
HILLS_SRC="$ROOT/HILLS_NH3_CH3Br"
DAEMON="$ROOT/direct_extern_daemon_pbe0_svpd.py"
SHIM="$ROOT/terachem"

if [[ ! -f "$TOP" ]]; then
  for cand in     "$ROOT/../../qmmm_equilibration/NH3_CH3Br_tip3p_14A.prmtop"     "$ROOT/../../prep/NH3_CH3Br_tip3p_14A.prmtop"     "$ROOT/../qmmm_equilibration/NH3_CH3Br_tip3p_14A.prmtop"     "$ROOT/../prep/NH3_CH3Br_tip3p_14A.prmtop"     "/home/santi/tests_QMMM/qm_emma/reaction/qmmm_equilibration/NH3_CH3Br_tip3p_14A.prmtop"     "/home/santi/tests_QMMM/qm_emma/reaction/prep/NH3_CH3Br_tip3p_14A.prmtop"
  do
    if [[ -f "$cand" ]]; then
      cp "$cand" "$TOP"
      echo "Topology copied from: $cand"
      break
    fi
  done
fi

for f in "$TOP" "$START" "$MDIN" "$PLUMED_SRC" "$HILLS_SRC" "$DAEMON" "$SHIM"; do
  [[ -f "$f" ]] || {
    echo "ERROR: required file missing: $f"
    exit 14
  }
done

HILLS_BEFORE=$(awk '!/^#/ && NF {n++} END{print n+0}' "$HILLS_SRC")
[[ "$HILLS_BEFORE" -eq 1660 ]] || {
  echo "ERROR: expected 1660 accumulated hills at 250 ps, found $HILLS_BEFORE"
  exit 16
}
echo "Accumulated HILLS before restart: $HILLS_BEFORE"

chmod +x "$SHIM"
[[ "$(readlink -f "$(which terachem)")" == "$(readlink -f "$SHIM")" ]] || {
  echo "ERROR: local terachem shim not first in PATH"
  exit 12
}

"$PY" - <<'PYTEST'
import sys
from persistent_engine_optimized import GPU4PySCFEngine
print("persistent_engine_optimized import: OK")
print("module:", sys.modules["persistent_engine_optimized"].__file__)
PYTEST

# Configuration A, unchanged.
export G4P_USE_DF=1
export G4P_DM_PREDICTOR=previous
export G4P_CONV_TOL=1e-10
export G4P_GRID_LEVEL=3
export G4P_MAX_CYCLE=100
export G4P_SYNC_TIMING=0
export G4P_CHECKPOINT_STRIDE=100
export G4P_LIVE_STRIDE=10
export G4P_BRIDGE_TIMEOUT=900
unset G4P_DIIS_SPACE || true

cp "$HILLS_SRC" "$WORK/HILLS_NH3_CH3Br"
cp "$PLUMED_SRC" "$WORK/plumed_NH3_CH3Br_wtmeta_restart.dat"

for f in   COLVAR_NH3_CH3Br_0_25PS   COLVAR_NH3_CH3Br_25_50PS   COLVAR_NH3_CH3Br_50_75PS   COLVAR_NH3_CH3Br_75_100PS   COLVAR_NH3_CH3Br_100_125PS   COLVAR_NH3_CH3Br_125_150PS   COLVAR_NH3_CH3Br_150_175PS   COLVAR_NH3_CH3Br_175_200PS   COLVAR_NH3_CH3Br_200_225PS   COLVAR_NH3_CH3Br_225_250PS   FES_NH3_CH3Br_0_75PS.dat   FES_NH3_CH3Br_0_100PS.dat   FES_NH3_CH3Br_0_125PS.dat   FES_NH3_CH3Br_0_150PS.dat   FES_NH3_CH3Br_0_175PS.dat   FES_NH3_CH3Br_0_200PS.dat   FES_NH3_CH3Br_0_225PS.dat   FES_NH3_CH3Br_0_250PS.dat
do
  [[ -f "$ROOT/$f" ]] && cp "$ROOT/$f" "$WORK/$f"
done

REQ="$BRIDGE/request.fifo"
DONE="$BRIDGE/done.fifo"
RESULT="$BRIDGE/result.fifo"
ERR="$BRIDGE/last_error.txt"
READY="$BRIDGE/ready.json"
METRICS="$WORK/engine_metrics.json"
LIVE="$WORK/live.json"
LOG="$WORK/daemon.log"

mkfifo "$REQ" "$DONE" "$RESULT"
export G4P_BRIDGE_REQ_FIFO="$REQ"
export G4P_BRIDGE_DONE_FIFO="$DONE"
export G4P_BRIDGE_RESULT_FIFO="$RESULT"
export G4P_BRIDGE_ERROR_FILE="$ERR"

DAEMON_PID=""
cleanup() {
  set +e
  if [[ -n "${DAEMON_PID:-}" ]] && kill -0 "$DAEMON_PID" 2>/dev/null; then
    printf '__STOP__\n' > "$REQ" 2>/dev/null || true
    sleep 1
    kill "$DAEMON_PID" 2>/dev/null || true
    wait "$DAEMON_PID" 2>/dev/null || true
  fi
  rm -f "$REQ" "$DONE" "$RESULT"
}
trap cleanup EXIT

cd "$WORK"
rm -f tc_job.inp tc_job.dat old.tc_job.inp old.tc_job.dat       inpfile.xyz ptchrg.xyz startfile qmmm_region.pdb mdinfo       COLVAR_NH3_CH3Br_250_275PS

"$PY" -u "$DAEMON"   --request-fifo "$REQ"   --done-fifo "$DONE"   --result-fifo "$RESULT"   --error-file "$ERR"   --ready-file "$READY"   --metrics "$METRICS"   --live "$LIVE" > "$LOG" 2>&1 &

DAEMON_PID=$!
export G4P_BRIDGE_PID="$DAEMON_PID"

for _ in $(seq 1 1200); do
  [[ -f "$READY" ]] && break
  kill -0 "$DAEMON_PID" 2>/dev/null || {
    echo "ERROR: QM_eMMa daemon died"
    cat "$LOG"
    exit 20
  }
  sleep 0.1
done
[[ -f "$READY" ]] || {
  echo "ERROR: daemon did not become READY"
  exit 21
}

cat <<EOT
================================================================================
 NH3 + CH3Br | QM_eMMa A | WT-MetaD 250 -> 275 ps | BF45 | job $JOB
================================================================================
 Start: exact 250 ps restart + accumulated 1660-hill history
 25000 steps x 1 fs = 25 ps
 PBE0/def2-SVPD; configuration A: conv_tol=1e-10, grid=3
 WT-MetaD: xi=d(C-Br)-d(C-N), SIGMA=0.10 A, HEIGHT=1.00 kcal/mol
           PACE=150 fs, BIASFACTOR=45, RESTART=YES
 Expected final accumulated HILLS: 1826
================================================================================
EOT

START_WALL=$(date +%s.%N)
set +e
"$AMBERHOME/bin/sander" -O   -i "$MDIN"   -o "NH3_CH3Br_WTMETA_A_250_275PS_BF45.out"   -p "$TOP"   -c "$START"   -r "NH3_CH3Br_WTMETA_A_275PS.rst7"   -x "NH3_CH3Br_WTMETA_A_250_275PS_BF45.nc"   -inf "NH3_CH3Br_WTMETA_A_250_275PS_BF45.mdinfo"
RC=$?
set -e
END_WALL=$(date +%s.%N)
WALL=$(awk -v a="$START_WALL" -v b="$END_WALL" 'BEGIN{printf "%.6f",b-a}')

cleanup
DAEMON_PID=""
trap - EXIT

HILLS_AFTER=$(awk '!/^#/ && NF {n++} END{print n+0}' HILLS_NH3_CH3Br)
HILLS_ADDED=$((HILLS_AFTER-HILLS_BEFORE))

"$PY" - "$WORK/run_metadata.json" "$WALL" "$RC" "$HILLS_BEFORE" "$HILLS_AFTER" "$HILLS_ADDED" <<'PYMETA'
import json,sys
p,wall,rc,hb,ha,hadd=sys.argv[1:]
json.dump({
  "program":"qm_emma",
  "system":"NH3+CH3Br explicit TIP3P",
  "configuration":"A",
  "method":"PBE0/def2-SVPD",
  "calculation":"WTMetaD_restart_block11_250_275ps_BF45",
  "conv_tol":1e-10,
  "grid_level":3,
  "use_df":True,
  "dm_predictor":"previous",
  "wall_s":float(wall),
  "sander_rc":int(rc),
  "steps":25000,
  "dt_ps":0.001,
  "block_start_ps":250.0,
  "block_target_ps":25.0,
  "cumulative_target_ps":275.0,
  "sigma_A":0.10,
  "height_kcal_mol":1.00,
  "biasfactor_schedule":"0-125 ps: 25; 125-200 ps: 35; 200-225 ps: 40; 225-275 ps: 45",
  "pace_steps":150,
  "biasfactor":45.0,
  "plumed_metad_restart":True,
  "hills_before":int(hb),
  "hills_after":int(ha),
  "hills_added":int(hadd)
}, open(p,"w"), indent=2)
PYMETA

if [[ "$RC" -ne 0 ]]; then
  echo "ERROR: sander rc=$RC"
  tail -200 "NH3_CH3Br_WTMETA_A_250_275PS_BF45.out" || true
  [[ -f "$ERR" ]] && cat "$ERR"
  exit "$RC"
fi

if [[ "$HILLS_AFTER" -eq 1826 ]]; then
  echo "HILLS continuity check: OK (1660 -> 1826)"
else
  echo "WARNING: final HILLS count $HILLS_AFTER; expected 1826"
fi

set +e
bash "$ROOT/reconstruct_fes_0_275PS.sh"   HILLS_NH3_CH3Br FES_NH3_CH3Br_0_275PS.dat   > reconstruct_fes_0_275PS.log 2>&1
FES_RC=$?
set -e

cp "$MDIN" "$WORK/"
cp "$PLUMED_SRC" "$WORK/plumed_input.dat"
cp "$ROOT/README.md" "$WORK/README_pipeline.md"

TARBALL="$ROOT/qm_emma_NH3_CH3Br_WTMETA_A_250_275PS_BF45_results_${JOB}.tar.gz"

FILES=(
  "NH3_CH3Br_WTMETA_A_250_275PS_BF45.out"
  "NH3_CH3Br_WTMETA_A_275PS.rst7"
  "NH3_CH3Br_WTMETA_A_250_275PS_BF45.mdinfo"
  "NH3_CH3Br_WTMETA_A_250_275PS_BF45.nc"
  engine_metrics.json engine_metrics.csv
  engine_metrics_checkpoint.json engine_metrics_checkpoint.csv
  daemon.log run_metadata.json live.json
  HILLS_NH3_CH3Br
  COLVAR_NH3_CH3Br_250_275PS
  COLVAR_NH3_CH3Br_225_250PS
  COLVAR_NH3_CH3Br_200_225PS
  COLVAR_NH3_CH3Br_175_200PS
  COLVAR_NH3_CH3Br_150_175PS
  COLVAR_NH3_CH3Br_125_150PS
  COLVAR_NH3_CH3Br_100_125PS
  COLVAR_NH3_CH3Br_75_100PS
  COLVAR_NH3_CH3Br_50_75PS
  COLVAR_NH3_CH3Br_25_50PS
  COLVAR_NH3_CH3Br_0_25PS
  FES_NH3_CH3Br_0_75PS.dat
  FES_NH3_CH3Br_0_100PS.dat
  FES_NH3_CH3Br_0_125PS.dat
  FES_NH3_CH3Br_0_150PS.dat
  FES_NH3_CH3Br_0_175PS.dat
  FES_NH3_CH3Br_0_200PS.dat
  FES_NH3_CH3Br_0_225PS.dat
  FES_NH3_CH3Br_0_250PS.dat
  FES_NH3_CH3Br_0_275PS.dat
  "NH3_CH3Br_WTMETA_A_250_275PS_BF45.in"
  plumed_input.dat
  README_pipeline.md
  reconstruct_fes_0_275PS.log
)

EXISTING=()
for f in "${FILES[@]}"; do
  [[ -f "$f" ]] && EXISTING+=("$f")
done
tar -czf "$TARBALL" -C "$WORK" "${EXISTING[@]}"

echo
echo "FES reconstruction rc=$FES_RC"
echo "HILLS: $HILLS_BEFORE -> $HILLS_AFTER (added $HILLS_ADDED)"
echo "RESULT BUNDLE: $TARBALL"
echo "Final restart: $WORK/NH3_CH3Br_WTMETA_A_275PS.rst7"
echo "qm_emma WT-MetaD A 250-275 ps BF45: COMPLETED"
