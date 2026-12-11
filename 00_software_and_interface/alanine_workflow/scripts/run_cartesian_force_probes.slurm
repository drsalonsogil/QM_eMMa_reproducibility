#!/usr/bin/env bash
#SBATCH --job-name=AA_CARTPROBE
#SBATCH --partition=gpu
#SBATCH --nodelist=methionine
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=16G
#SBATCH --time=00:30:00
#SBATCH --output=AA_CARTPROBE-%j.out
#SBATCH --error=AA_CARTPROBE-%j.err

set -euo pipefail

ROOT="${SLURM_SUBMIT_DIR:?}"
cd "$ROOT"

REF="$ROOT/runs/quickmatch_forceprobes"
OUT="$ROOT/runs/quickmatch_cartesian_${SLURM_JOB_ID}"

export QMEMMA="$ROOT/QM_eMMa_cartesian_test"

[[ -s "$QMEMMA/qm_emma/engine.py" ]]
[[ -s "$ROOT/aa.prmtop" ]]
[[ -d "$REF/QM_eMMa" ]]

mkdir "$OUT"

source "$ROOT/scripts/runtime_qmemma.sh"

qme_setup "$ROOT" yes
qme_set_protocol D

# Verify that the modified source is actually imported.
"$QM_EMMA_VENV/bin/python" - <<'PY' \
    > "$OUT/source_verification.txt"
import inspect
import os
from pathlib import Path
from qm_emma.engine import QMEMMAEngine

source = Path(inspect.getfile(QMEMMAEngine)).resolve()
expected = Path(os.environ["QMEMMA"]).resolve()

print("Engine source:", source)
assert expected in source.parents

code = inspect.getsource(QMEMMAEngine._prepare_mol)
print(code)
assert "cart=True" in code
PY

sha256sum "$QMEMMA/qm_emma/engine.py" \
    > "$OUT/engine.sha256"

nvidia-smi > "$OUT/gpu_metadata.txt"

for label in 000fs 050fs 100fs; do

    RUN="$OUT/QM_eMMa/$label"
    mkdir -p "$RUN"

    cp "$REF/QM_eMMa/$label/qmmm.in" "$RUN/"
    cp "$REF/QM_eMMa/$label/start.rst7" "$RUN/"

    ln -s "$ROOT/aa.prmtop" "$RUN/system.prmtop"

    cd "$RUN"

    sha256sum start.rst7 qmmm.in system.prmtop \
        > input_hashes.sha256

    echo "[START] Cartesian force probe: $label"

    qme_start_daemon "$RUN"

    set +e
    sander -O \
        -i qmmm.in \
        -o qmmm.out \
        -p system.prmtop \
        -c start.rst7 \
        -r end.rst7 \
        -x coordinates.nc \
        -frc forces.nc \
        -inf qmmm.mdinfo
    rc=$?
    set -e

    qme_stop_daemon

    if (( rc != 0 )); then
        echo "ERROR: Cartesian probe failed: $label"
        exit "$rc"
    fi

    [[ -s end.rst7 && -s forces.nc ]] || exit 5

    echo "[DONE] Cartesian force probe: $label"

done

echo "[COMPLETE] Results: $OUT"
