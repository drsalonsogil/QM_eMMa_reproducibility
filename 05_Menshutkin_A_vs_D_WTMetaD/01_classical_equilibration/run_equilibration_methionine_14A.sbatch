#!/bin/bash
#SBATCH --job-name=NH3_CH3Br_EQ
#SBATCH --partition=gpu
#SBATCH --nodelist=methionine
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=16G
#SBATCH --output=NH3_CH3Br_EQ.%j.out
#SBATCH --error=NH3_CH3Br_EQ.%j.err

# Intentionally NO #SBATCH --time directive.

set -eo pipefail
cd "$SLURM_SUBMIT_DIR"

ROOT="$PWD"
JOB="$SLURM_JOB_ID"
WORK="$ROOT/EQUILIBRATION_${JOB}"
mkdir -p "$WORK"

set +u
source /software/amber22/amber.sh
set -u

export OMP_NUM_THREADS=4
export OPENBLAS_NUM_THREADS=4
export MKL_NUM_THREADS=4

PMEMD="$AMBERHOME/bin/pmemd.cuda"

[[ "$(hostname -s)" == methionine* ]] || {
    echo "ERROR: allocated node is $(hostname), expected methionine"
    exit 10
}
[[ -x "$PMEMD" ]] || { echo "ERROR: pmemd.cuda missing"; exit 11; }

TOP="$ROOT/NH3_CH3Br_tip3p_14A.prmtop"
START="$ROOT/NH3_CH3Br_tip3p_14A.rst7"
REF="$START"

for f in "$TOP" "$START" \
         "$ROOT/01_min_water.in" \
         "$ROOT/02_heat_0_300K.in" \
         "$ROOT/03_npt_5kcal.in" \
         "$ROOT/04_npt_1kcal.in"
do
    [[ -f "$f" ]] || { echo "ERROR: missing $f"; exit 12; }
done

{
  echo "hostname=$(hostname)"
  echo "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-unset}"
  nvidia-smi -L || true
  nvidia-smi --query-gpu=name,uuid,memory.total,driver_version --format=csv,noheader || true
} > "$WORK/gpu_info.txt"
cat "$WORK/gpu_info.txt"

echo "================================================================================"
echo " NH3 + CH3Br | explicit TIP3P water | classical equilibration | 14-A box"
echo "================================================================================"

run_stage () {
    local TAG="$1" MDIN="$2" CRD="$3" TRAJ="$4"
    echo
    echo "---- $TAG | $(date) ----"

    if [[ "$TRAJ" == yes ]]; then
      "$PMEMD" -O \
        -i "$ROOT/$MDIN" -o "$WORK/${TAG}.out" \
        -p "$TOP" -c "$CRD" -r "$WORK/${TAG}.rst7" \
        -x "$WORK/${TAG}.nc" -inf "$WORK/${TAG}.mdinfo" \
        -ref "$REF"
    else
      "$PMEMD" -O \
        -i "$ROOT/$MDIN" -o "$WORK/${TAG}.out" \
        -p "$TOP" -c "$CRD" -r "$WORK/${TAG}.rst7" \
        -inf "$WORK/${TAG}.mdinfo" -ref "$REF"
    fi

    [[ -s "$WORK/${TAG}.rst7" ]] || {
      echo "ERROR: $TAG restart missing"
      exit 20
    }
}

run_stage 01_min_water   01_min_water.in    "$START"                    no
run_stage 02_heat_0_300K 02_heat_0_300K.in "$WORK/01_min_water.rst7"   yes
run_stage 03_npt_5kcal   03_npt_5kcal.in   "$WORK/02_heat_0_300K.rst7" yes
run_stage 04_npt_1kcal   04_npt_1kcal.in   "$WORK/03_npt_5kcal.rst7"   yes

cp "$WORK/04_npt_1kcal.rst7" "$WORK/NH3_CH3Br_EQ_FINAL.rst7"

"$AMBERHOME/bin/cpptraj" -p "$TOP" <<EOF > "$WORK/cpptraj_check.log" 2>&1
trajin $WORK/02_heat_0_300K.nc
trajin $WORK/03_npt_5kcal.nc
trajin $WORK/04_npt_1kcal.nc
distance CN  :1@C :2@N
distance CBr :1@C :1@BR
run
writedata $WORK/equil_CN.dat CN
writedata $WORK/equil_CBr.dat CBr
EOF

echo
echo "COMPLETED"
echo "Final restart: $WORK/NH3_CH3Br_EQ_FINAL.rst7"
echo "Last CN:"
tail -5 "$WORK/equil_CN.dat" || true
echo "Last CBr:"
tail -5 "$WORK/equil_CBr.dat" || true
