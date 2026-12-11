#!/usr/bin/env python3
"""Parse sander mdout NVE Etot blocks; compute drift kcal/mol/ps (no invented data)."""
import re,sys,csv,math
from pathlib import Path

step_pat=re.compile(r'\bNSTEP\s*=\s*(\d+)')
energy_pat=re.compile(r'\bEtot\s*=\s*([+-]?[0-9.]+(?:[EeDd][+-]?\d+)?)')
def parse(path,dt_ps=0.0005):
 t=[];e=[];step=None
 for line in Path(path).read_text(errors='ignore').splitlines():
  sm=step_pat.search(line)
  if sm: step=int(sm.group(1))
  em=energy_pat.search(line)
  if em and step is not None:
   try:en=float(em.group(1).replace('D','E'))
   except ValueError:continue
   if t and step*dt_ps==t[-1]:continue
   t.append(step*dt_ps);e.append(en)
 return t,e

def fit(x,y):
 xm=sum(x)/len(x);ym=sum(y)/len(y);xx=sum((a-xm)**2 for a in x)
 if xx==0:return float('nan')
 return sum((a-xm)*(b-ym) for a,b in zip(x,y))/xx

if __name__=='__main__':
 if len(sys.argv)<2:raise SystemExit('Usage: analyze_nve.py output1.out [output2.out...]')
 print('file,frames,start_kcal_mol,end_delta_kcal_mol,drift_kcal_mol_ps,fluctuation_rms_kcal_mol')
 for f in sys.argv[1:]:
  x,y=parse(f)
  if len(x)<3: print(f,'ERROR: <3 valid Etot observations (inspect mdout formatting)',sep=',');continue
  de=[v-y[0] for v in y];slope=fit(x,de);intercept=sum(de)/len(de)-slope*sum(x)/len(x)
  resid=[v-(intercept+slope*t) for t,v in zip(x,de)]
  rms=math.sqrt(sum(r*r for r in resid)/len(resid))
  print(f'{f},{len(x)},{y[0]:.8f},{de[-1]:.8f},{slope:.8f},{rms:.8f}')
