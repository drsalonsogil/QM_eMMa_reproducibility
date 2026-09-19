#!/bin/bash
#SBATCH --job-name=emma_Menshutkin_eq5
#SBATCH --partition=gpu
#SBATCH --nodelist=methionine
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=16G
#SBATCH --output=qm_emma_NH3_CH3Br_EQ5PS.%j.out
#SBATCH --error=qm_emma_NH3_CH3Br_EQ5PS.%j.err

# Intentionally NO #SBATCH --time directive.

set -eo pipefail
cd "$SLURM_SUBMIT_DIR"

ROOT="$PWD"
JOB="$SLURM_JOB_ID"
WORK="$ROOT/QM_EMMA_EQ5PS_${JOB}"
BRIDGE="$WORK/bridge"
mkdir -p "$WORK" "$BRIDGE"

set +u
source /software/amber22/amber.sh
VENV="${GPU4PYSCF_VENV:-$HOME/venvs/gpu4pyscf-cu12}"
source "$VENV/bin/activate"
set -u

export CUDA_HOME=/usr/local/cuda-12.1
export PATH="$CUDA_HOME/bin:$ROOT:$PATH"
export LD_LIBRARY_PATH="$CUDA_HOME/lib64:${LD_LIBRARY_PATH:-}"

export OMP_NUM_THREADS=4
export OPENBLAS_NUM_THREADS=4
export MKL_NUM_THREADS=4
PY="$VENV/bin/python"

# Reuse the validated local QM_eMMa engine/modules from the working GH125 pipeline.
GHROOT="/home/santi/tests_QMMM/qm_emma/qm_emma_GH125_EQ10PS_D_TRYPTOPHANE_v2"
export PYTHONPATH="$GHROOT${PYTHONPATH:+:$PYTHONPATH}"

[[ "$(hostname -s)" == methionine* ]] || {
  echo "ERROR: allocated node is $(hostname), expected methionine"
  exit 10
}
[[ -x "$AMBERHOME/bin/sander" ]] || {
  echo "ERROR: sander missing"
  exit 11
}

TOP="$ROOT/NH3_CH3Br_tip3p_14A.prmtop"
START="$ROOT/NH3_CH3Br_QMMM_START.rst7"
MDIN="$ROOT/NH3_CH3Br_QM_EMMA_D_EQ5PS.in"
DAEMON="$ROOT/direct_extern_daemon_pbe0_svpd.py"
SHIM="$ROOT/terachem"

for f in "$TOP" "$START" "$MDIN" "$DAEMON" "$SHIM"; do
  [[ -f "$f" ]] || {
    echo "ERROR: required file missing: $f"
    exit 12
  }
done

chmod +x "$SHIM"
[[ "$(readlink -f "$(which terachem)")" == "$(readlink -f "$SHIM")" ]] || {
  echo "ERROR: local terachem shim not first in PATH"
  echo "which terachem: $(which terachem || true)"
  exit 13
}


echo "Testing QM_eMMa Python imports..."
"$PY" - <<'PYTEST'
import sys
from persistent_engine_optimized import GPU4PySCFEngine
print("persistent_engine_optimized import: OK")
print("module:", sys.modules["persistent_engine_optimized"].__file__)
PYTEST

# qm_emma configuration D
export G4P_USE_DF=1
export G4P_DM_PREDICTOR=previous
export G4P_CONV_TOL=1e-9
export G4P_GRID_LEVEL=2
export G4P_MAX_CYCLE=100
export G4P_SYNC_TIMING=0
export G4P_CHECKPOINT_STRIDE=100
export G4P_LIVE_STRIDE=10
export G4P_BRIDGE_TIMEOUT=900
unset G4P_DIIS_SPACE || true

{
  echo "hostname=$(hostname)"
  echo "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-unset}"
  nvidia-smi -L || true
  nvidia-smi --query-gpu=name,uuid,memory.total,driver_version --format=csv,noheader || true
} > "$WORK/gpu_info.txt"
cat "$WORK/gpu_info.txt"

"$PY" - <<'PY' > "$WORK/cupy_gpu_info.txt"
import cupy as cp
p=cp.cuda.runtime.getDeviceProperties(0)
name=p['name'].decode() if isinstance(p['name'],bytes) else p['name']
print('CuPy visible device 0:', name)
print('compute capability:', p['major'], p['minor'])
print('totalGlobalMem:', p['totalGlobalMem'])
PY
cat "$WORK/cupy_gpu_info.txt"

# Record exactly which local backend is being executed.
sha256sum "$DAEMON" "$SHIM" > "$WORK/backend_sha256.txt"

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
    for _ in $(seq 1 100); do
      kill -0 "$DAEMON_PID" 2>/dev/null || break
      sleep 0.1
    done
    kill "$DAEMON_PID" 2>/dev/null || true
    wait "$DAEMON_PID" 2>/dev/null || true
  fi
  rm -f "$REQ" "$DONE" "$RESULT"
}
trap cleanup EXIT

cd "$WORK"
rm -f tc_job.inp tc_job.dat old.tc_job.inp old.tc_job.dat \
      inpfile.xyz ptchrg.xyz startfile qmmm_region.pdb mdinfo

"$PY" -u "$DAEMON" \
  --request-fifo "$REQ" \
  --done-fifo "$DONE" \
  --result-fifo "$RESULT" \
  --error-file "$ERR" \
  --ready-file "$READY" \
  --metrics "$METRICS" \
  --live "$LIVE" > "$LOG" 2>&1 &

DAEMON_PID=$!
export G4P_BRIDGE_PID="$DAEMON_PID"

for _ in $(seq 1 1200); do
  [[ -f "$READY" ]] && break
  kill -0 "$DAEMON_PID" 2>/dev/null || {
    echo "ERROR: qm_emma daemon died"
    cat "$LOG"
    exit 20
  }
  sleep 0.1
done

[[ -f "$READY" ]] || {
  echo "ERROR: qm_emma daemon not READY"
  exit 21
}

cat <<EOT
================================================================================
 qm_emma | Menshutkin NH3 + CH3Br | D | QM/MM EQ 5 ps | job $JOB
================================================================================
 node: $(hostname)
 5000 steps x 1.0 fs = 5 ps
 NVT 300 K; Langevin gamma=5 ps^-1
 weak positional restraint on :1-2 = 0.25 kcal mol^-1 A^-2
 no SHAKE
 QM region = :1-2 = NH3 + CH3Br (9 atoms)
 QM charge = 0; singlet
 target electronic method = PBE0/def2-SVPD + density fitting
 qm_emma D = conv_tol 1e-9, grid level 2, previous-DM reuse, cold fallback
 electrostatic embedding through Amber EXTERN; qmmm_int=1; qmcut=10 A
 no PLUMED / no metadynamics in this equilibration
================================================================================
EOT

START_WALL=$(date +%s.%N)

set +e
"$AMBERHOME/bin/sander" -O \
  -i "$MDIN" \
  -o NH3_CH3Br_QM_EMMA_D_EQ5PS.out \
  -p "$TOP" \
  -c "$START" \
  -ref "$START" \
  -r NH3_CH3Br_QM_EMMA_D_EQ5PS.rst7 \
  -x NH3_CH3Br_QM_EMMA_D_EQ5PS.nc \
  -inf NH3_CH3Br_QM_EMMA_D_EQ5PS.mdinfo
RC=$?
set -e

END_WALL=$(date +%s.%N)
WALL=$(awk -v a="$START_WALL" -v b="$END_WALL" 'BEGIN{printf "%.6f",b-a}')

cleanup
DAEMON_PID=""
trap - EXIT

GPU_NAME=$("$PY" - <<'PY'
import cupy as cp
p=cp.cuda.runtime.getDeviceProperties(0)
n=p['name']
print(n.decode() if isinstance(n,bytes) else n)
PY
)

"$PY" - "$WORK/run_metadata.json" "$WALL" "$RC" "$GPU_NAME" "${CUDA_VISIBLE_DEVICES:-}" <<'PY'
import json,sys
p,wall,rc,gpu,cuda=sys.argv[1:]
json.dump({
    'program':'qm_emma',
    'system':'NH3+CH3Br explicit TIP3P',
    'configuration':'D',
    'target_method':'PBE0/def2-SVPD',
    'node':'methionine',
    'conv_tol':1e-9,
    'grid_level':2,
    'use_df':True,
    'dm_predictor':'previous',
    'wall_s':float(wall),
    'sander_rc':int(rc),
    'gpu':gpu,
    'cuda_visible_devices':cuda,
    'steps':5000,
    'dt_ps':0.001,
    'target_ps':5.0
},open(p,'w'),indent=2)
PY

if [[ "$RC" -ne 0 ]]; then
  echo "ERROR: sander rc=$RC"
  tail -200 NH3_CH3Br_QM_EMMA_D_EQ5PS.out || true
  [[ -f "$ERR" ]] && { echo "Bridge error:"; cat "$ERR"; }
  exit "$RC"
fi

"$PY" "$ROOT/summarize_eq5ps.py" \
  "$WORK/run_metadata.json" \
  "$WORK/NH3_CH3Br_QM_EMMA_D_EQ5PS.out" \
  "$WORK/EQ5PS_report.txt" | tee "$WORK/EQ5PS_report.stdout.txt"

# Simple final geometry sanity check.
"$AMBERHOME/bin/cpptraj" -p "$TOP" <<EOF > "$WORK/cpptraj_final.log" 2>&1
trajin $WORK/NH3_CH3Br_QM_EMMA_D_EQ5PS.rst7
distance CN  :1@C :2@N
distance CBr :1@C :1@BR
run
writedata $WORK/final_CN.dat CN
writedata $WORK/final_CBr.dat CBr
EOF

echo
echo "Final C-N:"
cat "$WORK/final_CN.dat" || true
echo "Final C-Br:"
cat "$WORK/final_CBr.dat" || true

cp "$MDIN" "$WORK/"
cp "$DAEMON" "$WORK/"
cp "$SHIM" "$WORK/"
cp "$ROOT/README.md" "$WORK/README_pipeline.md"

TARBALL="$ROOT/qm_emma_NH3_CH3Br_EQ5PS_D_PBE0_SVPD_results_${JOB}.tar.gz"
tar -czf "$TARBALL" -C "$WORK" \
  NH3_CH3Br_QM_EMMA_D_EQ5PS.out \
  NH3_CH3Br_QM_EMMA_D_EQ5PS.rst7 \
  NH3_CH3Br_QM_EMMA_D_EQ5PS.mdinfo \
  engine_metrics.json \
  daemon.log \
  run_metadata.json \
  live.json \
  EQ5PS_report.txt \
  gpu_info.txt \
  cupy_gpu_info.txt \
  backend_sha256.txt \
  final_CN.dat \
  final_CBr.dat \
  NH3_CH3Br_QM_EMMA_D_EQ5PS.in \
  direct_extern_daemon_pbe0_svpd.py \
  terachem \
  README_pipeline.md

echo
echo "RESULT BUNDLE: $TARBALL"
echo "Raw trajectory retained at: $WORK/NH3_CH3Br_QM_EMMA_D_EQ5PS.nc"
echo "qm_emma Menshutkin EQ5PS: COMPLETED"
