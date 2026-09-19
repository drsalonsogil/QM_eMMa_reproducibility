#!/usr/bin/env python3
from __future__ import annotations
import argparse, json, time
from pathlib import Path
import numpy as np

from persistent_engine_optimized import GPU4PySCFEngine


def load_req(server, idx):
    p=server/f"request_{idx:03d}.npz"
    x=np.load(p)
    return {
      'qm':np.asarray(x['qm_coords_ang'],float),
      'mm':np.asarray(x['mm_coords_ang'],float),
      'q':np.asarray(x['mm_charges'],float),
      'symbols':[str(s) for s in x['symbols']],
    }


def make(req, *, use_df=True, predictor='previous', diis=None):
    return GPU4PySCFEngine(
      symbols=req['symbols'],mm_charges=req['q'],basis='def2-svp',xc='PBE',
      charge=0,spin=0,conv_tol=1e-10,max_cycle=100,grid_level=3,verbose=0,
      use_df=use_df,dm_predictor=predictor,diis_space=diis,sync_timing=True,
    )


def pair(prev,cur,cfg):
    e=make(prev,**cfg)
    _=e.compute(prev['qm'],prev['mm'],use_previous_density=False)
    e.mm_charges=cur['q']
    r=e.compute(cur['qm'],cur['mm'],use_previous_density=True)
    return r


def diff(r, ref):
    return {
      'dE_abs_Eh':abs(r.energy-ref.energy),
      'qm_grad_rms_diff':float(np.sqrt(np.mean((r.grad_qm-ref.grad_qm)**2))),
      'mm_grad_rms_diff':float(np.sqrt(np.mean((r.grad_mm-ref.grad_mm)**2))),
    }


def main():
    ap=argparse.ArgumentParser(description='Offline tuner using request_*.npz from the exhaustive profile job.')
    ap.add_argument('server_dir')
    ap.add_argument('--pairs',default='20:21,50:51,100:101',help='prev:cur comma list; choose existing requests')
    ap.add_argument('--output',default='engine_mode_benchmark.json')
    a=ap.parse_args(); server=Path(a.server_dir)
    pairs=[]
    for item in a.pairs.split(','):
        p,c=item.split(':'); pairs.append((int(p),int(c)))

    configs={
      'df_previous':dict(use_df=True,predictor='previous',diis=None),
      'df_linear':dict(use_df=True,predictor='linear',diis=None),
      'df_previous_diis12':dict(use_df=True,predictor='previous',diis=12),
      'direct_previous':dict(use_df=False,predictor='previous',diis=None),
    }
    allout=[]
    for p,c in pairs:
        prev,cur=load_req(server,p),load_req(server,c)
        rec={'pair':[p,c],'prev_nmm':len(prev['q']),'cur_nmm':len(cur['q']),'variants':{}}
        ref=None
        for name,cfg in configs.items():
            print(f'pair {p}->{c}: {name}',flush=True)
            r=pair(prev,cur,cfg)
            if name=='df_previous': ref=r
            z={
              'energy_Eh':r.energy,'cycles':r.scf_cycles,'mol_s':r.molecule_update_seconds,
              'setup_s':r.mf_setup_seconds,'scf_s':r.scf_seconds,'qm_grad_s':r.qm_grad_seconds,
              'mm_grad_s':r.mm_grad_seconds,'total_s':r.total_seconds,
              'density_guess':r.density_guess,'fallback':r.fallback_used,
            }
            if ref is not None and name!='df_previous': z.update(diff(r,ref))
            rec['variants'][name]=z
        allout.append(rec)
    out={'server_dir':str(server),'pairs':allout}
    Path(a.output).write_text(json.dumps(out,indent=2))
    print(json.dumps(out,indent=2))

if __name__=='__main__': main()
