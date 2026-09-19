#!/usr/bin/env python3
import argparse, csv, json, math, re, statistics
from pathlib import Path

ap=argparse.ArgumentParser()
ap.add_argument('--out', required=True)
ap.add_argument('--metrics', required=True)
ap.add_argument('--run-metadata', required=True)
ap.add_argument('--summary', required=True)
a=ap.parse_args()

text=Path(a.out).read_text(errors='replace')
# Only real MD blocks: accept NSTEP blocks before the final AVERAGES/RMS sections.
cut=len(text)
for mark in ('A V E R A G E S', 'R M S  F L U C T U A T I O N S', 'R M S F L U C T U A T I O N S'):
    i=text.find(mark)
    if i>=0: cut=min(cut,i)
mdtext=text[:cut]
step_re=re.compile(r'NSTEP\s*=\s*(\d+)\s+TIME\(PS\)\s*=\s*([-+0-9.Ee]+)\s+TEMP\(K\)\s*=\s*([-+0-9.Ee]+)\s+PRESS\s*=\s*([-+0-9.Ee]+)')
steps=[(int(s),float(t),float(temp),float(p)) for s,t,temp,p in step_re.findall(mdtext)]

def stat(x):
    return {'n':len(x),'mean':statistics.fmean(x) if x else None,'median':statistics.median(x) if x else None,
            'min':min(x) if x else None,'max':max(x) if x else None,
            'sd':statistics.stdev(x) if len(x)>1 else 0.0 if x else None}

metrics=[]
p=Path(a.metrics)
if p.exists():
    with p.open(newline='') as f:
        metrics=list(csv.DictReader(f))

def col(name):
    out=[]
    for r in metrics:
        try: out.append(float(r[name]))
        except Exception: pass
    return out

def icol(name):
    out=[]
    for r in metrics:
        try: out.append(int(float(r[name])))
        except Exception: pass
    return out

meta=json.loads(Path(a.run_metadata).read_text())
wall=meta.get('wall_s')
completed=max((s[0] for s in steps), default=0)
sim_ps=completed*0.0005
ps_day=(sim_ps*86400.0/wall) if wall and wall>0 else None
cycles=icol('scf_cycles') or icol('cycles')
summary={
 'program':'qm_emma', 'configuration':'D', 'conv_tol':1e-9, 'grid_level':2,
 'target_node':'tryptophane', 'gpu':meta.get('gpu'), 'cuda_visible_devices':meta.get('cuda_visible_devices'),
 'completed_steps':completed, 'simulated_ps':sim_ps, 'wall_s':wall, 'md_ps_day':ps_day,
 'thermodynamics':{
   'temperature_K':stat([x[2] for x in steps]),
   'pressure':stat([x[3] for x in steps]),
 },
 'electronic':{
   'requests':len(metrics),
   'scf_cycles':stat(cycles),
   'daemon_request_total_s':stat(col('daemon_request_total_s')),
   'compute_total_s':stat(col('compute_total_s')),
   'scf_s':stat(col('scf_s')),
   'qm_grad_s':stat(col('qm_grad_s')),
   'mm_grad_s':stat(col('mm_grad_s')),
 },
 'completed_cleanly': completed==20000 and 'SANDER BOMB' not in text and 'NaN' not in text,
}
Path(a.summary).write_text(json.dumps(summary,indent=2))
print('='*72)
print('qm_emma GH125 10-ps equilibration summary')
print('='*72)
print(f"steps: {completed}/20000   simulated: {sim_ps:.4f} ps")
if ps_day is not None: print(f"wall: {wall:.1f} s   MD throughput: {ps_day:.3f} ps/day")
print(f"QM requests: {len(metrics)}")
if cycles: print(f"SCF cycles median/mean/range: {statistics.median(cycles):.1f} / {statistics.fmean(cycles):.2f} / {min(cycles)}-{max(cycles)}")
for key in ('compute_total_s','scf_s','qm_grad_s','mm_grad_s'):
    x=col(key)
    if x: print(f"{key:24s} median={statistics.median(x):.4f} s  mean={statistics.fmean(x):.4f} s")
if steps:
    temps=[x[2] for x in steps]
    print(f"Temperature mean/SD: {statistics.fmean(temps):.3f} / {statistics.stdev(temps) if len(temps)>1 else 0:.3f} K")
print('clean completion:', summary['completed_cleanly'])
