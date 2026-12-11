#!/usr/bin/env bash
# Read-only validation; not a simulation and does not require a Slurm allocation.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
source "$ROOT/config/site.env"
for file in "$AMBER_SETUP" "$QM_EMMA_VENV/bin/python" "$QMEMMA/bin/qm_emma" "$QMEMMA/qm_emma/daemon.py" "$PLUMED_ROOT/lib/libplumedKernel.so" "$ROOT/inputs/gh125.prmtop" "$ROOT/inputs/gh125_start.rst7" "$ROOT/regions/model_summary.csv";do
  [[ -s "$file" ]] && printf '[OK] %s\n' "$file" || printf '[MISSING] %s\n' "$file"
done
if [[ -s "$ROOT/regions/model_summary.csv" ]];then
  "$QM_EMMA_VENV/bin/python" - "$ROOT" <<'PY'
import csv,json,sys,pathlib
root=pathlib.Path(sys.argv[1])
for row in csv.DictReader((root/'regions/model_summary.csv').open()):
 d=json.loads((root/'regions'/row['model']/'region.json').read_text())
 assert int(row['predicted_electronic_centers'])==d['n_electronic_centers_predicted']
 print(d['model'],d['n_electronic_centers_predicted'],'centers',d['n_link_atoms_predicted'],'links',d['qmcharge_assumed_formal'],'charge assumed')
PY
fi
printf 'NOTE: qm_emma is run from QMEMMA source with python -m qm_emma.daemon, not a PATH command.\n'
