#!/usr/bin/env python3
"""Read AMBER topology directly; find backbone torsion indices, write PLUMED.
No ParmEd dependency. Exits if ACE-ALA-NME labels/charge are inconsistent.
"""
import re,sys
from pathlib import Path

def read_flags(path):
    data={}; lines=Path(path).read_text().splitlines(); current=None; fmt=None
    for line in lines:
        if line.startswith('%FLAG '):
            current=line.split(None,1)[1].strip(); data[current]=[];fmt=None
        elif line.startswith('%FORMAT'):
            m=re.search(r'\((?:\d+)?([a-zA-Z])(\d+)',line)
            fmt=(m.group(1).upper(),int(m.group(2))) if m else None
        elif line.startswith('%') or current is None: continue
        elif fmt:
            kind,width=fmt
            data[current]+=([line[i:i+width].strip() for i in range(0,len(line),width) if line[i:i+width].strip()])
    return data

def main():
    if len(sys.argv)!=3: raise SystemExit('Usage: generate_plumed.py aa.prmtop plumed.dat')
    d=read_flags(sys.argv[1]); names=d['ATOM_NAME'];labels=d['RESIDUE_LABEL'];ptr=[int(v) for v in d['RESIDUE_POINTER']]
    if labels[:3] != ['ACE','ALA','NME']: raise SystemExit(f'Expected ACE ALA NME first 3 residues, got: {labels[:3]}')
    ends=ptr[1:]+[len(names)+1]
    def atom(res_i,atomname):
        lo,hi=ptr[res_i]-1,ends[res_i]-1
        hits=[i+1 for i in range(lo,hi) if names[i]==atomname]
        if len(hits)!=1: raise SystemExit(f'Expected unique {labels[res_i]}:{atomname}, got {hits}; atoms={names[lo:hi]}')
        return hits[0]
    phi=[atom(0,'C'),atom(1,'N'),atom(1,'CA'),atom(1,'C')]
    psi=[atom(1,'N'),atom(1,'CA'),atom(1,'C'),atom(2,'N')]
    qm_atoms=ptr[3]-ptr[0] if len(ptr)>3 else len(names)
    if qm_atoms!=22: raise SystemExit(f'Expected 22 atoms in Ace-Ala-Nme QM region, got {qm_atoms}')
    charges=[float(v.replace('D','E'))/18.2223 for v in d['CHARGE']]
    q=sum(charges[:qm_atoms]); print('QM atom count',qm_atoms,'QM total charge',round(q,6),'phi',phi,'psi',psi)
    if abs(q)>1e-3:raise SystemExit(f'Expected neutral capped peptide, got {q:.6f}e')
    out=Path(sys.argv[2])
    out.write_text(f"""UNITS LENGTH=A ENERGY=kcal/mol TIME=ps
# ACE–ALA–NME 2D backbone WT-MetaD, 300 K; periodic torsions in radians.
# QM residues :1-3; 1-based AMBER topology indices auto-detected.
phi: TORSION ATOMS={','.join(map(str,phi))}
psi: TORSION ATOMS={','.join(map(str,psi))}
metad: METAD ARG=phi,psi PACE=100 HEIGHT=0.40 SIGMA=0.15,0.15 BIASFACTOR=10 TEMP=300 GRID_MIN=-pi,-pi GRID_MAX=pi,pi GRID_BIN=180,180 FILE=HILLS
PRINT ARG=phi,psi,metad.bias STRIDE=10 FILE=COLVAR
""")
    print('Wrote',out)
if __name__=='__main__':main()
