#!/bin/bash
#SBATCH --job-name=emma_Menshutkin_D_75_100
#SBATCH --partition=gpu
#SBATCH --nodelist=methionine
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=16G
#SBATCH --output=qm_emma_NH3_CH3Br_WTMETA_D_75_100PS.%j.out
#SBATCH --error=qm_emma_NH3_CH3Br_WTMETA_D_75_100PS.%j.err

# Intentionally NO #SBATCH --time directive.

set -eo pipefail
cd "$SLURM_SUBMIT_DIR"

ROOT="$PWD"
JOB="$SLURM_JOB_ID"
WORK="$ROOT/QM_EMMA_WTMETA_D_75_100PS_${JOB}"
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

resolve_plumed_runtime() {
  local missing mpi candidate searchroot
  [[ -f "$PLUMED_KERNEL" ]] || {
    echo "ERROR: PLUMED kernel not found: $PLUMED_KERNEL"
    return 1
  }

  missing=$(ldd "$PLUMED_KERNEL" 2>/dev/null | awk '/not found/{print $1}' | tr '\n' ' ')
  if [[ -z "$missing" ]]; then
    echo "PLUMED runtime: all shared libraries already resolved"
    return 0
  fi

  echo "PLUMED runtime initially missing: $missing"

  if [[ -n "${PLUMED_MPI_LIBDIR:-}" && -d "${PLUMED_MPI_LIBDIR}" ]]; then
    export LD_LIBRARY_PATH="${PLUMED_MPI_LIBDIR}:${LD_LIBRARY_PATH:-}"
  fi

  mpi=$(ldconfig -p 2>/dev/null | awk '/libmpi\.so\.40/{print $NF; exit}')
  if [[ -z "$mpi" ]]; then
    for searchroot in "$AMBERHOME" /software /usr/local /usr/lib64 /usr/lib/x86_64-linux-gnu /opt; do
      [[ -d "$searchroot" ]] || continue
      candidate=$(find "$searchroot" -maxdepth 7 \( -type f -o -type l \) \
                  -name 'libmpi.so.40*' -print -quit 2>/dev/null || true)
      if [[ -n "$candidate" ]]; then
        mpi="$candidate"
        break
      fi
    done
  fi

  if [[ -n "$mpi" ]]; then
    export LD_LIBRARY_PATH="$(dirname "$mpi"):${LD_LIBRARY_PATH:-}"
    echo "PLUMED OpenMPI runtime found: $mpi"
  fi

  missing=$(ldd "$PLUMED_KERNEL" 2>/dev/null | awk '/not found/{print $1}' | tr '\n' ' ')
  if [[ -n "$missing" ]]; then
    echo "ERROR: PLUMED kernel still has unresolved libraries: $missing"
    ldd "$PLUMED_KERNEL" || true
    return 1
  fi

  echo "PLUMED runtime: RESOLVED"
}
resolve_plumed_runtime || exit 13

export CUDA_HOME=/usr/local/cuda-12.1
export PATH="$CUDA_HOME/bin:$PATH"
export LD_LIBRARY_PATH="$CUDA_HOME/lib64:${LD_LIBRARY_PATH:-}"
export OMP_NUM_THREADS=4
export OPENBLAS_NUM_THREADS=4
export MKL_NUM_THREADS=4
PY="$VENV/bin/python"

# Validated shared QM_eMMa engine.
GHROOT="${QMEMMA_ENGINE_ROOT:-/home/santi/tests_QMMM/qm_emma/qm_emma_GH125_EQ10PS_D_TRYPTOPHANE_v2}"
export PYTHONPATH="$GHROOT${PYTHONPATH:+:$PYTHONPATH}"

[[ "$(hostname -s)" == methionine* ]] || {
  echo "ERROR: allocated node is $(hostname), expected methionine"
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
START="$ROOT/NH3_CH3Br_WTMETA_D_75PS_START.rst7"
MDIN="$ROOT/NH3_CH3Br_WTMETA_D_75_100PS.in"
PLUMED_SRC="$ROOT/plumed_NH3_CH3Br_wtmeta_restart.dat"
HILLS_SRC="$ROOT/HILLS_NH3_CH3Br"
DAEMON="$ROOT/direct_extern_daemon_pbe0_svpd.py"
SHIM="$ROOT/terachem"

# Locate the existing topology if it is not already in this folder.
if [[ ! -f "$TOP" ]]; then
  for cand in \
    "$ROOT/../qmmm_equilibration/NH3_CH3Br_tip3p_14A.prmtop" \
    "$ROOT/../prep/NH3_CH3Br_tip3p_14A.prmtop" \
    "/home/santi/tests_QMMM/qm_emma/reaction/qmmm_equilibration/NH3_CH3Br_tip3p_14A.prmtop" \
    "/home/santi/tests_QMMM/qm_emma/reaction/prep/NH3_CH3Br_tip3p_14A.prmtop"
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

# The uploaded 0-75 ps accumulated HILLS must contain 498 deposited hills.
HILLS_BEFORE=$(awk '!/^#/ && NF {n++} END{print n+0}' "$HILLS_SRC")
if [[ "$HILLS_BEFORE" -ne 498 ]]; then
  echo "ERROR: expected 498 accumulated hills before the 75-100 ps block, found $HILLS_BEFORE"
  exit 16
fi
echo "Accumulated HILLS before restart: $HILLS_BEFORE"

chmod +x "$SHIM"
[[ "$(readlink -f "$(which terachem)")" == "$(readlink -f "$SHIM")" ]] || {
  echo "ERROR: local terachem shim not first in PATH"
  echo "which terachem: $(which terachem || true)"
  exit 12
}

echo "Testing QM_eMMa Python imports..."
"$PY" - <<'PYTEST'
import sys
from persistent_engine_optimized import GPU4PySCFEngine
print("persistent_engine_optimized import: OK")
print("module:", sys.modules["persistent_engine_optimized"].__file__)
PYTEST

# QM_eMMa production configuration D: unchanged from previous blocks.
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

# Copy continuation state and PLUMED input into the new work directory.
cp "$HILLS_SRC" "$WORK/HILLS_NH3_CH3Br"
cp "$PLUMED_SRC" "$WORK/plumed_NH3_CH3Br_wtmeta_restart.dat"

# Preserve earlier COLVAR/FES history in this work directory when provided.
for f in \
  COLVAR_NH3_CH3Br_0_25PS \
  COLVAR_NH3_CH3Br_25_50PS \
  COLVAR_NH3_CH3Br_50_75PS \
  FES_NH3_CH3Br_0_75PS.dat
do
  [[ -f "$ROOT/$f" ]] && cp "$ROOT/$f" "$WORK/$f"
done

{
  echo "hostname=$(hostname)"
  echo "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-unset}"
  nvidia-smi -L || true
  nvidia-smi --query-gpu=name,uuid,memory.total,driver_version --format=csv,noheader || true
} > "$WORK/gpu_info.txt"
cat "$WORK/gpu_info.txt"

"$PY" - <<'PYGPU' > "$WORK/cupy_gpu_info.txt"
import cupy as cp
p=cp.cuda.runtime.getDeviceProperties(0)
name=p['name'].decode() if isinstance(p['name'],bytes) else p['name']
print('CuPy visible device 0:',name)
print('compute capability:',p['major'],p['minor'])
print('totalGlobalMem:',p['totalGlobalMem'])
PYGPU
cat "$WORK/cupy_gpu_info.txt"

sha256sum "$START" "$HILLS_SRC" "$MDIN" "$PLUMED_SRC" "$DAEMON" "$SHIM" \
  > "$WORK/restart_input_sha256.txt"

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
      inpfile.xyz ptchrg.xyz startfile qmmm_region.pdb mdinfo \
      COLVAR_NH3_CH3Br_75_100PS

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
    echo "ERROR: QM_eMMa daemon died"
    cat "$LOG"
    exit 20
  }
  sleep 0.1
done
[[ -f "$READY" ]] || {
  echo "ERROR: QM_eMMa daemon did not become READY"
  exit 21
}

cat <<EOT
================================================================================
 qm_emma | NH3 + CH3Br | WT-MetaD restart 75 -> 100 ps | D | job $JOB
================================================================================
 node: $(hostname)
 starting state: completed 75 ps restart + accumulated 498-hill history
 25000 steps x 1 fs = 25 ps additional sampling
 NVT 300 K; Langevin gamma=5 ps^-1; ig=24680
 no SHAKE; no positional restraints
 QM=:1-2, 9 atoms; q=0; singlet
 PBE0/def2-SVPD + DF
 D: conv_tol=1e-9; grid=2; previous-DM reuse; max_cycle=100
 xi=d(C-Br)-d(C-N); C=1 Br=2 N=6
 SIGMA=0.10 A; HEIGHT=1.00 kcal/mol; PACE=150 fs
 BIASFACTOR=25; TEMP=300 K
 METAD RESTART=YES
 walls unchanged: C-N <=4.0 A; C-Br <=5.0 A
 expected added hills: 166; expected accumulated total: 664
================================================================================
EOT

START_WALL=$(date +%s.%N)
set +e
"$AMBERHOME/bin/sander" -O \
  -i "$MDIN" \
  -o "NH3_CH3Br_WTMETA_D_75_100PS.out" \
  -p "$TOP" \
  -c "$START" \
  -r "NH3_CH3Br_WTMETA_D_100PS.rst7" \
  -x "NH3_CH3Br_WTMETA_D_75_100PS.nc" \
  -inf "NH3_CH3Br_WTMETA_D_75_100PS.mdinfo"
RC=$?
set -e
END_WALL=$(date +%s.%N)
WALL=$(awk -v a="$START_WALL" -v b="$END_WALL" 'BEGIN{printf "%.6f",b-a}')

cleanup
DAEMON_PID=""
trap - EXIT

HILLS_AFTER=$(awk '!/^#/ && NF {n++} END{print n+0}' HILLS_NH3_CH3Br)
HILLS_ADDED=$((HILLS_AFTER-HILLS_BEFORE))

GPU_NAME=$("$PY" - <<'PYGPU2'
import cupy as cp
p=cp.cuda.runtime.getDeviceProperties(0)
n=p['name']; print(n.decode() if isinstance(n,bytes) else n)
PYGPU2
)

"$PY" - "$WORK/run_metadata.json" "$WALL" "$RC" "$GPU_NAME" \
  "${CUDA_VISIBLE_DEVICES:-}" "$HILLS_BEFORE" "$HILLS_AFTER" "$HILLS_ADDED" <<'PYMETA'
import json,sys
p,wall,rc,gpu,cuda,hb,ha,hadd=sys.argv[1:]
json.dump({
  "program":"qm_emma",
  "system":"NH3+CH3Br explicit TIP3P",
  "configuration":"D",
  "method":"PBE0/def2-SVPD",
  "calculation":"WTMetaD_restart_block4_75_100ps",
  "node":"methionine",
  "conv_tol":1e-9,
  "grid_level":2,
  "use_df":True,
  "dm_predictor":"previous",
  "wall_s":float(wall),
  "sander_rc":int(rc),
  "gpu":gpu,
  "cuda_visible_devices":cuda,
  "steps":25000,
  "dt_ps":0.001,
  "block_start_ps":75.0,
  "block_target_ps":25.0,
  "cumulative_target_ps":100.0,
  "cv":"d(C-Br)-d(C-N)",
  "sigma_A":0.10,
  "height_kcal_mol":1.00,
  "height_schedule":"0-50 ps: 0.50 kcal/mol; 50-100 ps: 1.00 kcal/mol",
  "pace_steps":150,
  "biasfactor":25.0,
  "temperature_K":300.0,
  "langevin_seed":24680,
  "plumed_metad_restart":True,
  "hills_before":int(hb),
  "hills_after":int(ha),
  "hills_added":int(hadd)
},open(p,"w"),indent=2)
PYMETA

if [[ "$RC" -ne 0 ]]; then
  echo "ERROR: sander rc=$RC"
  tail -200 "NH3_CH3Br_WTMETA_D_75_100PS.out" || true
  [[ -f "$ERR" ]] && { echo "Bridge error:"; cat "$ERR"; }
  exit "$RC"
fi

if [[ "$HILLS_AFTER" -ne 664 ]]; then
  echo "WARNING: completed job but accumulated HILLS count is $HILLS_AFTER; expected 664"
else
  echo "HILLS continuity check: OK (498 -> 664)"
fi

set +e
"$ROOT/reconstruct_fes_0_100PS.sh" \
  HILLS_NH3_CH3Br FES_NH3_CH3Br_0_100PS.dat \
  > reconstruct_fes_0_100PS.log 2>&1
FES_RC=$?
set -e

cp "$MDIN" "$WORK/"
cp "$PLUMED_SRC" "$WORK/plumed_input.dat"
cp "$ROOT/README.md" "$WORK/README_pipeline.md"

TARBALL="$ROOT/qm_emma_NH3_CH3Br_WTMETA_D_75_100PS_results_${JOB}.tar.gz"
FILES=(
  "NH3_CH3Br_WTMETA_D_75_100PS.out"
  "NH3_CH3Br_WTMETA_D_100PS.rst7"
  "NH3_CH3Br_WTMETA_D_75_100PS.mdinfo"
  engine_metrics.json
  engine_metrics.csv
  engine_metrics_checkpoint.json
  engine_metrics_checkpoint.csv
  daemon.log
  run_metadata.json
  live.json
  gpu_info.txt
  cupy_gpu_info.txt
  restart_input_sha256.txt
  HILLS_NH3_CH3Br
  COLVAR_NH3_CH3Br_75_100PS
  COLVAR_NH3_CH3Br_0_25PS
  COLVAR_NH3_CH3Br_25_50PS
  COLVAR_NH3_CH3Br_50_75PS
  FES_NH3_CH3Br_0_75PS.dat
  FES_NH3_CH3Br_0_100PS.dat
  "NH3_CH3Br_WTMETA_D_75_100PS.in"
  plumed_input.dat
  README_pipeline.md
  reconstruct_fes_0_100PS.log
  "NH3_CH3Br_WTMETA_D_75_100PS.nc"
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
echo "Final restart: $WORK/NH3_CH3Br_WTMETA_D_100PS.rst7"
echo "Raw trajectory: $WORK/NH3_CH3Br_WTMETA_D_75_100PS.nc"
echo "qm_emma NH3+CH3Br WT-MetaD D 75-100 ps: COMPLETED"
