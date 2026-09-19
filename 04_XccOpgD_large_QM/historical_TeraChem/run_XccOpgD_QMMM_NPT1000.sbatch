#!/bin/bash
#SBATCH --job-name=Xcc_QMNPT
#SBATCH --partition=gpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --mem=64G
#SBATCH --time=12:00:00
#SBATCH --output=XccOpgD_QMMM_NPT1000.%j.out
#SBATCH --error=XccOpgD_QMMM_NPT1000.%j.err

set -e
cd "$SLURM_SUBMIT_DIR"
source /software/amber22/amber.sh
source "$HOME/venvs/gpu4pyscf-cu12/bin/activate"
export PATH=/software/PLUMED_2.8.0/bin${PATH:+:${PATH}}
export LD_LIBRARY_PATH=/software/PLUMED_2.8.0/lib${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}
export PLUMED_KERNEL=/software/PLUMED_2.8.0/lib/libplumedKernel.so
export CUDA_HOME=/usr/local/cuda-12.1
export PATH="$CUDA_HOME/bin:$PATH"
export LD_LIBRARY_PATH="$CUDA_HOME/lib64:${LD_LIBRARY_PATH:-}"
export OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 MKL_NUM_THREADS=4
PY="$HOME/venvs/gpu4pyscf-cu12/bin/python"
ROOT="$PWD"
chmod +x ./terachem
export PATH="$ROOT:$PATH"
[[ -f "$PLUMED_KERNEL" ]] || { echo "Missing PLUMED kernel"; exit 20; }
[[ "$(readlink -f "$(which terachem)")" == "$(readlink -f ./terachem)" ]] || { echo "Wrong terachem wrapper"; exit 21; }
"$PY" validate_setup.py --top XccOpgD.top --rst XccOpgD.prod.rst --plumed plumed.dat --output setup_check.json

echo "=== XccOpgD GPU4PySCF NPT1000 ==="
echo "Start: XccOpgD.prod.rst (coordinates + velocities + box)"
echo "NPT 300 K / 1 bar; 1000 x 1 fs = 1 ps; no SHAKE"
echo "QM cutoff: 12.0 A; link atoms historically: 8"
echo "Dispersion: none"
nvidia-smi -L
JOB="$SLURM_JOB_ID"
PORT=$((36000 + JOB % 1000))
SERVER_DIR="server_XccOpgD_QMMM_NPT1000_${JOB}"
SERVER_LOG="server_XccOpgD_QMMM_NPT1000_${JOB}.log"
READY="server_XccOpgD_QMMM_NPT1000_${JOB}.ready.json"
MDOUT="XccOpgD_QMMM_NPT1000_${JOB}.out"
RST="XccOpgD_QMMM_NPT1000_${JOB}.rst7"
NC="XccOpgD_QMMM_NPT1000_${JOB}.nc"
MDINFO="XccOpgD_QMMM_NPT1000_${JOB}.mdinfo"
SUMMARY="XccOpgD_QMMM_NPT1000_${JOB}_summary.json"
export G4P_EXTERN_HOST=127.0.0.1 G4P_EXTERN_PORT="$PORT" G4P_EXTERN_TIMEOUT=900
export G4P_CONV_TOL=1e-10 G4P_MAX_CYCLE=100 G4P_GRID_LEVEL=3
cleanup() {
  set +e
  if [[ -n "${SERVER_PID:-}" ]]; then
    "$PY" shutdown_server.py --host "$G4P_EXTERN_HOST" --port "$G4P_EXTERN_PORT" >/dev/null 2>&1
    sleep 0.3; kill "$SERVER_PID" 2>/dev/null || true; wait "$SERVER_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT
rm -rf "$SERVER_DIR"; rm -f "$READY" REACTION PUCK META tc_job.inp tc_job.dat old.tc_job.inp old.tc_job.dat inpfile.xyz ptchrg.xyz startfile qmmm_region.pdb mdinfo
"$PY" -u extern_qm_server.py --host "$G4P_EXTERN_HOST" --port "$G4P_EXTERN_PORT" --ready-file "$READY" --output "$SERVER_DIR" > "$SERVER_LOG" 2>&1 &
SERVER_PID=$!
for i in $(seq 1 1200); do [[ -f "$READY" ]] && break; kill -0 "$SERVER_PID" 2>/dev/null || { cat "$SERVER_LOG"; exit 30; }; sleep 0.1; done
[[ -f "$READY" ]] || exit 31
START=$(date +%s)
set +e
"$AMBERHOME/bin/sander" -O -i XccOpgD_QMMM_NPT1000.in -o "$MDOUT" -p XccOpgD.top -c XccOpgD.prod.rst -r "$RST" -x "$NC" -inf "$MDINFO"
RC=$?
set -e
END=$(date +%s); echo "sander rc=$RC wall=$((END-START)) s"
cleanup; SERVER_PID=""; trap - EXIT
"$PY" summarize_production.py --server-dir "$SERVER_DIR" --mdout "$MDOUT" --plumed-files REACTION PUCK META --output "$SUMMARY" || true
TARBALL="XccOpgD_QMMM_NPT1000_results_${JOB}.tar.gz"
tar -czf "$TARBALL" "$MDOUT" "$RST" "$NC" "$MDINFO" "$SUMMARY" setup_check.json "$SERVER_LOG" REACTION PUCK META XccOpgD_QMMM_NPT1000.in plumed.dat tc_job.tpl 2>/dev/null || true
echo "Results bundle: $TARBALL"
if [[ "$RC" -ne 0 ]]; then tail -160 "$MDOUT" || true; exit "$RC"; fi
echo "XccOpgD NPT1000: COMPLETED"
