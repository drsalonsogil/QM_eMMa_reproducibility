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

PMEMD_GPU="$AMBERHOME/bin/pmemd.cuda"

# The CPU implementation automatically rebuilds/reorganizes the nonbonded
# grid as the periodic cell contracts during early NPT density equilibration.
# Prefer pmemd; fall back to sander if serial pmemd is unavailable.
if [[ -x "$AMBERHOME/bin/pmemd" ]]; then
    AMBER_CPU="$AMBERHOME/bin/pmemd"
elif [[ -x "$AMBERHOME/bin/sander" ]]; then
    AMBER_CPU="$AMBERHOME/bin/sander"
else
    echo "ERROR: neither CPU pmemd nor sander found in $AMBERHOME/bin"
    exit 11
fi

[[ "$(hostname -s)" == methionine* ]] || {
    echo "ERROR: allocated node is $(hostname), expected methionine"
    exit 10
}
[[ -x "$PMEMD_GPU" ]] || {
    echo "ERROR: pmemd.cuda not found: $PMEMD_GPU"
    exit 12
}

TOP="$ROOT/NH3_CH3Br_tip3p_14A.prmtop"
START="$ROOT/NH3_CH3Br_tip3p_14A.rst7"
REF="$START"

for f in \
    "$TOP" "$START" \
    "$ROOT/01_min_water.in" \
    "$ROOT/02_heat_0_300K.in" \
    "$ROOT/03_npt_5kcal.in" \
    "$ROOT/04_npt_1kcal.in"
do
    [[ -f "$f" ]] || {
        echo "ERROR: missing required file: $f"
        exit 13
    }
done

{
    echo "hostname=$(hostname)"
    echo "CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-unset}"
    nvidia-smi -L || true
    nvidia-smi --query-gpu=name,uuid,memory.total,driver_version --format=csv,noheader || true
} > "$WORK/gpu_info.txt"

cat "$WORK/gpu_info.txt"

cat <<EOF

================================================================================
 NH3 + CH3Br | explicit TIP3P water | robust classical equilibration
================================================================================
 node: $(hostname)

 GPU engine : $PMEMD_GPU
 CPU engine : $AMBER_CPU

 Stage 1 : GPU minimization
           solute :1-2 restrained 25 kcal/mol/A^2

 Stage 2 : GPU NVT heating 0 -> 300 K
           20 ps, solute restrained 10 kcal/mol/A^2

 Stage 3 : CPU NPT density equilibration
           100 ps, 300 K / 1 bar, solute restrained 5 kcal/mol/A^2
           CPU is intentional: it can rebuild the periodic nonbonded grid
           while the initially dilute box contracts.

 Stage 4 : GPU NPT equilibration
           100 ps, 300 K / 1 bar, solute restrained 1 kcal/mol/A^2

 Total MD: 220 ps
================================================================================

EOF

run_gpu () {
    local TAG="$1"
    local MDIN="$2"
    local CRD="$3"
    local TRAJ="$4"

    echo
    echo "--------------------------------------------------------------------------------"
    echo "GPU stage: $TAG"
    echo "Start: $(date)"
    echo "--------------------------------------------------------------------------------"

    if [[ "$TRAJ" == "yes" ]]; then
        "$PMEMD_GPU" -O \
            -i "$ROOT/$MDIN" \
            -o "$WORK/${TAG}.out" \
            -p "$TOP" \
            -c "$CRD" \
            -r "$WORK/${TAG}.rst7" \
            -x "$WORK/${TAG}.nc" \
            -inf "$WORK/${TAG}.mdinfo" \
            -ref "$REF"
    else
        "$PMEMD_GPU" -O \
            -i "$ROOT/$MDIN" \
            -o "$WORK/${TAG}.out" \
            -p "$TOP" \
            -c "$CRD" \
            -r "$WORK/${TAG}.rst7" \
            -inf "$WORK/${TAG}.mdinfo" \
            -ref "$REF"
    fi

    [[ -s "$WORK/${TAG}.rst7" ]] || {
        echo "ERROR: $TAG did not generate a restart"
        exit 20
    }

    echo "Finished: $(date)"
}

run_cpu () {
    local TAG="$1"
    local MDIN="$2"
    local CRD="$3"

    echo
    echo "--------------------------------------------------------------------------------"
    echo "CPU density-equilibration stage: $TAG"
    echo "Engine: $AMBER_CPU"
    echo "Start : $(date)"
    echo "--------------------------------------------------------------------------------"

    "$AMBER_CPU" -O \
        -i "$ROOT/$MDIN" \
        -o "$WORK/${TAG}.out" \
        -p "$TOP" \
        -c "$CRD" \
        -r "$WORK/${TAG}.rst7" \
        -x "$WORK/${TAG}.nc" \
        -inf "$WORK/${TAG}.mdinfo" \
        -ref "$REF"

    [[ -s "$WORK/${TAG}.rst7" ]] || {
        echo "ERROR: $TAG did not generate a restart"
        exit 21
    }

    echo "Finished: $(date)"
}

# Cheap stages are simply repeated from the original 14-A solvated structure.
run_gpu "01_min_water"   "01_min_water.in"    "$START"                    "no"
run_gpu "02_heat_0_300K" "02_heat_0_300K.in" "$WORK/01_min_water.rst7"   "yes"

# IMPORTANT FIX:
# Do the large initial cell contraction with the CPU implementation.
run_cpu "03_npt_5kcal_CPU" "03_npt_5kcal.in" "$WORK/02_heat_0_300K.rst7"

# Once density has relaxed, return to the GPU implementation.
run_gpu "04_npt_1kcal" "04_npt_1kcal.in" "$WORK/03_npt_5kcal_CPU.rst7" "yes"

cp "$WORK/04_npt_1kcal.rst7" "$WORK/NH3_CH3Br_EQ_FINAL.rst7"

# Geometry sanity check.
"$AMBERHOME/bin/cpptraj" -p "$TOP" <<EOF > "$WORK/cpptraj_check.log" 2>&1
trajin $WORK/02_heat_0_300K.nc
trajin $WORK/03_npt_5kcal_CPU.nc
trajin $WORK/04_npt_1kcal.nc

distance CN  :1@C :2@N
distance CBr :1@C :1@BR

run
writedata $WORK/equil_CN.dat CN
writedata $WORK/equil_CBr.dat CBr
EOF

echo
echo "================================================================================"
echo " EQUILIBRATION COMPLETED"
echo "================================================================================"
echo "Results directory:"
echo "  $WORK"
echo
echo "Final restart:"
echo "  $WORK/NH3_CH3Br_EQ_FINAL.rst7"
echo
echo "Last C-N values:"
tail -5 "$WORK/equil_CN.dat" || true
echo
echo "Last C-Br values:"
tail -5 "$WORK/equil_CBr.dat" || true
echo
echo "Final NPT thermodynamic tail:"
tail -80 "$WORK/04_npt_1kcal.out" || true
echo
echo "Finished: $(date)"
echo "================================================================================"
