#!/usr/bin/env bash
set -euo pipefail
TOP="${1:?topology}"; START="${2:?start rst}"; A_DIR="${3:?A dir}"; D_DIR="${4:?D dir}"; OUT="${5:?out dir}"
mkdir -p "$OUT"
command -v cpptraj >/dev/null || { echo "ERROR: cpptraj not found" >&2; exit 2; }

one_rms() {
  local traj="$1" mask="$2" outfile="$3" name="$4"
  local inp="$OUT/${name}.cpptraj.in"
  cat > "$inp" <<EOT
parm $TOP
trajin $traj
reference $START
rms $name $mask reference out $outfile mass
run
quit
EOT
  cpptraj -i "$inp" > "$OUT/${name}.cpptraj.log" 2>&1
}

one_rms "$A_DIR/GH125_A.nc" '@CA' "$OUT/A_CA_RMSD.dat" A_CA
one_rms "$D_DIR/GH125_D.nc" '@CA' "$OUT/D_CA_RMSD.dat" D_CA
one_rms "$A_DIR/GH125_A.nc" ':426-427' "$OUT/A_QM_RMSD.dat" A_QM
one_rms "$D_DIR/GH125_D.nc" ':426-427' "$OUT/D_QM_RMSD.dat" D_QM

final_pair() {
  local mask="$1" outfile="$2" name="$3"
  local inp="$OUT/${name}.cpptraj.in"
  cat > "$inp" <<EOT
parm $TOP
trajin $A_DIR/GH125_A.rst7
trajin $D_DIR/GH125_D.rst7
reference $A_DIR/GH125_A.rst7
rms $name $mask reference out $outfile mass
run
quit
EOT
  cpptraj -i "$inp" > "$OUT/${name}.cpptraj.log" 2>&1
}

final_pair '@CA' "$OUT/FINAL_CA_A_vs_D.dat" FINAL_CA
final_pair ':426-427' "$OUT/FINAL_QM_A_vs_D.dat" FINAL_QM

echo "cpptraj A/D structural analysis complete: $OUT"
