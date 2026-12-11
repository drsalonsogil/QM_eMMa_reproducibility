#!/usr/bin/env bash
#SBATCH --job-name=AA1PS_QUICK
#SBATCH --partition=gpu
#SBATCH --nodelist=methionine
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=16G
#SBATCH --time=0
#SBATCH --output=AA1PS_QUICK-%j.out
#SBATCH --error=AA1PS_QUICK-%j.err
set -euo pipefail
: "${SLURM_JOB_ID:?submit with sbatch}"
ROOT="${SLURM_SUBMIT_DIR:?}"
cd "$ROOT"
set +u
source /software/amber22/amber.sh
set -u
command -v sander.quick.cuda >/dev/null
for f in qmmm/benchmark_1ps_QUICK.in runs/equil_D/end.rst7 aa.prmtop; do
  [[ -s "$f" ]] || { echo "Missing $f" >&2; exit 2; }
done
RUN="$ROOT/runs/bench1ps_QUICK"
[[ ! -e "$RUN" ]] || { echo "Refusing to overwrite $RUN" >&2; exit 3; }
mkdir -p "$RUN"
cd "$RUN"
cp "$ROOT/qmmm/benchmark_1ps_QUICK.in" qmmm.in
cp "$ROOT/runs/equil_D/end.rst7" start.rst7
ln -s "$ROOT/aa.prmtop" system.prmtop
sha256sum start.rst7 qmmm.in > input_hashes.sha256
{
 echo "job=$SLURM_JOB_ID"
 echo "hostname=$(hostname -s)"
 echo "gpu=${CUDA_VISIBLE_DEVICES:-not-exported}"
 echo "engine=$(command -v sander.quick.cuda)"
 nvidia-smi -L || true
} > run_metadata.txt
start_ns="$(date +%s%N)"
sander.quick.cuda -O -i qmmm.in -o qmmm.out -p system.prmtop \
  -c start.rst7 -r end.rst7 -x trajectory.nc -inf qmmm.mdinfo
end_ns="$(date +%s%N)"
[[ -s end.rst7 && -s trajectory.nc ]] || { echo "QUICK did not write expected outputs" >&2; exit 4; }
python3 - "$start_ns" "$end_ns" <<'PY'
import json,sys,re
from pathlib import Path
text=Path('qmmm.out').read_text(errors='replace')
steps=[int(v) for v in re.findall(r'\bNSTEP\s*=\s*(\d+)',text)]
if not steps or max(steps)<1000:
    raise SystemExit('QUICK did not reach 1000 steps')
s=(int(sys.argv[2])-int(sys.argv[1]))/1e9
info={'sander_wall_s':s,'completed_steps':1000,'expected_ps':1.0,'ps_per_day':86400/s}
Path('walltime.json').write_text(json.dumps(info,indent=2)+'\n')
print(info)
PY
