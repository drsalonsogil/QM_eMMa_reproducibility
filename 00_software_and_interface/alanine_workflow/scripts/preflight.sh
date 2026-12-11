#!/usr/bin/env bash
# Read-only diagnostics; no molecular simulation.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
source "$ROOT/config/site.env"
printf 'Host: %s\nAMBER_SETUP: %s\nQM_EMMA_VENV: %s\nQMEMMA checkout: %s\n' "$(hostname)" "$AMBER_SETUP" "$QM_EMMA_VENV" "$QMEMMA"
for f in "$AMBER_SETUP" "$QM_EMMA_VENV/bin/python" "$QMEMMA/bin/qm_emma" "$QMEMMA/qm_emma/daemon.py" "$PLUMED_ROOT/lib/libplumedKernel.so";do
 [[ -s "$f" ]] && printf '[OK] %s\n' "$f" || printf '[MISSING] %s\n' "$f"
done
if [[ -x "$QM_EMMA_VENV/bin/python" ]];then
 PYTHONPATH="$QMEMMA${PYTHONPATH:+:$PYTHONPATH}" "$QM_EMMA_VENV/bin/python" - <<'PY'
import importlib.util
for name in ('pyscf','gpu4pyscf','cupy','qm_emma'):
 print(name, bool(importlib.util.find_spec(name)))
PY
fi
printf 'NOTE: qm_emma is loaded from source via PYTHONPATH inside SLURM. No standalone executable in PATH is required.\n'
