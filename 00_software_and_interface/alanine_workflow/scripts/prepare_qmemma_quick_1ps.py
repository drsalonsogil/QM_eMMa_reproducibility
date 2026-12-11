#!/usr/bin/env python3
"""Prepare paired 1 ps QM_eMMa / QUICK SANDER inputs from successful 100 fs inputs.
Never overwrites an input, run directory, or prior result.
"""
from pathlib import Path
import re, hashlib, sys
root=Path(__file__).resolve().parent.parent
# When installed in the project root/scripts/, using .parent.parent resolves to the project root.
sources={
    'QM_eMMa':root/'runs/bench100fs_D/qmmm.in',
    'QUICK':root/'runs/bench100fs_QUICK_fix/production/qmmm.in',
}
outputs={
    'QM_eMMa':root/'qmmm/benchmark_1ps_QMEMMA.in',
    'QUICK':root/'qmmm/benchmark_1ps_QUICK.in',
}
for s in [*sources.values(),root/'runs/equil_D/end.rst7',root/'aa.prmtop',root/'submit_gpu.slurm',root/'scripts/run_qmmm.sh',root/'classical/box_validated.ok']:
    if not s.is_file() or s.stat().st_size==0:
        raise SystemExit(f'Missing prerequisite: {s}')
for s in [*outputs.values(),root/'runs/bench1ps_D',root/'runs/bench1ps_QUICK']:
    if s.exists():
        raise SystemExit(f'Refusing to overwrite: {s}')

def section(txt,name):
    m=re.search(r'(?ims)^[ \t]*&'+re.escape(name)+r'\s*\n(.*?)^[ \t]*/[ \t]*$',txt)
    if not m: raise ValueError(f'No &{name}')
    return m

def parameters(txt,name):
    body=section(txt,name).group(1)
    return {k.lower():v.strip().lower().strip("'\"") for k,v in re.findall(r'(?i)\b([\w]+)\s*=\s*([^,\n]+)',body)}

def swap(section_body,key,value):
    pattern=r'(?i)\b'+re.escape(key)+r'\s*=\s*([^,\n]+)'
    updated,n=re.subn(pattern,f'{key}={value}',section_body,count=1)
    if n!=1: raise ValueError(f'Missing required setting {key}')
    return updated

def change(txt,name,changes):
    m=section(txt,name)
    body=m.group(1)
    for key,value in changes.items():
        body=swap(body,key,value)
    return txt[:m.start(1)]+body+txt[m.end(1):]

prev={k:p.read_text() for k,p in sources.items()}
c_emma=parameters(prev['QM_eMMa'],'cntrl')
c_quick=parameters(prev['QUICK'],'cntrl')
q_emma=parameters(prev['QM_eMMa'],'qmmm')
q_quick=parameters(prev['QUICK'],'qmmm')
assert c_emma==c_quick, f'MD inputs differ: {set(c_emma.items()) ^ set(c_quick.items())}'
assert {k:v for k,v in q_emma.items() if k!='qm_theory'} == {k:v for k,v in q_quick.items() if k!='qm_theory'}, 'QM/MM inputs differ'
for key,value in {'nstlim':'100','dt':'0.001','ntt':'3','irest':'1','ntx':'5','ifqnt':'1','ntb':'1','ntp':'0','ig':'14783','gamma_ln':'2.0','temp0':'300.0','cut':'10.0'}.items():
    assert c_emma.get(key)==value,(key,c_emma.get(key))
for key,value in {'qmmask':':1-3','qmcharge':'0','spin':'1','qmmm_int':'1','qmcut':'10.0','qm_ewald':'0'}.items():
    assert q_emma.get(key)==value,(key,q_emma.get(key))
assert q_emma['qm_theory']=='extern' and q_quick['qm_theory']=='quick'
assert parameters(prev['QM_eMMa'],'tc')['method']=='pbe'
assert parameters(prev['QM_eMMa'],'tc')['basis']=='def2-svp'
assert parameters(prev['QUICK'],'quick')['method']=='pbe'
assert parameters(prev['QUICK'],'quick')['basis']=='def2-svp'
changes={'nstlim':'1000','ntpr':'20','ntwx':'20','ntwr':'1000'}
updated={name:change(txt,'cntrl',changes).replace('100 fs NVT','1 ps NVT') for name,txt in prev.items()}
for name,content in updated.items():
    if parameters(content,'cntrl')['nstlim']!='1000':raise SystemExit('Bad step count')
    outputs[name].parent.mkdir(exist_ok=True,parents=True)
    outputs[name].write_text(content)
    print(f'[CREATED] {outputs[name].relative_to(root)}')
p=root/'runs/equil_D/end.rst7'
print('[COMMON RESTART]',p.relative_to(root),'sha256',hashlib.sha256(p.read_bytes()).hexdigest())
print('[OK] 1,000 steps x 0.001 ps = 1.000 ps for each engine; new runs start from the same restart.')
print('[OK] Different DFT grids / SCF conventions must be disclosed when interpreting numerical differences.')
