#!/usr/bin/env bash
# Called only by submit_gpu.slurm. Never run QM/MM in an interactive/login shell.
set -euo pipefail
[[ -n "${SLURM_JOB_ID:-}" ]] || { echo 'Use sbatch submit_gpu.slurm. Direct simulation is disabled.' >&2;exit 71; }
[[ $# -ge 4 && $# -le 5 ]] || { echo 'Usage: run_qmmm.sh LABEL CONFIG input.in start.rst7 [plumed.dat]' >&2;exit 2; }
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LABEL="$1";CONFIG="$2";INPUT="$3";START="$4";PLUMED_IN="${5:-}"
[[ "$LABEL" =~ ^[a-zA-Z0-9_-]+$ ]] || { echo 'Unsafe job label' >&2;exit 2; }
resolve(){ case "$1" in /*) printf '%s' "$1";; *) printf '%s/%s' "$ROOT" "$1";; esac; }
[[ -s "$(resolve "$INPUT")" && -s "$(resolve "$START")" && -s "$ROOT/validation_quick_droplet_408/system.prmtop" ]] || { echo 'Missing input, restart or aa.prmtop' >&2;exit 3; }
[[ -s "$ROOT/classical/box_validated.ok" ]] || { echo 'Large-box NPT restart not yet validated; run classical preparation first' >&2;exit 3; }
grep -Eiq "\bntb[[:space:]]*=[[:space:]]*0([,[:space:]]|$)" "$(resolve "$INPUT")" || { echo "Droplet input must specify ntb=0" >&2; exit 7; }

RUN="$ROOT/runs/${LABEL}_${CONFIG}"
[[ ! -e "$RUN" ]] || { echo "Run directory exists: $RUN -- refusing overwrite" >&2;exit 4; }
mkdir -p "$RUN";cd "$RUN"
cp "$(resolve "$INPUT")" qmmm.in
cp "$(resolve "$START")" start.rst7
ln -s "$ROOT/validation_quick_droplet_408/system.prmtop" system.prmtop
if [[ -n "$PLUMED_IN" ]]; then
  [[ -s "$(resolve "$PLUMED_IN")" ]] || { echo 'Missing PLUMED file' >&2;exit 5; }
  cp "$(resolve "$PLUMED_IN")" plumed.dat
  grep -Eiq 'plumed[[:space:]]*=[[:space:]]*1' qmmm.in || { echo 'Need plumed=1 for PLUMED job' >&2;exit 5; }
  if [[ -n "${PREVIOUS_HILLS:-}" ]]; then
    [[ -s "$(resolve "$PREVIOUS_HILLS")" ]] || { echo 'Continuation HILLS missing' >&2;exit 5; }
    cp "$(resolve "$PREVIOUS_HILLS")" HILLS
    # Global RESTART action (ensures appended HILLS rather than resetting the bias).
    if grep -Eq '^[[:space:]]*UNITS[[:space:]]' plumed.dat; then
      sed -i '/^[[:space:]]*UNITS[[:space:]]/a RESTART' plumed.dat
    else
      sed -i '1i RESTART' plumed.dat
    fi
    printf 'previous_hills=%s\n' "$PREVIOUS_HILLS" > previous_hills_source.txt
  fi
elif grep -Eiq 'plumed[[:space:]]*=[[:space:]]*1' qmmm.in; then
  echo 'plumed=1 but PLUMED_IN missing' >&2; exit 5
fi
if [[ -n "${IG_SEED:-}" ]]; then
  export QME_SEED="$IG_SEED"
  python3 - <<'PY'
import re,os
p='qmmm.in';s=open(p).read();new,n=re.subn(r'\big\s*=\s*[-+]?\d+', 'ig='+os.environ['QME_SEED'],s,count=1,flags=re.I)
assert n==1,'Could not substitute random seed in AMBER input'
open(p,'w').write(new)
PY
fi
if [[ "$INPUT" == *03_nve_mech.in && "${MECHANICAL_EMBEDDING_VALIDATED:-NO}" != YES ]]; then
  echo 'NVE MECHANICAL embedding requires verified qmmm_int=5 and MECHANICAL_EMBEDDING_VALIDATED=YES' >&2
  exit 7
fi
source "$ROOT/scripts/runtime_qmemma.sh"
qme_setup "$ROOT" yes
qme_set_protocol "$CONFIG"
{
  printf 'hostname=%s\njob=%s\nmodel=ACE-ALA-NME\nconfig=%s\n' "$(hostname -s)" "$SLURM_JOB_ID" "$CONFIG"
  printf 'input=%s\nstart=%s\n' "$INPUT" "$START"
  printf 'gpu_alloc=%s\n' "${CUDA_VISIBLE_DEVICES:-unknown}"
  printf 'qm_emma_source=%s\n' "$QMEMMA"
  git -C "$QMEMMA" rev-parse HEAD 2>/dev/null || true
  nvidia-smi -L || true
} > run_metadata.txt
"$QM_EMMA_VENV/bin/python" -m pip freeze > python_packages.txt 2>/dev/null || true
qme_start_daemon "$PWD"
start_ns="$(date +%s%N)"
set +e
sander -O -i qmmm.in -o qmmm.out -p system.prmtop -c start.rst7 -r end.rst7 \
  -x trajectory.nc -inf qmmm.mdinfo
rc=$?
set -e
end_ns="$(date +%s%N)"
qme_stop_daemon
if (( rc != 0 )); then
  echo "SANDER failed rc=$rc" >&2
  tail -100 qmmm.out >&2 || true
  tail -100 .qm_emma/daemon.log >&2 || true
  [[ ! -f .qm_emma/error.log ]] || tail -100 .qm_emma/error.log >&2
  exit "$rc"
fi
[[ -s end.rst7 ]] || { echo 'Missing end.rst7' >&2;exit 15; }
python3 - "$start_ns" "$end_ns" <<'PY'
import sys,re,json
elapsed=(int(sys.argv[2])-int(sys.argv[1]))/1e9
inp=open('qmmm.in').read()
def p(k):
 m=re.search(r'\b'+k+r'\s*=\s*([0-9.eE+\-]+)',inp,re.I)
 return float(m.group(1)) if m else None
n=p('nstlim');dt=p('dt')
d={'sander_wall_s':elapsed,'expected_steps':n,'expected_ps':n*dt if n and dt else None,'expected_ps_per_day':n*dt*86400/elapsed if n and dt and elapsed>0 else None,'needs_completed_step_check':True}
open('walltime.json','w').write(json.dumps(d,indent=2)+'\n')
print(d)
PY
echo "Finished $LABEL $CONFIG in $RUN"
