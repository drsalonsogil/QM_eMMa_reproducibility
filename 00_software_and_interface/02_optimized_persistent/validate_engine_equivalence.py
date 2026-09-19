#!/usr/bin/env python3
from __future__ import annotations
import argparse,json
from pathlib import Path
import numpy as np
from persistent_engine_reference_DMREUSE_SAFE import GPU4PySCFEngine as RefEngine
from persistent_engine_optimized import GPU4PySCFEngine as OptEngine


def load(server,idx):
    x=np.load(Path(server)/f"request_{idx:03d}.npz")
    return dict(qm=np.asarray(x['qm_coords_ang'],float),mm=np.asarray(x['mm_coords_ang'],float),q=np.asarray(x['mm_charges'],float),symbols=[str(s) for s in x['symbols']])

def mk(cls,r):
    if cls is RefEngine:
        return cls(r['symbols'],r['q'],basis='def2-svp',xc='PBE',charge=0,spin=0,conv_tol=1e-10,max_cycle=100,grid_level=3,verbose=0)
    return cls(r['symbols'],r['q'],basis='def2-svp',xc='PBE',charge=0,spin=0,conv_tol=1e-10,max_cycle=100,grid_level=3,verbose=0,use_df=True,dm_predictor='previous',sync_timing=True)

def run_pair(cls,p,c):
    e=mk(cls,p); e.compute(p['qm'],p['mm'],False); e.mm_charges=c['q']; return e.compute(c['qm'],c['mm'],True)

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('server_dir'); ap.add_argument('previous',type=int); ap.add_argument('current',type=int); ap.add_argument('--output',default='equivalence.json'); a=ap.parse_args()
    p,c=load(a.server_dir,a.previous),load(a.server_dir,a.current)
    ref=run_pair(RefEngine,p,c); opt=run_pair(OptEngine,p,c)
    dqm=np.asarray(opt.grad_qm)-np.asarray(ref.grad_qm); dmm=np.asarray(opt.grad_mm)-np.asarray(ref.grad_mm)
    out={
      'pair':[a.previous,a.current], 'nmm':[len(p['q']),len(c['q'])],
      'reference':{'E':ref.energy,'cycles':ref.scf_cycles,'total_s':ref.total_seconds},
      'optimized':{'E':opt.energy,'cycles':opt.scf_cycles,'total_s':opt.total_seconds},
      'dE_abs_Eh':abs(opt.energy-ref.energy),
      'qm_grad_rms_diff':float(np.sqrt(np.mean(dqm*dqm))),
      'qm_grad_max_diff':float(np.max(np.abs(dqm))),
      'mm_grad_rms_diff':float(np.sqrt(np.mean(dmm*dmm))),
      'mm_grad_max_diff':float(np.max(np.abs(dmm))),
    }
    out['pass']=bool(out['dE_abs_Eh'] < 1e-9 and out['qm_grad_max_diff'] < 1e-7 and out['mm_grad_max_diff'] < 1e-7)
    Path(a.output).write_text(json.dumps(out,indent=2)); print(json.dumps(out,indent=2))
    if not out['pass']: raise SystemExit(2)
if __name__=='__main__': main()
