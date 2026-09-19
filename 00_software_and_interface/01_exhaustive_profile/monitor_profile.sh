#!/usr/bin/env bash
set -u
JOBID="${1:?Usage: ./monitor_profile.sh JOBID}"
DIR="server_QMMM_NVT1000_PROFILE_${JOBID}"
CLIENT="client_profile_${JOBID}.jsonl"
WRAP="wrapper_profile_${JOBID}.tsv"
while true; do
  clear
  echo "======================================================================"
  echo " GH125 NVT1000 exhaustive profile | job $JOBID"
  echo "======================================================================"
  squeue -j "$JOBID" -h -o "state=%T elapsed=%M node=%N" 2>/dev/null || true
  echo
  python - "$DIR" "$CLIENT" "$WRAP" <<'PY'
import json,sys
from pathlib import Path
import numpy as np
sd,cl,wl=map(Path,sys.argv[1:])

def jlines(p):
    if not p.exists(): return []
    out=[]
    for x in p.read_text(errors='replace').splitlines():
        try: out.append(json.loads(x))
        except: pass
    return out
s=jlines(sd/'server_profile.jsonl'); c=jlines(cl)
w=[]
if wl.exists():
    for x in wl.read_text(errors='replace').splitlines():
        p=x.split('\t')
        if len(p)==5:
            try:w.append(int(p[3])/1e9)
            except:pass
print(f"server requests: {len(s)} | client calls: {len(c)} | wrappers complete: {len(w)}")
if s:
    def med(k):
        x=[float(r[k]) for r in s if r.get(k) is not None]
        return np.median(x) if x else float('nan')
    last=s[-1]
    print(f"last nMM={last.get('n_mm')} delta={last.get('delta_n_mm')} cycles={last.get('scf_cycles')} mode={last.get('mode')}")
    for k in ['server_worker_total_s','compute_total_s','scf_s','qm_grad_s','mm_grad_s','d2h_s','request_npz_write_s','mm_charge_setup_s']:
        print(f"{k:28s} median {med(k):8.4f} s")
if w:
    print(f"{'complete wrapper elapsed':28s} median {np.median(w):8.4f} s")
PY
  echo
  echo "Ctrl-C exits monitor only; Slurm job continues."
  sleep 30
done
