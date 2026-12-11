#!/usr/bin/env bash
# Submit a 100-ps continuation of ACE-ALA-NME WT-MetaD using the original
# 100-ps QM/MM restart and HILLS, switching BIASFACTOR from 10 to 25.
# This script only PREPARES the inputs and calls sbatch; never runs MD locally.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

OLD_RUN="runs/metad100_D"
NEW_RUN="runs/metad100to200_bf25_D"
OLD_HILLS="$OLD_RUN/HILLS"
OLD_RESTART="$OLD_RUN/end.rst7"
OLD_MDIN="qmmm/02_metad_100ps.in"
NEW_MDIN="qmmm/02_metad_100ps_bf25.in"
NEW_PLUMED="plumed_bf25.dat"

[[ -s "$OLD_RESTART" && -s "$OLD_HILLS" ]] || {
  echo "ERROR: Missing $OLD_RESTART or $OLD_HILLS" >&2; exit 2;
}
[[ -s "$OLD_RUN/walltime.json" ]] || {
  echo "ERROR: $OLD_RUN/walltime.json missing; previous job is not verified as completed" >&2; exit 2;
}
[[ ! -e "$NEW_RUN" ]] || {
  echo "ERROR: $NEW_RUN already exists; refusing overwrite/resubmit" >&2; exit 2;
}
[[ -s "$OLD_MDIN" && -s plumed.dat && -s aa.prmtop ]] || {
  echo "ERROR: Original input, topology or PLUMED file missing" >&2; exit 2;
}
[[ -s classical/box_validated.ok ]] || {
  echo "ERROR: Missing classical/box_validated.ok" >&2; exit 2;
}
[[ -s scripts/run_qmmm.sh && -s submit_gpu.slurm ]] || {
  echo "ERROR: Missing existing QM_eMMa/Slurm launcher" >&2; exit 2;
}
# The existing launcher must actually read PREVIOUS_HILLS and invoke PLUMED RESTART.
grep -q 'PREVIOUS_HILLS' scripts/run_qmmm.sh || {
  echo "ERROR: existing run_qmmm.sh lacks PREVIOUS_HILLS continuation support" >&2; exit 2;
}
grep -q "sed -i '1i RESTART' plumed.dat" scripts/run_qmmm.sh || {
  echo "ERROR: existing run_qmmm.sh does not enable PLUMED RESTART" >&2; exit 2;
}
command -v sbatch >/dev/null || { echo 'ERROR: sbatch is unavailable' >&2; exit 2; }

python3 - "$OLD_HILLS" "$OLD_MDIN" "$NEW_MDIN" "$NEW_PLUMED" <<'PY'
import pathlib, re, sys
hills_path, old_in, new_in, new_plumed = map(pathlib.Path, sys.argv[1:])

# Check that first segment really covers approximately 100 ps and used BF=10.
fields = None
last_time = None
count = 0
bias_values = set()
with hills_path.open() as f:
    for line in f:
        s = line.strip()
        if s.startswith('#! FIELDS'):
            fields = s.split()[2:]
        if not s or s.startswith('#'):
            continue
        v = s.split()
        if fields is None or len(v) != len(fields):
            raise SystemExit('ERROR: unexpected HILLS header/record format')
        d = dict(zip(fields, v))
        if not {'time', 'phi', 'psi', 'biasf'} <= d.keys():
            raise SystemExit('ERROR: HILLS must contain time,phi,psi,biasf')
        last_time = float(d['time'])
        bias_values.add(float(d['biasf']))
        count += 1
if count < 950 or last_time is None or last_time < 99.0:
    raise SystemExit(f'ERROR: HILLS looks incomplete ({count} hills; last time {last_time} ps). Need final 100-ps HILLS.')
if bias_values != {10.0}:
    raise SystemExit(f'ERROR: Expected BF10 first-run HILLS; found {sorted(bias_values)}')

# Preserve original working 1-fs MD settings from the first production segment.
md = old_in.read_text()
for key, value in [('nstlim','100000'), ('dt','0.001'), ('irest','1'), ('ntx','5'), ('plumed','1')]:
    pat = rf'\b{key}\s*=\s*{re.escape(value)}(?![0-9.])'
    if not re.search(pat, md, re.IGNORECASE):
        raise SystemExit(f'ERROR: expected {key}={value} in {old_in}, verify run configuration')
new_in.write_text(md.replace('100ps continuous', '100ps continuation with BF25'))

# Reuse exact torsion IDs, temperature, widths and pace from successful run.
p = pathlib.Path('plumed.dat').read_text()
metad_lines = [line for line in p.splitlines() if re.search(r'\bMETAD\b', line) and not line.lstrip().startswith('#')]
if len(metad_lines) != 1:
    raise SystemExit('ERROR: expected exactly one METAD action in original plumed.dat')
line = metad_lines[0]
for token in ('ARG=phi,psi', 'HEIGHT=0.40', 'SIGMA=0.15,0.15', 'PACE=100', 'TEMP=300', 'FILE=HILLS'):
    if token not in line:
        raise SystemExit(f'ERROR: original METAD settings differ ({token}); check original plumed.dat')
new_line, n = re.subn(r'\bBIASFACTOR\s*=\s*10(?:\.0+)?\b', 'BIASFACTOR=25', line)
if n != 1:
    raise SystemExit('ERROR: cannot uniquely replace BIASFACTOR=10')
new_plumed.write_text(p.replace(line, new_line, 1))
print(f'[OK] Final old HILLS: {count} Gaussian deposits through {last_time:.3f} ps, BIASFACTOR=10')
print(f'[OK] New run: 100,000 steps x 0.001 ps; BIASFACTOR=25; original HILLS retained')
print('[OK] Existing run_qmmm.sh adds RESTART to the copied PLUMED file in the new run')
PY

# Write reproducibility/provenance manifest, without touching the first run.
mkdir -p continuation_provenance
{
  printf 'Continuation of ACE-ALA-NME PBE/def2-SVP QM/MM WT-MetaD\n'
  printf 'Previous: %s (100 ps, gamma=10)\n' "$OLD_RUN"
  printf 'Current: %s (100 ps, gamma=25)\n' "$NEW_RUN"
  printf 'Original files checksums before submission:\n'
  sha256sum "$OLD_RESTART" "$OLD_HILLS" "$OLD_MDIN" plumed.dat
  printf 'Continuation inputs:\n'
  sha256sum "$NEW_MDIN" "$NEW_PLUMED"
} > continuation_provenance/metad100to200_bf25.txt

printf '\nSubmitting to methionine / GPU via Slurm, no walltime limit requested.\n'
exec sbatch \
  --export="ALL,JOB_LABEL=metad100to200_bf25,CONFIG=D,AMBER_IN=$NEW_MDIN,START_RST=$OLD_RESTART,PLUMED_IN=$NEW_PLUMED,PREVIOUS_HILLS=$OLD_HILLS" \
  submit_gpu.slurm
