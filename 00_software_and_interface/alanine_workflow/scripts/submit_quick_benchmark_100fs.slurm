#!/usr/bin/env bash
#SBATCH --job-name=AA100FS_QUICK
#SBATCH --partition=gpu
#SBATCH --nodelist=methionine
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=16G
#SBATCH --time=0
#SBATCH --output=AA100FS_QUICK-%j.out
#SBATCH --error=AA100FS_QUICK-%j.err
set -euo pipefail
[[ -n "${SLURM_JOB_ID:-}" ]] || { echo 'Submit via sbatch.' >&2; exit 71; }
ROOT="$SLURM_SUBMIT_DIR"
cd "$ROOT"
for f in aa.prmtop runs/equil_D/end.rst7 qmmm/benchmark_100fs_QUICK.in; do
  [[ -s "$f" ]] || { echo "Missing $f" >&2; exit 2; }
done
set +u
source /software/amber22/amber.sh
set -u
command -v sander.quick.cuda >/dev/null 2>&1 || { echo 'Missing GPU QUICK API executable sander.quick.cuda.' >&2; exit 3; }
command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L || true
R="$ROOT/runs/bench100fs_QUICK"
[[ ! -e "$R" ]] || { echo "Refusing to overwrite $R" >&2; exit 4; }
mkdir -p "$R"
cd "$R"
cp "$ROOT/qmmm/benchmark_100fs_QUICK.in" qmmm.in
cp "$ROOT/runs/equil_D/end.rst7" start.rst7
ln -s "$ROOT/aa.prmtop" system.prmtop
sha256sum start.rst7 system.prmtop qmmm.in > input_hashes.sha256
{
 echo 'Engine: QUICK GPU via SANDER API'
 echo 'QM level: PBE/def2-SVP'
 echo 'Initial restart: runs/equil_D/end.rst7'
 echo "SLURM_JOB_ID=$SLURM_JOB_ID"
 echo "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-not-set}"
 command -v sander.quick.cuda
 nvidia-smi -L || true
} > run_metadata.txt
start="$(date +%s)"
# API executable: avoids the file-based QUICK interface.
sander.quick.cuda -O -i qmmm.in -o qmmm.out -p system.prmtop \
   -c start.rst7 -r end.rst7 -x trajectory.nc -inf qmmm.mdinfo
end="$(date +%s)"
[[ -s end.rst7 ]] || { echo 'No QUICK final restart' >&2; exit 5; }
python3 - "$start" "$end" <<'PY'
import json,sys
elapsed=int(sys.argv[2])-int(sys.argv[1]);
info={'sander_wall_s':elapsed,'expected_steps':100,'expected_ps':0.1,
      'expected_ps_per_day': 0.1*86400/elapsed if elapsed>0 else None,
      'needs_completed_step_check':True}
open('walltime.json','w').write(json.dumps(info,indent=2)+'\n')
print(info)
PY
