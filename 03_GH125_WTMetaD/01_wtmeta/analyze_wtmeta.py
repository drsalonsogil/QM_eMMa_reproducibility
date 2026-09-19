#!/usr/bin/env python3
import argparse, json, math, re
from pathlib import Path
import numpy as np


def read_fields(path):
    fields=None; rows=[]
    with open(path) as f:
        for line in f:
            s=line.strip()
            if not s: continue
            if s.startswith('#! FIELDS'):
                fields=s.split()[2:]; continue
            if s.startswith('#'): continue
            if fields is None: continue
            p=s.split()
            if len(p)==len(fields): rows.append([float(x) for x in p])
    if fields is None or not rows: return fields or [], np.empty((0,0))
    a=np.asarray(rows,float)
    # drop duplicated times, preserving first
    _, idx=np.unique(a[:,0], return_index=True)
    return fields, a[np.sort(idx)]


def count_hills(path):
    n=0
    if not Path(path).exists(): return 0
    with open(path) as f:
        for line in f:
            if line.strip() and not line.lstrip().startswith('#'): n+=1
    return n


def parse_final_perf(path):
    text=Path(path).read_text(errors='replace') if Path(path).exists() else ''
    vals=re.findall(r'ps/day\s*=\s*([0-9.Ee+\-]+)', text)
    nsteps=re.findall(r'NSTEP\s*=\s*(\d+)\s+TIME\(PS\)\s*=\s*([0-9.Ee+\-]+)',text)
    return {
      'amber_last_ps_day': float(vals[-1]) if vals else None,
      'last_nstep': int(nsteps[-1][0]) if nsteps else None,
      'last_amber_time_ps': float(nsteps[-1][1]) if nsteps else None,
    }


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--colvar',default='COLVAR_QM_EMMA_PUCK')
    ap.add_argument('--hills',default='HILLS_QM_EMMA_PUCK')
    ap.add_argument('--amber-out',default='GH125_QM_EMMA_D_WTMETA_PUCK_150PS.out')
    ap.add_argument('--output',default='WTMETA_summary.json')
    args=ap.parse_args()
    fields,a=read_fields(args.colvar)
    res={'program':'qm_emma','configuration':'D','meta_protocol':{
        'dt_fs':1.0,'target_ps':150.0,'height_kcal_mol':0.50,'sigma_rad':[0.1,0.1],
        'pace_steps':100,'pace_ps':0.1,'biasfactor':15.0,'temperature_K':300.0}}
    res.update(parse_final_perf(args.amber_out))
    res['hills']=count_hills(args.hills)
    res['expected_hills_at_completion']=1500
    if a.size and 'puck.phi' in fields and 'puck.theta' in fields:
        phi=a[:,fields.index('puck.phi')]; th=a[:,fields.index('puck.theta')]
        t=a[:,fields.index('time')]
        res['colvar_frames']=len(a)
        res['metad_elapsed_ps']=float(t[-1]-t[0]) if len(t)>1 else 0.0
        res['phi_deg']={'min':float(np.degrees(phi).min()),'max':float(np.degrees(phi).max())}
        res['theta_deg']={'min':float(np.degrees(th).min()),'max':float(np.degrees(th).max())}
    Path(args.output).write_text(json.dumps(res,indent=2))
    print(json.dumps(res,indent=2))
if __name__=='__main__': main()
