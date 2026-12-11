#!/usr/bin/env bash
#SBATCH --job-name=AA100FS_QFIX
#SBATCH --partition=gpu
#SBATCH --nodelist=methionine
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=16G
#SBATCH --time=0
#SBATCH --output=AA100FS_QFIX-%j.out
#SBATCH --error=AA100FS_QFIX-%j.err
set -euo pipefail
: "${SLURM_JOB_ID:?Submit via sbatch}"
ROOT="$(pwd -P)"
# sbatch is submitted from the project root.
[[ -f "$ROOT/aa.prmtop" ]] || { echo "Submit from project root containing aa.prmtop" >&2; exit 2; }
set +u
source /software/amber22/amber.sh
set -u
command -v sander.quick.cuda >/dev/null || { echo "Missing sander.quick.cuda" >&2; exit 3; }
source_in="$ROOT/runs/bench100fs_QUICK/qmmm.in"
[[ -s "$source_in" ]] || source_in="$ROOT/qmmm/benchmark_100fs_QUICK.in"
[[ -s "$source_in" ]] || { echo "Missing QUICK input from first attempt" >&2; exit 4; }
restart="$ROOT/runs/equil_D/end.rst7"
[[ -s "$restart" ]] || { echo "Missing common initial restart $restart" >&2; exit 5; }
run="$ROOT/runs/bench100fs_QUICK_fix"
[[ ! -e "$run" ]] || { echo "Refusing to overwrite: $run" >&2; exit 6; }
mkdir -p "$run/smoke" "$run/production"
python3 - "$source_in" "$run" <<'PY'
import re,sys,pathlib
src=pathlib.Path(sys.argv[1]); run=pathlib.Path(sys.argv[2])
s=src.read_text()
pat=r'(?ims)^[ \t]*&quick\b.*?^[ \t]*/[ \t]*$'
ms=list(re.finditer(pat,s))
if len(ms)!=1:
    raise SystemExit(f'Expected exactly one &quick block, found {len(ms)} in {src}')
# Only two documented keys. Plain ASCII; do not copy previous &quick block.
replacement="&quick\n  method = 'PBE',\n  basis  = 'def2-svp',\n/"
s=s[:ms[0].start()]+replacement+s[ms[0].end():]
if re.search(r'(?im)^[ \t]*&tc\b',s):
    raise SystemExit('Unexpected &tc block remaining; inspect input')
if not re.search(r'(?i)\bqm_theory\s*=\s*[\'\"]?quick',s):
    raise SystemExit('Unexpected QM theory; refusing to run')
cn=re.search(r'(?ims)^[ \t]*&cntrl\b(.*?)^[ \t]*/[ \t]*$',s)
if not cn:
    raise SystemExit('No &cntrl block')
body=cn.group(1)
for key,value in [('nstlim','100'),('dt','0.001'),('irest','1'),('ntx','5')]:
    hit=re.search(r'\b'+key+r'\s*=\s*([^,\n]+)',body,re.I)
    if not hit or hit.group(1).strip()!=value:
        raise SystemExit(f'Unexpected &cntrl {key}: {hit.group(1) if hit else "missing"} != {value}')
(run/'production'/'qmmm.in').write_text(s+'\n')
# One step from precisely the same original restart.
smoke_body=re.sub(r'(?i)\bnstlim\s*=\s*100\b','nstlim=1',body,count=1)
smoke_body=re.sub(r'(?i)\bntpr\s*=\s*\d+\b','ntpr=1',smoke_body,count=1)
smoke=s[:cn.start(1)]+smoke_body+s[cn.end(1):]
(run/'smoke'/'qmmm.in').write_text(smoke+'\n')
print('Input source:',src)
print('QUICK block:')
print(replacement)
print('Smoke: 1 step. Production: 100 steps x 1 fs = 100 fs')
PY
for part in smoke production; do
  cd "$run/$part"
  cp "$restart" start.rst7
  ln -s "$ROOT/aa.prmtop" system.prmtop
  sha256sum start.rst7 qmmm.in > input_hashes.sha256
  echo "[$part] starting $(date -Is)"
  begin="$(date +%s)"
  sander.quick.cuda -O -i qmmm.in -o qmmm.out -p system.prmtop \
    -c start.rst7 -r end.rst7 -x trajectory.nc -inf qmmm.mdinfo
  end="$(date +%s)"
  [[ -s end.rst7 ]] || { echo "No completed restart for $part" >&2; exit 7; }
  echo "[$part] completed in $((end-begin)) s"
  grep 'NSTEP =' qmmm.out | tail -3 || true
done
printf '[SUCCESS] QUICK 100 fs completed in %s\n' "$run/production"
