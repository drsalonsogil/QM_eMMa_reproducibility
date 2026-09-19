#!/bin/bash
#SBATCH --job-name=emma_NH3Br_metaA3
#SBATCH --partition=gpu
#SBATCH --nodelist=methionine
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=32G
#SBATCH --output=qm_emma_NH3_CH3Br_WTMETA_A_50_75PS.%j.out
#SBATCH --error=qm_emma_NH3_CH3Br_WTMETA_A_50_75PS.%j.err

# Intentionally NO #SBATCH --time directive.

set -eo pipefail
cd "$SLURM_SUBMIT_DIR"

ROOT="$PWD"
JOB="$SLURM_JOB_ID"
WORK="$ROOT/QM_EMMA_NH3_CH3Br_WTMETA_A_50_75PS_${JOB}"
BRIDGE="$WORK/bridge"
mkdir -p "$WORK" "$BRIDGE"

MDIN="$ROOT/NH3_CH3Br_WTMETA_A_50_75PS.in"
START_RST="$ROOT/NH3_CH3Br_WTMETA_A_50PS_START.rst7"
PLUMED_SRC="$ROOT/plumed_NH3_CH3Br_wtmeta_restart.dat"
HILLS_SRC="$ROOT/HILLS_NH3_CH3Br"
OLD_COLVAR0="$ROOT/COLVAR_NH3_CH3Br_0_25PS"
OLD_COLVAR1="$ROOT/COLVAR_NH3_CH3Br_25_50PS"

OUT="NH3_CH3Br_WTMETA_A_50_75PS.out"
RST="NH3_CH3Br_WTMETA_A_75PS.rst7"
NC="NH3_CH3Br_WTMETA_A_50_75PS.nc"
MDINFO="NH3_CH3Br_WTMETA_A_50_75PS.mdinfo"
PLUMED_RUN="plumed_NH3_CH3Br_wtmeta_restart.dat"

# ---------------------------------------------------------------------------
# Resolve files that intentionally are not duplicated in the restart bundle.
# ---------------------------------------------------------------------------
find_first_file() {
  local p
  for p in "$@"; do
    if [[ -f "$p" ]]; then
      readlink -f "$p"
      return 0
    fi
  done
  return 1
}

TOP=$(find_first_file \
  "$ROOT/NH3_CH3Br_tip3p_14A.prmtop" \
  "$ROOT/../qmmm_equilibration/NH3_CH3Br_tip3p_14A.prmtop" \
  "$ROOT/../prep/NH3_CH3Br_tip3p_14A.prmtop" \
  "/home/santi/tests_QMMM/qm_emma/reaction/qmmm_equilibration/NH3_CH3Br_tip3p_14A.prmtop" \
  "/home/santi/tests_QMMM/qm_emma/reaction/prep/NH3_CH3Br_tip3p_14A.prmtop") || {
    echo "ERROR: could not locate NH3_CH3Br_tip3p_14A.prmtop"
    exit 14
  }

DAEMON_SRC=$(find_first_file \
  "$ROOT/direct_extern_daemon_pbe0_svpd.py" \
  "$ROOT/../wtmetaA/direct_extern_daemon_pbe0_svpd.py" \
  "/home/santi/tests_QMMM/qm_emma/reaction/wtmetaA/direct_extern_daemon_pbe0_svpd.py") || {
    echo "ERROR: could not locate direct_extern_daemon_pbe0_svpd.py"
    exit 15
  }

TERACHEM_SRC=$(find_first_file \
  "$ROOT/terachem" \
  "$ROOT/../wtmetaA/terachem" \
  "/home/santi/tests_QMMM/qm_emma/reaction/wtmetaA/terachem") || {
    echo "ERROR: could not locate the qm_emma terachem compatibility shim"
    exit 16
  }

# ---------------------------------------------------------------------------
# Software environment: same stack as the completed A block.
# ---------------------------------------------------------------------------
set +u
source /software/amber22/amber.sh
VENV="${GPU4PYSCF_VENV:-$HOME/venvs/gpu4pyscf-cu12}"
source "$VENV/bin/activate"
set -u

export CUDA_HOME=/usr/local/cuda-12.1
export PATH="$CUDA_HOME/bin:/software/PLUMED_2.8.0/bin:$WORK:$ROOT:$PATH"
export LD_LIBRARY_PATH="$CUDA_HOME/lib64:/software/PLUMED_2.8.0/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PLUMED_KERNEL=/software/PLUMED_2.8.0/lib/libplumedKernel.so
export OMP_NUM_THREADS=4
export OPENBLAS_NUM_THREADS=4
export MKL_NUM_THREADS=4
PY="$VENV/bin/python"

# The reaction daemon imports the validated persistent engine from this tree.
GHROOT="/home/santi/tests_QMMM/qm_emma/qm_emma_GH125_EQ10PS_D_TRYPTOPHANE_v2"
export PYTHONPATH="$GHROOT${PYTHONPATH:+:$PYTHONPATH}"

[[ "$(hostname -s)" == methionine* ]] || {
  echo "ERROR: allocated node is $(hostname), expected methionine"
  exit 10
}
[[ -x "$AMBERHOME/bin/sander" ]] || { echo "ERROR: sander missing"; exit 11; }
[[ -f "$PLUMED_KERNEL" ]] || { echo "ERROR: PLUMED kernel missing: $PLUMED_KERNEL"; exit 12; }
[[ -f "$MDIN" ]] || { echo "ERROR: AMBER input missing: $MDIN"; exit 17; }
[[ -f "$START_RST" ]] || { echo "ERROR: AMBER restart missing: $START_RST"; exit 18; }
[[ -f "$PLUMED_SRC" ]] || { echo "ERROR: PLUMED restart input missing: $PLUMED_SRC"; exit 19; }
[[ -f "$HILLS_SRC" ]] || { echo "ERROR: accumulated HILLS missing: $HILLS_SRC"; exit 20; }

# AMBER restart sanity checks.
grep -Eiq 'irest[[:space:]]*=[[:space:]]*1' "$MDIN" || { echo "ERROR: irest=1 missing"; exit 21; }
grep -Eiq 'ntx[[:space:]]*=[[:space:]]*5' "$MDIN" || { echo "ERROR: ntx=5 missing"; exit 21; }

# PLUMED restart syntax check. RESTART=YES MUST be inside the mtd: METAD block,
# and that block MUST terminate with the exact multiline close '... mtd:'.
"$PY" - "$PLUMED_SRC" <<'PYCHECK'
from pathlib import Path
import sys
p = Path(sys.argv[1])
lines = p.read_text().splitlines()
starts = [i for i,l in enumerate(lines) if l.strip().startswith('mtd:') and 'METAD' in l]
if len(starts) != 1:
    raise SystemExit("ERROR: expected exactly one 'mtd: METAD ...' block")
s = starts[0]
e = None
for i in range(s+1, len(lines)):
    if lines[i].strip() == '... mtd:':
        e = i
        break
if e is None:
    raise SystemExit("ERROR: METAD block does not terminate with exact line '... mtd:'")
block = [l.strip().upper().replace(' ', '') for l in lines[s:e+1]]
if 'RESTART=YES' not in block:
    raise SystemExit("ERROR: RESTART=YES is not inside the mtd: METAD block")
print("PLUMED restart syntax: OK")
print("  block start:", lines[s])
print("  contains   : RESTART=YES")
print("  block end  :", lines[e])
PYCHECK

# Block-3 protocol check: the A/D comparison requires identical biasing settings.
"$PY" - "$PLUMED_SRC" <<'PYPROTO'
from pathlib import Path
import sys, re
txt=Path(sys.argv[1]).read_text()
s=txt.index('mtd: METAD ...')
e=txt.index('... mtd:',s)
b=txt[s:e]
required={'HEIGHT':'1.00','SIGMA':'0.10','PACE':'150','BIASFACTOR':'25','TEMP':'300','RESTART':'YES'}
for key,val in required.items():
    m=re.search(r'(?m)^\s*'+re.escape(key)+r'\s*=\s*([^\s#]+)',b)
    if not m or m.group(1).upper()!=val.upper():
        raise SystemExit(f'ERROR: expected {key}={val} inside mtd block')
print('WT-MetaD block-3 protocol: OK (HEIGHT=1.00, SIGMA=0.10, PACE=150, BF=25, T=300, RESTART=YES)')
PYPROTO

# qm_emma configuration A: identical numerical settings to the completed block.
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

# Copy all mutable restart state into this job's private work directory.
cp "$PLUMED_SRC" "$WORK/$PLUMED_RUN"
cp "$HILLS_SRC" "$WORK/HILLS_NH3_CH3Br"
[[ -f "$OLD_COLVAR0" ]] && cp "$OLD_COLVAR0" "$WORK/COLVAR_NH3_CH3Br_0_25PS"
[[ -f "$OLD_COLVAR1" ]] && cp "$OLD_COLVAR1" "$WORK/COLVAR_NH3_CH3Br_25_50PS"
[[ -f "$ROOT/FES_NH3_CH3Br_0_50PS.dat" ]] && cp "$ROOT/FES_NH3_CH3Br_0_50PS.dat" "$WORK/FES_NH3_CH3Br_0_50PS.dat"
cp "$DAEMON_SRC" "$WORK/direct_extern_daemon_pbe0_svpd.py"
cp "$TERACHEM_SRC" "$WORK/terachem"
chmod +x "$WORK/terachem"

# The EXTERN interface invokes the historical executable name 'terachem'.
[[ "$(readlink -f "$(which terachem)")" == "$(readlink -f "$WORK/terachem")" ]] || {
  echo "ERROR: local qm_emma terachem shim is not first in PATH"
  exit 22
}

# Verify Python-side engine import before spending GPU time.
"$PY" - <<'PYTEST'
from persistent_engine_optimized import GPU4PySCFEngine
print("persistent_engine_optimized import: OK")
PYTEST

cd "$WORK"

# Record allocation and exact restart provenance.
{
  echo "hostname=$(hostname)"
  echo "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-unset}"
  nvidia-smi -L || true
  nvidia-smi --query-gpu=name,uuid,memory.total,driver_version --format=csv,noheader || true
} > gpu_info.txt
cat gpu_info.txt

"$PY" - <<'PY' > cupy_gpu_info.txt
import cupy as cp
p = cp.cuda.runtime.getDeviceProperties(0)
name = p['name'].decode() if isinstance(p['name'], bytes) else p['name']
print('CuPy visible device 0:', name)
print('compute capability:', p['major'], p['minor'])
print('totalGlobalMem:', p['totalGlobalMem'])
PY
cat cupy_gpu_info.txt

sha256sum "$START_RST" "$HILLS_SRC" "$MDIN" "$PLUMED_SRC" > restart_input_sha256.txt
OLD_HILLS_N=$(grep -vc '^#' HILLS_NH3_CH3Br || true)
OLD_HILLS_LAST=$(awk '!/^#/{t=$1} END{print t+0}' HILLS_NH3_CH3Br)

if [[ "$OLD_HILLS_N" -ne 332 ]]; then
  echo "ERROR: expected exactly 332 accumulated hills at 50 ps, found $OLD_HILLS_N"
  exit 25
fi
echo "Initial accumulated HILLS: $OLD_HILLS_N (expected 332)"
echo "Last pre-restart HILLS time: $OLD_HILLS_LAST ps"
echo "Expected new HILLS in 25 ps: 166"

# ---------------------------------------------------------------------------
# Persistent qm_emma FIFO bridge.
# ---------------------------------------------------------------------------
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

rm -f tc_job.inp tc_job.dat old.tc_job.inp old.tc_job.dat \
      inpfile.xyz ptchrg.xyz startfile qmmm_region.pdb mdinfo \
      COLVAR_NH3_CH3Br_50_75PS

"$PY" -u "$WORK/direct_extern_daemon_pbe0_svpd.py" \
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
    echo "ERROR: qm_emma daemon died before READY"
    cat "$LOG"
    exit 23
  }
  sleep 0.1
done
[[ -f "$READY" ]] || { echo "ERROR: qm_emma daemon not READY"; exit 24; }

cat <<EOT
================================================================================
 qm_emma | NH3 + CH3Br | configuration A | WT-MetaD | RESTART block 3
================================================================================
 node: $(hostname)
 method: PBE0/def2-SVPD + density fitting
 qm_emma A: conv_tol=1e-10, grid level=3, previous-density reuse
 QM region: :1-2 = CH3Br + NH3 (9 atoms), charge 0, singlet
 25000 steps x 1.0 fs = 25 ps additional WT-MetaD sampling
 cumulative WT-MetaD target: 50 -> 75 ps
 AMBER restart clock carried by rst7: expected 275 -> 300 ps
 restart file: $(basename "$START_RST")
 accumulated HILLS at start: $OLD_HILLS_N
 PLUMED METAD restart: RESTART=YES inside mtd: block
 WT-MetaD: xi=d(C-Br)-d(C-N), SIGMA=0.10 A, HEIGHT=1.00 kcal/mol
           (nominal HEIGHT doubled at cumulative 50 ps; prior history used 0.50)
           PACE=150 steps, BIASFACTOR=25, TEMP=300 K
================================================================================
EOT

START=$(date +%s.%N)
set +e
"$AMBERHOME/bin/sander" -O \
  -i "$MDIN" \
  -o "$OUT" \
  -p "$TOP" \
  -c "$START_RST" \
  -r "$RST" \
  -x "$NC" \
  -inf "$MDINFO"
RC=$?
set -e
END=$(date +%s.%N)
WALL=$(awk -v a="$START" -v b="$END" 'BEGIN{printf "%.6f",b-a}')

cleanup
DAEMON_PID=""
trap - EXIT

GPU_NAME=$("$PY" - <<'PYGPU'
import cupy as cp
p=cp.cuda.runtime.getDeviceProperties(0)
n=p['name']
print(n.decode() if isinstance(n,bytes) else n)
PYGPU
)

NEW_HILLS_N=$(grep -vc '^#' HILLS_NH3_CH3Br || true)
ADDED_HILLS=$((NEW_HILLS_N - OLD_HILLS_N))

"$PY" - "$WORK/run_metadata.json" "$WALL" "$RC" "$GPU_NAME" "${CUDA_VISIBLE_DEVICES:-}" "$OLD_HILLS_N" "$NEW_HILLS_N" <<'PYMETA'
import json, sys
p, wall, rc, gpu, cuda, oldn, newn = sys.argv[1:]
json.dump({
    'program':'qm_emma',
    'system':'NH3+CH3Br explicit TIP3P',
    'configuration':'A',
    'method':'PBE0/def2-SVPD',
    'calculation':'WTMetaD_restart_block3_50_75ps',
    'node':'methionine',
    'conv_tol':1e-10,
    'grid_level':3,
    'use_df':True,
    'dm_predictor':'previous',
    'wall_s':float(wall),
    'sander_rc':int(rc),
    'gpu':gpu,
    'cuda_visible_devices':cuda,
    'steps':25000,
    'dt_ps':0.001,
    'block_start_ps':50.0,
    'block_target_ps':25.0,
    'cumulative_target_ps':75.0,
    'cv':'d(C-Br)-d(C-N)',
    'sigma_A':0.10,
    'height_kcal_mol':1.00,
    'previous_height_kcal_mol':0.50,
    'height_change_at_cumulative_ps':50.0,
    'height_schedule':'0-50 ps: 0.50 kcal/mol; 50-75 ps: 1.00 kcal/mol',
    'pace_steps':150,
    'biasfactor':25.0,
    'temperature_K':300.0,
    'plumed_metad_restart':True,
    'hills_before':int(oldn),
    'hills_after':int(newn),
    'hills_added':int(newn)-int(oldn)
}, open(p,'w'), indent=2)
PYMETA

if [[ "$RC" -ne 0 ]]; then
  echo "ERROR: sander rc=$RC"
  tail -200 "$OUT" || true
  exit "$RC"
fi

# Sanity check: 25,000 steps with PACE=150 should add 166 hills.
echo "HILLS before: $OLD_HILLS_N"
echo "HILLS after : $NEW_HILLS_N"
echo "HILLS added : $ADDED_HILLS (expected 166)"
if [[ "$ADDED_HILLS" -ne 166 ]]; then
  echo "WARNING: unexpected number of newly deposited hills. Inspect PLUMED output/HILLS."
fi

tail -10 HILLS_NH3_CH3Br || true

# Reconstruct the 1D FES from the FULL accumulated HILLS history.
set +e
plumed sum_hills --hills HILLS_NH3_CH3Br --outfile FES_NH3_CH3Br_0_75PS.dat \
  > reconstruct_fes_0_75PS.log 2>&1
FES_RC=$?
set -e

cp "$MDIN" "$WORK/NH3_CH3Br_WTMETA_A_50_75PS.in"
cp "$WORK/$PLUMED_RUN" "$WORK/plumed_input.dat"

# Preserve result archive. NetCDF is included by default for TS-region analysis; use INCLUDE_TRAJ=0 to omit it.
TARBALL="$ROOT/qm_emma_NH3_CH3Br_WTMETA_A_50_75PS_results_${JOB}.tar.gz"
FILES=(
  "$OUT"
  "$RST"
  "$MDINFO"
  engine_metrics.json
  daemon.log
  run_metadata.json
  live.json
  gpu_info.txt
  cupy_gpu_info.txt
  restart_input_sha256.txt
  HILLS_NH3_CH3Br
  COLVAR_NH3_CH3Br_50_75PS
  NH3_CH3Br_WTMETA_A_50_75PS.in
  plumed_input.dat
  reconstruct_fes_0_75PS.log
)
[[ -f COLVAR_NH3_CH3Br_0_25PS ]] && FILES+=(COLVAR_NH3_CH3Br_0_25PS)
[[ -f COLVAR_NH3_CH3Br_25_50PS ]] && FILES+=(COLVAR_NH3_CH3Br_25_50PS)
[[ -f FES_NH3_CH3Br_0_50PS.dat ]] && FILES+=(FES_NH3_CH3Br_0_50PS.dat)
[[ -f FES_NH3_CH3Br_0_75PS.dat ]] && FILES+=(FES_NH3_CH3Br_0_75PS.dat)
[[ -f engine_metrics.csv ]] && FILES+=(engine_metrics.csv)
[[ -f engine_metrics_checkpoint.json ]] && FILES+=(engine_metrics_checkpoint.json)
[[ -f engine_metrics_checkpoint.csv ]] && FILES+=(engine_metrics_checkpoint.csv)

if [[ "${INCLUDE_TRAJ:-1}" == 1 ]]; then
  tar -czf "$TARBALL" -C "$WORK" "${FILES[@]}" "$NC"
else
  tar -czf "$TARBALL" -C "$WORK" "${FILES[@]}"
fi

echo "FES reconstruction rc=$FES_RC"
echo "RESULT BUNDLE: $TARBALL"
echo "Raw trajectory retained at: $WORK/$NC"
echo "Final restart: $WORK/$RST"
echo "Accumulated HILLS: $WORK/HILLS_NH3_CH3Br"
echo "qm_emma NH3+CH3Br WT-MetaD restart block 3 (50 -> 75 ps): COMPLETED"
