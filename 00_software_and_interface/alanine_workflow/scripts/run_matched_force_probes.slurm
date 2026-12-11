#!/usr/bin/env bash
#SBATCH --job-name=AA_FORCEPAIR
#SBATCH --partition=gpu
#SBATCH --nodelist=methionine
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=16G
#SBATCH --time=0
#SBATCH --output=AA_FORCEPAIR-%j.out
#SBATCH --error=AA_FORCEPAIR-%j.err
set -euo pipefail
: "${SLURM_JOB_ID:?submit with sbatch}"
ROOT="${SLURM_SUBMIT_DIR:?}"
cd "$ROOT"
set +u
source /software/amber22/amber.sh
set -u
for f in aa.prmtop runs/equil_D/end.rst7 \
   runs/bench100fs_D/qmmm.in runs/bench100fs_QUICK_fix/production/qmmm.in \
   runs/bench100fs_D/trajectory.nc scripts/runtime_qmemma.sh; do
   [[ -s "$f" ]] || { echo "Missing $f" >&2; exit 2; }
done
command -v sander.quick.cuda >/dev/null
command -v cpptraj >/dev/null
OUT="$ROOT/runs/quickmatch_forceprobes"
[[ ! -e "$OUT" ]] || { echo "Refusing to overwrite $OUT" >&2; exit 3; }
mkdir -p "$OUT/frames"
cp runs/equil_D/end.rst7 "$OUT/frames/frame_000fs.rst7"
# Frames 5 and 10 of the 100 fs reference trajectory are at 50 and 100 fs.
for frame in 5 10; do
    if [[ "$frame" == 5 ]]; then label=050fs; else label=100fs; fi
    snap="$OUT/frames/frame_${label}.rst7"
    cat > "$OUT/frames/extract_${label}.cpptraj" <<EOF
parm $ROOT/aa.prmtop
trajin $ROOT/runs/bench100fs_D/trajectory.nc $frame $frame 1
trajout $snap restart single
run
EOF
    cpptraj -i "$OUT/frames/extract_${label}.cpptraj" \
        > "$OUT/frames/extract_${label}.log" 2>&1 || { cat "$OUT/frames/extract_${label}.log"; exit 4; }
    [[ -s "$snap" ]] || { echo "Snapshot extraction failed: $snap" >&2; tail -50 "$OUT/frames/extract_${label}.log"; exit 4; }
done
# Convert successful 100 fs inputs into unthermostatted one-step force probes.
python3 - "$ROOT" "$OUT" <<'PY'
import re,sys
from pathlib import Path
root,out=map(Path,sys.argv[1:])
sources={'QM_eMMa':root/'runs/bench100fs_D/qmmm.in',
         'QUICK':root/'runs/bench100fs_QUICK_fix/production/qmmm.in'}
changes={'imin':'0','irest':'0','ntx':'1','nstlim':'1',
         'dt':'0.000001','ntt':'0','ntp':'0','tempi':'0.0',
         'gamma_ln':'0.0','ntpr':'1','ntwx':'1','ntwf':'1','ntwr':'1'}
for name,source in sources.items():
    s=source.read_text()
    m=re.search(r'(?ims)^[ \t]*&cntrl\s*\n(.*?)^[ \t]*/[ \t]*$',s)
    if not m: raise SystemExit(f'No cntrl in {source}')
    body=m.group(1)
    for key,val in changes.items():
        pat=r'(?i)\b'+key+r'\s*=\s*([^,\n]+)'
        if re.search(pat,body):
            body,n=re.subn(pat,f'{key}={val}',body,count=1)
            if n!=1: raise SystemExit(f'Bad substitution {key}')
        else:
            body+=f' {key}={val},\n'
    # The parser requires every assignment separated by a comma.
    s=s[:m.start(1)]+body+s[m.end(1):]
    for label in ('000fs','050fs','100fs'):
        run=out/name/label
        run.mkdir(parents=True,exist_ok=False)
        (run/'qmmm.in').write_text(s.replace('100 fs NVT','matched-geometry force probe'))
print('Force probe dt = 1e-6 ps (0.001 fs), 1 step, no thermostat, forces written every step.')
PY
# The normal QM_eMMa runtime is used unchanged, but in separate force-probe directories.
source "$ROOT/scripts/runtime_qmemma.sh"
qme_setup "$ROOT" yes
qme_set_protocol D
for label in 000fs 050fs 100fs; do
  for engine in QM_eMMa QUICK; do
    RUN="$OUT/$engine/$label"
    cd "$RUN"
    cp "$OUT/frames/frame_${label}.rst7" start.rst7
    ln -s "$ROOT/aa.prmtop" system.prmtop
    sha256sum start.rst7 qmmm.in > input_hashes.sha256
    start_ns="$(date +%s%N)"
    if [[ "$engine" == QM_eMMa ]]; then
        qme_start_daemon "$RUN"
        set +e
        sander -O -i qmmm.in -o qmmm.out -p system.prmtop \
          -c start.rst7 -r end.rst7 -x coordinates.nc -frc forces.nc -inf qmmm.mdinfo
        rc=$?
        set -e
        qme_stop_daemon
        ((rc==0)) || { echo "QM_eMMa force probe failed at $label" >&2; exit "$rc"; }
    else
        sander.quick.cuda -O -i qmmm.in -o qmmm.out -p system.prmtop \
          -c start.rst7 -r end.rst7 -x coordinates.nc -frc forces.nc -inf qmmm.mdinfo
    fi
    end_ns="$(date +%s%N)"
    [[ -s end.rst7 && -s forces.nc ]] || { echo "Missing forces in $RUN" >&2; ls -la "$RUN"; exit 5; }
    printf '%s\t%s\t%s\n' "$engine" "$label" "$(( (end_ns-start_ns)/1000000 ))" >> "$OUT/elapsed_ms.tsv"
    echo "[DONE] $engine $label : $(du -h forces.nc | cut -f1) force file"
  done
done
cd "$ROOT"
python3 scripts/analyze_matched_force_probes.py "$OUT" || {
  echo '[NOTICE] Force outputs are saved, but automated analysis needs inspection.' >&2
}
echo "[COMPLETE] Matched force probes in $OUT"
