#!/bin/bash
#SBATCH --job-name=emma_GH125_meta1
#SBATCH --partition=gpu
#SBATCH --nodelist=tryptophane
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=16G
#SBATCH --output=qm_emma_GH125_WTMETA150.%j.out
#SBATCH --error=qm_emma_GH125_WTMETA150.%j.err

# Intentionally NO #SBATCH --time directive.

set -eo pipefail
cd "$SLURM_SUBMIT_DIR"
ROOT="$PWD"; JOB="$SLURM_JOB_ID"; WORK="$ROOT/QM_EMMA_WTMETA150_${JOB}"; BRIDGE="$WORK/bridge"
mkdir -p "$WORK" "$BRIDGE"

set +u
source /software/amber22/amber.sh
VENV="${GPU4PYSCF_VENV:-$HOME/venvs/gpu4pyscf-cu12}"
source "$VENV/bin/activate"
set -u
export PATH=/software/PLUMED_2.8.0/bin:$ROOT:$PATH
export LD_LIBRARY_PATH=/software/PLUMED_2.8.0/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
export PLUMED_KERNEL=/software/PLUMED_2.8.0/lib/libplumedKernel.so

# tryptophane does not necessarily expose the OpenMPI runtime used to build PLUMED.
# Resolve libmpi.so.40 before Amber attempts to dlopen the PLUMED kernel.
resolve_plumed_runtime() {
  local missing mpi candidate root
  [[ -f "$PLUMED_KERNEL" ]] || { echo "ERROR: PLUMED kernel not found: $PLUMED_KERNEL"; return 1; }

  missing=$(ldd "$PLUMED_KERNEL" 2>/dev/null | awk '/not found/{print $1}' | tr '\n' ' ')
  if [[ -z "$missing" ]]; then
    echo "PLUMED runtime: all shared libraries already resolved"
    return 0
  fi
  echo "PLUMED runtime initially missing: $missing"

  # Explicit override if the cluster administrator/user knows the OpenMPI lib directory.
  if [[ -n "${PLUMED_MPI_LIBDIR:-}" && -d "${PLUMED_MPI_LIBDIR}" ]]; then
    export LD_LIBRARY_PATH="${PLUMED_MPI_LIBDIR}:${LD_LIBRARY_PATH:-}"
  fi

  # First ask the dynamic-linker cache.
  mpi=$(ldconfig -p 2>/dev/null | awk '/libmpi\.so\.40/{print $NF; exit}')

  # Then search the most likely software locations.  This is done once per job.
  if [[ -z "$mpi" ]]; then
    for root in "$AMBERHOME" /software /usr/local /usr/lib64 /usr/lib/x86_64-linux-gnu /opt; do
      [[ -d "$root" ]] || continue
      candidate=$(find "$root" -maxdepth 7 \( -type f -o -type l \) -name 'libmpi.so.40*' -print -quit 2>/dev/null || true)
      if [[ -n "$candidate" ]]; then mpi="$candidate"; break; fi
    done
  fi

  if [[ -n "$mpi" ]]; then
    export LD_LIBRARY_PATH="$(dirname "$mpi"):${LD_LIBRARY_PATH:-}"
    echo "PLUMED OpenMPI runtime found: $mpi"
  fi

  missing=$(ldd "$PLUMED_KERNEL" 2>/dev/null | awk '/not found/{print $1}' | tr '\n' ' ')
  if [[ -n "$missing" ]]; then
    echo "ERROR: PLUMED kernel still has unresolved libraries: $missing"
    echo "Run on tryptophane:  find /software /usr/local /opt -name 'libmpi.so.40*' 2>/dev/null"
    echo "If found, resubmit with: sbatch --export=ALL,PLUMED_MPI_LIBDIR=/path/to/mpi/lib run_qm_emma_GH125_WTMETA_PUCK_150PS_TRYPTOPHANE.sbatch"
    ldd "$PLUMED_KERNEL" || true
    return 1
  fi
  echo "PLUMED runtime: RESOLVED"
  ldd "$PLUMED_KERNEL" | grep -E 'libmpi|libplumed|not found' || true
}

resolve_plumed_runtime || exit 13

export CUDA_HOME=/usr/local/cuda-12.1
export PATH="$CUDA_HOME/bin:$PATH"
export LD_LIBRARY_PATH="$CUDA_HOME/lib64:${LD_LIBRARY_PATH:-}"
export OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 MKL_NUM_THREADS=4
PY="$VENV/bin/python"

[[ "$(hostname -s)" == tryptophane* ]] || { echo "ERROR: allocated node is $(hostname), expected tryptophane"; exit 10; }
[[ -x "$AMBERHOME/bin/sander" ]] || { echo 'ERROR: sander missing'; exit 11; }
chmod +x "$ROOT/terachem"
[[ "$(readlink -f "$(which terachem)")" == "$(readlink -f "$ROOT/terachem")" ]] || { echo 'ERROR: local terachem shim not first in PATH'; exit 12; }

# qm_emma DEFAULT D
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

cp "$ROOT/plumed_qm_emma_wtmeta_puck.dat" "$WORK/"
cd "$WORK"

# Record the actual allocated GPU, not just the node name.
{
  echo "hostname=$(hostname)"
  echo "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-unset}"
  nvidia-smi -L || true
  nvidia-smi --query-gpu=name,uuid,memory.total,driver_version --format=csv,noheader || true
} > gpu_info.txt
cat gpu_info.txt
"$PY" - <<'PY' > cupy_gpu_info.txt
import cupy as cp
p=cp.cuda.runtime.getDeviceProperties(0)
name=p['name'].decode() if isinstance(p['name'],bytes) else p['name']
print('CuPy visible device 0:',name)
print('compute capability:',p['major'],p['minor'])
print('totalGlobalMem:',p['totalGlobalMem'])
PY
cat cupy_gpu_info.txt
if grep -qi 'MIG' cupy_gpu_info.txt; then
  echo "WARNING: Slurm allocated a MIG partition, not the full H200 GPU."
  echo "This run is valid, but do not label it a full-H200 performance benchmark."
  echo "Inspect available GRES with: sinfo -N -n tryptophane -o '%N %G'"
fi

REQ="$BRIDGE/request.fifo"; DONE="$BRIDGE/done.fifo"; RESULT="$BRIDGE/result.fifo"
ERR="$BRIDGE/last_error.txt"; READY="$BRIDGE/ready.json"; METRICS="$WORK/engine_metrics.json"; LIVE="$WORK/live.json"; LOG="$WORK/daemon.log"
mkfifo "$REQ" "$DONE" "$RESULT"
export G4P_BRIDGE_REQ_FIFO="$REQ" G4P_BRIDGE_DONE_FIFO="$DONE" G4P_BRIDGE_RESULT_FIFO="$RESULT" G4P_BRIDGE_ERROR_FILE="$ERR"

DAEMON_PID=""
cleanup() {
  set +e
  if [[ -n "${DAEMON_PID:-}" ]] && kill -0 "$DAEMON_PID" 2>/dev/null; then
    printf '__STOP__\n' > "$REQ" 2>/dev/null || true
    for _ in $(seq 1 100); do kill -0 "$DAEMON_PID" 2>/dev/null || break; sleep 0.1; done
    kill "$DAEMON_PID" 2>/dev/null || true
    wait "$DAEMON_PID" 2>/dev/null || true
  fi
  rm -f "$REQ" "$DONE" "$RESULT"
}
trap cleanup EXIT

rm -f tc_job.inp tc_job.dat old.tc_job.inp old.tc_job.dat inpfile.xyz ptchrg.xyz startfile qmmm_region.pdb mdinfo \
      COLVAR_QM_EMMA_PUCK REACTION_QM_EMMA_WTMETA HILLS_QM_EMMA_PUCK

"$PY" -u "$ROOT/direct_extern_daemon.py" \
  --request-fifo "$REQ" --done-fifo "$DONE" --result-fifo "$RESULT" \
  --error-file "$ERR" --ready-file "$READY" --metrics "$METRICS" --live "$LIVE" > "$LOG" 2>&1 &
DAEMON_PID=$!; export G4P_BRIDGE_PID="$DAEMON_PID"
for _ in $(seq 1 1200); do
  [[ -f "$READY" ]] && break
  kill -0 "$DAEMON_PID" 2>/dev/null || { echo 'ERROR: qm_emma daemon died'; cat "$LOG"; exit 20; }
  sleep 0.1
done
[[ -f "$READY" ]] || { echo 'ERROR: qm_emma daemon not READY'; exit 21; }

cat <<EOT
================================================================================
 qm_emma | GH125 D | WT-MetaD PUCKERING | BLOCK 1/3 | job $JOB
================================================================================
 node: $(hostname)
 150000 steps x 1.0 fs = 150 ps
 starts from completed 10-ps qm_emma-D equilibration restart (coordinates + velocities)
 NPT 300 K / 1 bar; Langevin gamma=20 ps^-1; MC barostat every 25 steps
 no positional restraints; no SHAKE
 QM = :426-427; PBE/def2-SVP + DF; D = conv_tol 1e-9, grid level 2
 previous-DM reuse + cold fallback + persistent daemon/FIFO
 WT-MetaD: phi/theta | HEIGHT=0.50 kcal/mol | SIGMA=0.1,0.1 rad
           PACE=100 = 0.1 ps | BIASFACTOR=15.0 | TEMP=300 K
 expected hills in this block: 1500
================================================================================
EOT

START=$(date +%s.%N)
set +e
"$AMBERHOME/bin/sander" -O \
  -i "$ROOT/GH125_QM_EMMA_D_WTMETA_PUCK_150PS.in" \
  -o GH125_QM_EMMA_D_WTMETA_PUCK_150PS.out \
  -p "$ROOT/GH125_alpha_mannose_tip3p_oct.prmtop" \
  -c "$ROOT/GH125_QM_EMMA_D_EQ10PS_FINAL.rst7" \
  -r GH125_QM_EMMA_D_WTMETA_PUCK_150PS.rst7 \
  -x GH125_QM_EMMA_D_WTMETA_PUCK_150PS.nc \
  -inf GH125_QM_EMMA_D_WTMETA_PUCK_150PS.mdinfo
RC=$?
set -e
END=$(date +%s.%N)
WALL=$(awk -v a="$START" -v b="$END" 'BEGIN{printf "%.6f",b-a}')
cleanup; DAEMON_PID=""; trap - EXIT

GPU_NAME=$("$PY" - <<'PYGPU'
import cupy as cp
p=cp.cuda.runtime.getDeviceProperties(0); n=p['name']; print(n.decode() if isinstance(n,bytes) else n)
PYGPU
)
"$PY" - "$WORK/run_metadata.json" "$WALL" "$RC" "$GPU_NAME" "${CUDA_VISIBLE_DEVICES:-}" <<'PYMETA'
import json,sys
p,wall,rc,gpu,cuda=sys.argv[1:]
json.dump({'program':'qm_emma','configuration':'D','calculation':'GH125_WTMetaD_puckering_block1',
           'node':'tryptophane','conv_tol':1e-9,'grid_level':2,'wall_s':float(wall),'sander_rc':int(rc),
           'gpu':gpu,'cuda_visible_devices':cuda,'steps':150000,'dt_ps':0.001,'target_ps':150.0,
           'height_kcal_mol':0.50,'sigma_rad':[0.1,0.1],'pace_steps':100,'pace_ps':0.1,
           'biasfactor':15.0,'temperature_K':300.0},open(p,'w'),indent=2)
PYMETA

if [[ "$RC" -ne 0 ]]; then
  echo "ERROR: sander rc=$RC"
  tail -200 GH125_QM_EMMA_D_WTMETA_PUCK_150PS.out || true
  exit "$RC"
fi

# Reconstruct final 2D FES. Failure here does not invalidate the completed MD.
set +e
"$ROOT/reconstruct_fes.sh" HILLS_QM_EMMA_PUCK FES_QM_EMMA_PUCK.dat
FES_RC=$?
"$PY" "$ROOT/analyze_wtmeta.py" \
  --colvar COLVAR_QM_EMMA_PUCK --hills HILLS_QM_EMMA_PUCK \
  --amber-out GH125_QM_EMMA_D_WTMETA_PUCK_150PS.out --output WTMETA_summary.json \
  | tee WTMETA_report.txt
"$PY" "$ROOT/plot_wtmeta.py" --colvar COLVAR_QM_EMMA_PUCK --fes FES_QM_EMMA_PUCK.dat --prefix WTMETA_QM_EMMA
set -e

cp "$ROOT/GH125_QM_EMMA_D_WTMETA_PUCK_150PS.in" "$WORK/"
cp "$ROOT/plumed_qm_emma_wtmeta_puck.dat" "$WORK/plumed_input.dat"
cp "$ROOT/README.md" "$WORK/README_pipeline.md"

TARBALL="$ROOT/qm_emma_GH125_WTMETA_PUCK_150PS_D_TRYPTOPHANE_v1_results_${JOB}.tar.gz"
FILES=(
  GH125_QM_EMMA_D_WTMETA_PUCK_150PS.out GH125_QM_EMMA_D_WTMETA_PUCK_150PS.rst7 GH125_QM_EMMA_D_WTMETA_PUCK_150PS.mdinfo
  engine_metrics.json engine_metrics.csv daemon.log run_metadata.json live.json gpu_info.txt cupy_gpu_info.txt
  HILLS_QM_EMMA_PUCK COLVAR_QM_EMMA_PUCK REACTION_QM_EMMA_WTMETA
  WTMETA_summary.json WTMETA_report.txt
  GH125_QM_EMMA_D_WTMETA_PUCK_150PS.in plumed_input.dat README_pipeline.md
)
[[ -f FES_QM_EMMA_PUCK.dat ]] && FILES+=(FES_QM_EMMA_PUCK.dat)
[[ -f WTMETA_QM_EMMA_trajectory.png ]] && FILES+=(WTMETA_QM_EMMA_trajectory.png)
[[ -f WTMETA_QM_EMMA_FES.png ]] && FILES+=(WTMETA_QM_EMMA_FES.png)
if [[ "${INCLUDE_TRAJ:-0}" == 1 ]]; then
  tar -czf "$TARBALL" -C "$WORK" "${FILES[@]}" GH125_QM_EMMA_D_WTMETA_PUCK_150PS.nc
else
  tar -czf "$TARBALL" -C "$WORK" "${FILES[@]}"
fi

echo "FES reconstruction rc=$FES_RC"
echo "RESULT BUNDLE: $TARBALL"
echo "Raw trajectory retained at: $WORK/GH125_QM_EMMA_D_WTMETA_PUCK_150PS.nc"
echo "qm_emma GH125 WT-MetaD block 1/3: COMPLETED"
