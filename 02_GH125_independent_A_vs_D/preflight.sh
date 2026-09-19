#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")"
set +u
source /software/amber22/amber.sh
VENV="${GPU4PYSCF_VENV:-$HOME/venvs/gpu4pyscf-cu12}"
source "$VENV/bin/activate"
set -u
export PATH=/software/PLUMED_2.8.0/bin:$PWD:$PATH
export LD_LIBRARY_PATH=/software/PLUMED_2.8.0/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
export PLUMED_KERNEL=/software/PLUMED_2.8.0/lib/libplumedKernel.so
PY="$VENV/bin/python"
echo "=== environment ==="
echo "python=$PY"; "$PY" --version
"$PY" - <<'PY'
import numpy, cupy, pyscf, gpu4pyscf
print('numpy',numpy.__version__,'cupy',cupy.__version__,'pyscf',pyscf.__version__,'gpu4pyscf',getattr(gpu4pyscf,'__version__','n/a'))
PY
[[ -x "$AMBERHOME/bin/sander" ]] || { echo 'ERROR: sander missing'; exit 2; }
command -v cpptraj >/dev/null || { echo 'ERROR: cpptraj missing'; exit 3; }
[[ -f "$PLUMED_KERNEL" ]] || { echo 'ERROR: PLUMED kernel missing'; exit 4; }
chmod +x terachem run_cpptraj_ad.sh monitor_ad.sh
for f in *.py; do "$PY" -m py_compile "$f"; done
for f in *.sh *.sbatch; do bash -n "$f"; done
sha256sum -c MANIFEST.sha256
printf '\nPREFLIGHT: PASS\n'
