#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")"
set +u
source /software/amber22/amber.sh
VENV="${GPU4PYSCF_VENV:-$HOME/venvs/gpu4pyscf-cu12}"
source "$VENV/bin/activate"
set -u
PY="$VENV/bin/python"
echo "python=$PY"
"$PY" --version
"$PY" - <<'PY'
import numpy, cupy, pyscf, gpu4pyscf
print('imports: PASS')
PY
for f in *.py; do "$PY" -m py_compile "$f"; done
bash -n run_GH125_AE_STUDY.sbatch
bash -n terachem
sha256sum -c MANIFEST.sha256
echo "PREFLIGHT: PASS"
