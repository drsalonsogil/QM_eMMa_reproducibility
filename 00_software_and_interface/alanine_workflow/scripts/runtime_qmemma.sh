#!/usr/bin/env bash
# Working QM_eMMa integration, transcribed from the user's successful PeOpgD SBATCH.
# Source inside a Slurm job. No simulation or daemon may start outside Slurm.
qme_require_slurm() {
  [[ -n "${SLURM_JOB_ID:-}" ]] || { echo 'ERROR: simulations must run inside sbatch/srun allocation' >&2; return 71; }
}
qme_setup() {
  qme_require_slurm || return
  local root="$1" need_plumed="${2:-yes}" mpi_lib d
  source "$root/config/site.env"
  [[ -s "$AMBER_SETUP" && -x "$QM_EMMA_VENV/bin/python" ]] || { echo 'AMBER setup / Python environment missing' >&2; return 72; }
  [[ -s "$QMEMMA/qm_emma/daemon.py" && -s "$QMEMMA/bin/qm_emma" ]] || { echo "QM_eMMa source checkout not found at $QMEMMA" >&2; return 73; }
  set +u
  source "$AMBER_SETUP"
  source "$QM_EMMA_VENV/bin/activate"
  set -u
  export PYTHONPATH="$QMEMMA${PYTHONPATH:+:$PYTHONPATH}"
  export PATH="$CUDA_HOME/bin:$PATH"
  export LD_LIBRARY_PATH="$CUDA_HOME/lib64:${LD_LIBRARY_PATH:-}"
  export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-4}"
  export OPENBLAS_NUM_THREADS="$OMP_NUM_THREADS" MKL_NUM_THREADS="$OMP_NUM_THREADS"
  export NUMEXPR_NUM_THREADS="$OMP_NUM_THREADS"
  if [[ "$need_plumed" == yes ]]; then
    export PLUMED_KERNEL="$PLUMED_ROOT/lib/libplumedKernel.so"
    [[ -s "$PLUMED_KERNEL" ]] || { echo "Missing PLUMED kernel $PLUMED_KERNEL" >&2; return 74; }
    # PLUMED 2.8 on this site depends on libmpi.so.40, as in the working PeOpgD run.
    mpi_lib="$(ldconfig -p 2>/dev/null | awk '$1=="libmpi.so.40" {print $NF;exit}' || true)"
    if [[ -z "$mpi_lib" || ! -e "$mpi_lib" ]]; then
      mpi_lib="$(find /usr/lib64 /usr/lib /usr/local/lib64 /usr/local/lib /lib64 /lib /opt /software -name libmpi.so.40 -print -quit 2>/dev/null || true)"
    fi
    [[ -n "$mpi_lib" && -e "$mpi_lib" ]] || { echo 'Could not resolve libmpi.so.40 used by PLUMED' >&2; return 75; }
    d="$(dirname "$(readlink -f "$mpi_lib")")"
    export LD_LIBRARY_PATH="$d:$PLUMED_ROOT/lib:$LD_LIBRARY_PATH"
    local unresolved
    unresolved="$(ldd "$PLUMED_KERNEL" 2>&1 | grep 'not found' || true)"
    [[ -z "$unresolved" ]] || { echo "$unresolved" >&2; return 76; }
  fi
  command -v sander >/dev/null || { echo 'Cannot locate sander' >&2; return 77; }
  printf '[site] host=%s job=%s GPU=%s\n' "$(hostname -s)" "$SLURM_JOB_ID" "${CUDA_VISIBLE_DEVICES:-not-exported}"
  printf '[site] AMBER=%s QMEMMA=%s PLUMED=%s\n' "$AMBERHOME" "$QMEMMA" "${PLUMED_KERNEL:-not-required}"
  nvidia-smi -L || true
}
qme_start_daemon() {
  qme_require_slurm || return
  # Work in isolated run directory. The AMBER EXTERN launcher executes "terachem" from PATH.
  local run="$1" i
  export QME_STATE="$run/.qm_emma"
  mkdir -p "$QME_STATE/bin"
  [[ ! -e "$QME_STATE/ready.json" ]] || { echo 'Stale daemon state / existing run: refusing' >&2; return 78; }
  chmod +x "$QMEMMA/bin/qm_emma"
  ln -sfn "$QMEMMA/bin/qm_emma" "$QME_STATE/bin/terachem"
  export PATH="$QME_STATE/bin:$PATH"
  local req="$QME_STATE/request.fifo" donef="$QME_STATE/done.fifo" result="$QME_STATE/result.fifo"
  mkfifo "$req" "$donef" "$result"
  export QM_EMMA_BRIDGE_REQ_FIFO="$req" QM_EMMA_BRIDGE_DONE_FIFO="$donef" \
    QM_EMMA_BRIDGE_RESULT_FIFO="$result" QM_EMMA_BRIDGE_ERROR_FILE="$QME_STATE/error.log"
  "$QM_EMMA_VENV/bin/python" -u -m qm_emma.daemon \
    --request-fifo "$req" --done-fifo "$donef" --result-fifo "$result" \
    --error-file "$QME_STATE/error.log" --ready-file "$QME_STATE/ready.json" \
    --metrics "$QME_STATE/metrics.json" --live "$QME_STATE/live.json" \
    > "$QME_STATE/daemon.log" 2>&1 &
  export QME_DAEMON_PID=$!
  export QM_EMMA_BRIDGE_PID="$QME_DAEMON_PID"
  trap 'qme_stop_daemon' EXIT INT TERM
  for i in $(seq 1 3000); do
    [[ -s "$QME_STATE/ready.json" ]] && { echo '[QM_eMMa] daemon ready'; return 0; }
    kill -0 "$QME_DAEMON_PID" 2>/dev/null || { cat "$QME_STATE/daemon.log" >&2; return 79; }
    sleep 0.1
  done
  echo 'QM_eMMa daemon timed out before ready.json' >&2
  tail -60 "$QME_STATE/daemon.log" >&2 || true
  return 80
}
qme_stop_daemon() {
  trap - EXIT INT TERM
  local pid="${QME_DAEMON_PID:-}" req="${QME_STATE:-}/request.fifo"
  if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
    if [[ -p "$req" ]]; then
      timeout 5 bash -c 'printf "__STOP__\n" > "$1"' _ "$req" 2>/dev/null || true
    fi
    local i
    for i in $(seq 1 40); do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.25
    done
    if kill -0 "$pid" 2>/dev/null; then kill "$pid" 2>/dev/null || true; fi
    wait "$pid" 2>/dev/null || true
  fi
  if [[ -n "${QME_STATE:-}" ]]; then
    rm -f "$QME_STATE/request.fifo" "$QME_STATE/done.fifo" "$QME_STATE/result.fifo"
  fi
  unset QME_DAEMON_PID
}
qme_set_protocol() {
  local config="$1" tol grid
  case "$config" in
    A) tol=1e-10; grid=3;;
    B) tol=1e-9; grid=3;;
    C) tol=1e-10; grid=2;;
    D) tol=1e-9; grid=2;;
    E) tol=1e-9; grid=1;;
    *) echo "Unknown configuration: $config" >&2;return 81;;
  esac
  export QM_EMMA_USE_DF=1 QM_EMMA_DM_PREDICTOR=previous
  export QM_EMMA_CONV_TOL="$tol" QM_EMMA_GRID_LEVEL="$grid" QM_EMMA_MAX_CYCLE="${QM_EMMA_MAX_CYCLE:-200}"
  export QM_EMMA_SYNC_TIMING=0 QM_EMMA_CHECKPOINT_STRIDE=100 QM_EMMA_LIVE_STRIDE=10
  export QM_EMMA_BRIDGE_TIMEOUT="${QM_EMMA_BRIDGE_TIMEOUT:-900}"
}
