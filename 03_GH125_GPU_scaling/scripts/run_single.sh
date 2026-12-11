#!/usr/bin/env bash
# ONLY invoked inside a Slurm GPU job by submit_scaling.slurm.
set -euo pipefail
[[ -n "${SLURM_JOB_ID:-}" ]] || { echo 'Do not run MD from the login shell; use sbatch.' >&2;exit 71; }
[[ $# == 2 ]] || { echo 'Usage: run_single.sh MODEL smoke|benchmark_1ps' >&2;exit 2; }
MODEL="$1";MODE="$2"
[[ "$MODEL" =~ ^[A-Za-z0-9_-]+$ && ( "$MODE" == smoke || "$MODE" == benchmark_1ps ) ]] || exit 2
ROOT="$(cd "$(dirname "$0")/.." && pwd)";REGION="$ROOT/regions/$MODEL"
[[ -s "$REGION/region.json" && -s "$REGION/$MODE.in" && -s "$REGION/APPROVED_REGION.txt" ]] || { echo "Region $MODEL missing or not approved" >&2;exit 3; }
[[ -s "$ROOT/inputs/gh125.prmtop" && -s "$ROOT/inputs/gh125_start.rst7" ]] || { echo 'Import GH125 topology and restart first' >&2;exit 3; }
python3 - "$REGION/region.json" "$REGION/APPROVED_REGION.txt" "$ROOT/inputs/gh125.prmtop" "$ROOT/inputs/gh125_start.rst7" <<'PY'
import sys,hashlib,json
manifest,approval,top,rst=sys.argv[1:]
d=json.load(open(manifest));entries=dict(line.strip().split('=',1) for line in open(approval) if '=' in line)
assert hashlib.sha256(open(manifest,'rb').read()).hexdigest()==entries.get('manifest_sha256'),'Region approval invalidated after edit'
for file,key in ((top,'topology_sha256'),(rst,'restart_sha256')):
 assert hashlib.sha256(open(file,'rb').read()).hexdigest()==d[key],f'Changed source data: {file}'
PY
HOST="$(hostname -s)"
if [[ "$HOST" != methionine && "${ALLOW_H200:-NO}" != YES ]];then echo 'H200 job requires ALLOW_H200=YES' >&2;exit 3;fi
OUT="$ROOT/runs/$HOST/$MODEL/$MODE"
[[ ! -e "$OUT" ]] || { echo "Output directory exists: $OUT, refusing overwrite" >&2;exit 4; }
mkdir -p "$OUT";cd "$OUT"
cp "$REGION/$MODE.in" qmmm.in
cp "$REGION/region.json" region.json
ln -s "$ROOT/inputs/gh125.prmtop" gh125.prmtop
cp "$ROOT/inputs/gh125_start.rst7" start.rst7
source "$ROOT/scripts/runtime_qmemma.sh"
qme_setup "$ROOT" yes
qme_set_protocol D
"$QM_EMMA_VENV/bin/python" - <<'PY'
import os,subprocess,time,json
obj={'time_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'node':subprocess.getoutput('hostname -f'),
     'job_id':os.environ['SLURM_JOB_ID'],'visible_gpus':os.getenv('CUDA_VISIBLE_DEVICES'),
     'gpu_list':subprocess.getoutput('nvidia-smi -L'),
     'gpu_details':subprocess.getoutput('nvidia-smi --query-gpu=name,uuid,memory.total,driver_version --format=csv,noheader'),
     'amber_path':subprocess.getoutput('which sander'),
     'qm_emma_path':os.environ['QMEMMA'],
     'qm_emma_commit':subprocess.getoutput('git -C '+os.environ['QMEMMA']+' rev-parse HEAD 2>/dev/null'),
     'settings':{key:os.getenv(key) for key in ('QM_EMMA_CONV_TOL','QM_EMMA_GRID_LEVEL','QM_EMMA_MAX_CYCLE','QM_EMMA_USE_DF','QM_EMMA_DM_PREDICTOR','QM_EMMA_SYNC_TIMING')}}
open('run_metadata.json','w').write(json.dumps(obj,indent=2)+'\n')
PY
"$QM_EMMA_VENV/bin/python" -m pip freeze > python_packages.txt 2>/dev/null || true
nvidia-smi -q > nvidia_smi_full.txt 2>/dev/null || true
qme_start_daemon "$PWD"
START="$(date +%s%N)"
set +e
sander -O -i qmmm.in -o qmmm.out -p gh125.prmtop -c start.rst7 -r end.rst7 -x trajectory.nc -inf qmmm.mdinfo
RC=$?
set -e
END="$(date +%s%N)"
qme_stop_daemon
if (( RC != 0 ));then
  echo "ERROR: SANDER rc=$RC" >&2
  tail -100 qmmm.out >&2 || true
  tail -100 .qm_emma/daemon.log >&2 || true
  [[ ! -f .qm_emma/error.log ]] || tail -100 .qm_emma/error.log >&2
  exit "$RC"
fi
[[ -s end.rst7 ]] || { echo 'No final restart' >&2;exit 12; }
python3 - "$START" "$END" "$MODE" <<'PY'
import json,sys
seconds=(int(sys.argv[2])-int(sys.argv[1]))/1e9
nsteps={'smoke':20,'benchmark_1ps':1000}[sys.argv[3]]
d={'sander_wall_s':seconds,'expected_steps':nsteps,'expected_ps':nsteps*0.001,'wall_ps_per_day':nsteps*0.001*86400/seconds,'completed_steps_must_be_checked':True}
open('walltime.json','w').write(json.dumps(d,indent=2)+'\n')
print(d)
PY
if [[ -s .qm_emma/metrics.csv ]];then
  "$QM_EMMA_VENV/bin/python" - "$MODE" <<'PY'
import csv,sys
with open('.qm_emma/metrics.csv') as f:rows=list(csv.DictReader(f))
expected={'smoke':20,'benchmark_1ps':1000}[sys.argv[1]]
print('QM requests: ',len(rows),'minimum expected:',expected)
assert len(rows)>=expected,'Too few QM requests; investigate before using timing data'
PY
else
  echo 'WARNING: metrics.csv absent. Inspect metrics.json and daemon.log before timing analysis.' >&2
fi
printf '[OK] GH125 %s %s %s\n' "$MODEL" "$MODE" "$HOST"
