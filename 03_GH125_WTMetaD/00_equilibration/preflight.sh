#!/bin/bash
set -eo pipefail
cd "$(dirname "$0")"
set +u
source /software/amber22/amber.sh
VENV="${GPU4PYSCF_VENV:-$HOME/venvs/gpu4pyscf-cu12}"
source "$VENV/bin/activate"
set -u
python - <<'PY'
import sys
print('Python:',sys.executable,sys.version.split()[0])
import numpy, cupy, pyscf, gpu4pyscf
print('numpy/cupy/pyscf/gpu4pyscf imports: OK')
PY
for f in GH125_alpha_mannose_tip3p_oct.prmtop eq8_unrestrained_optional.rst GH125_QM_EMMA_D_EQ10PS.in plumed_qm_emma_eq10ps.dat direct_extern_daemon.py persistent_engine_optimized.py terachem; do
  [[ -s "$f" ]] || { echo "ERROR: missing $f"; exit 2; }
done
python -m py_compile direct_extern_daemon.py persistent_engine_optimized.py summarize_eq10ps.py
bash -n run_qm_emma_GH125_EQ10PS_D_TRYPTOPHANE.sbatch monitor_qm_emma_eq10ps.sh
! grep -q '^#SBATCH --time' run_qm_emma_GH125_EQ10PS_D_TRYPTOPHANE.sbatch || { echo 'ERROR: time directive present'; exit 3; }
grep -q '^#SBATCH --nodelist=tryptophane' run_qm_emma_GH125_EQ10PS_D_TRYPTOPHANE.sbatch || { echo 'ERROR: tryptophane not pinned'; exit 4; }
echo 'Protocol: 20000 x 0.5 fs = 10 ps; NPT 300 K / 1 bar; gamma_ln=20; MC barostat interval=25; ntr=0'
echo 'qm_emma D: PBE/def2-SVP DF; conv_tol=1e-9; grid_level=2; previous-DM reuse'
echo 'Target node: tryptophane; no SBATCH time directive'
echo 'PREFLIGHT: PASS'
