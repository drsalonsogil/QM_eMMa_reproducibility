#!/bin/bash
set -u
JOBID="${1:?usage: $0 JOBID}"
DIR="bridge_QMMM_NVT1000_OPT_${JOBID}"
LIVE="$DIR/live.json"
while true; do
  clear
  echo "======================================================================"
  echo " GH125 NVT1000 OPTIMIZED_SAFE_v3 | job $JOBID"
  echo "======================================================================"
  squeue -j "$JOBID" -h -o "state=%T elapsed=%M node=%N" 2>/dev/null || true
  echo
  if [[ -f "$LIVE" ]]; then
    python - "$LIVE" <<'PY'
import json,sys
x=json.load(open(sys.argv[1])); r=x['last']
print(f"requests: {x['requests']}")
print(f"last nMM={r.get('n_mm')} delta={r.get('delta_n_mm')} cycles={r.get('scf_cycles')} mode={r.get('mode')}")
for k in ['daemon_request_total_s','compute_total_s','scf_s','qm_grad_s','mm_grad_s','parse_input_s','molecule_update_s','mf_setup_s','format_output_s']:
    v=r.get(k)
    if v is not None: print(f"{k:28s} {float(v):8.4f} s")
PY
  else
    echo "Waiting for $LIVE (updated every 10 requests)."
  fi
  sleep 30
done
