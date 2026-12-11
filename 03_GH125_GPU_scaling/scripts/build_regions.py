#!/usr/bin/env python3
"""Build nested GH125 QM regions from *actual* prmtop/restart and side-chain contacts.

The rules prioritize 1st (within 4 A of core) and 2nd sphere (within 4 A of 1st).
No chemical charge or link treatment is silently certified; each manifest requires review.
"""
import argparse,csv,json,sys,hashlib
from pathlib import Path
import numpy as np
from amber_model import topology,read_ascii_restart,cell_from_box,min_distance,mask_from_indices,sidechain_atoms

NEUTRAL={'ALA','VAL','LEU','ILE','PHE','TRP','TYR','SER','THR','ASN','GLN','MET','CYS','CYX','HID','HIE','HIS','ASH','GLH','LYN'}
CHARGE={'ASP':-1,'GLU':-1,'ARG':1,'LYS':1,'HIP':1,'HSP':1,'CYM':-1}
AA=NEUTRAL|set(CHARGE)|{'PRO','GLY'}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--prmtop',default='inputs/gh125.prmtop');p.add_argument('--restart',default='inputs/gh125_start.rst7')
    p.add_argument('--core',default='426,427',help='Topology residue indices 1-based; must match validated :426-427')
    p.add_argument('--core-charge',type=int,default=0)
    p.add_argument('--first-cutoff',type=float,default=4.0);p.add_argument('--second-cutoff',type=float,default=4.0)
    p.add_argument('--targets',default='70,95,120,150',help='Target electronic centers inclusive of link atoms')
    p.add_argument('--max-overshoot',type=int,default=15)
    p.add_argument('--out',default='regions')
    args=p.parse_args();t=topology(args.prmtop);coords,box,has_vel=read_ascii_restart(args.restart,t['natom'])
    if not has_vel:sys.exit('ERROR: start restart lacks velocities; 1 ps identical-microstate benchmark requires ntx=5 velocities')
    cell=cell_from_box(box);core_res={int(x) for x in args.core.split(',')};cores={i for i,r in enumerate(t['rid']) if int(r) in core_res}
    if not cores:sys.exit('No core atoms selected')
    coreheavy={x for x in cores if t['heavy'][x]}
    if not coreheavy:sys.exit('No core heavy atoms')
    cuts0=[(x,y) for x,y in t['edges'] if (x in cores)!=(y in cores)]
    if cuts0:sys.exit(f'CORE has {len(cuts0)} covalent QM/MM cuts: {cuts0[:10]}! Baseline no-link assumption failed; inspect topology and change core explicitly.')
    candidate={};excluded=[]
    for r,label in enumerate(t['labels'],start=1):
        if label not in AA or r in core_res:continue
        if label in ('PRO','GLY'):
            excluded.append((r,label,'proline ring / no sidechain anchor'));continue
        ids=sidechain_atoms(t,r)
        if not ids:
            excluded.append((r,label,'unsupported boundary (e.g. disulfide or missing CB)'));continue
        heavy=[i for i in ids if t['heavy'][i]]
        d0=min_distance(coords,coreheavy,heavy,cell)
        candidate[r]=dict(resid=r,resname=label,atoms=sorted(ids),heavy=heavy,nearest_core_A=d0)
    first={r for r,v in candidate.items() if v['nearest_core_A']<=args.first_cutoff}
    second={}
    for r,v in candidate.items():
        if r in first:continue
        ds=min((min_distance(coords,v['heavy'],candidate[f]['heavy'],cell) for f in first),default=float('inf'))
        if ds<=args.second_cutoff:second[r]=ds
    ranked=[]
    for r in sorted(first,key=lambda r:(candidate[r]['nearest_core_A'],r)):ranked.append((1,r,candidate[r]['nearest_core_A']))
    for r in sorted(second,key=lambda r:(second[r],candidate[r]['nearest_core_A'],r)):ranked.append((2,r,second[r]))
    o=Path(args.out);o.mkdir(parents=True,exist_ok=True)
    def model(ids):
        selected=set(cores)
        for r in ids:selected.update(candidate[r]['atoms'])
        cuts=[(x,y) for x,y in t['edges'] if (x in selected)!=(y in selected)]
        return selected,cuts
    selections=[('QM0_core',[])]
    chosen=[];targets=[int(x) for x in args.targets.split(',')]
    for target in targets:
        while ranked:
            sel,cut=model(chosen)
            if len(sel)+len(cut)>=target:break
            sphere,r,d=ranked.pop(0)
            newsel,newcuts=model(chosen+[r])
            if len(newsel)+len(newcuts) > max(targets)+args.max_overshoot:
                excluded.append((r,candidate[r]['resname'],'size would exceed maximum target'));continue
            chosen.append(r)
        sel,cut=model(chosen)
        if len(sel)+len(cut)>=target and (not selections or selections[-1][1]!=chosen):
            selections.append((f'QM{len(selections)}_{len(sel)+len(cut):03d}',chosen.copy()))
        elif not ranked:break
    rows=[];manifest={}
    for name,ids in selections:
        sel,cuts=model(ids)
        charge=args.core_charge+sum(CHARGE.get(candidate[r]['resname'],0) for r in ids)
        if len(sel)==0:raise ValueError('Empty selection')
        smask=mask_from_indices(sel)
        if len(smask)>2048:raise ValueError(f'AMBER mask for {name} unusually long; split/verify before use')
        folder=o/name;folder.mkdir(parents=True,exist_ok=True)
        selected_res=[dict(index=r,name=candidate[r]['resname'],sphere=(1 if r in first else 2),nearest_core_A=round(candidate[r]['nearest_core_A'],3)) for r in ids]
        dat=dict(model=name,core_residues=sorted(core_res),protein_sidechains=selected_res,qm_mask=smask,qmcharge_assumed_formal=charge,
            n_real_qm_atoms=len(sel),n_link_atoms_predicted=len(cuts),n_electronic_centers_predicted=len(sel)+len(cuts),
            qm_atom_indices_1based=sorted(x+1 for x in sel),qm_mm_cut_bonds_1based=[dict(qm=x+1,mm=y+1) if x in sel else dict(qm=y+1,mm=x+1) for x,y in cuts],
            selected_residue_count=len(ids),first_sphere_cutoff_A=args.first_cutoff,second_sphere_cutoff_A=args.second_cutoff,
            topology_sha256=hashlib.sha256(Path(args.prmtop).read_bytes()).hexdigest(),restart_sha256=hashlib.sha256(Path(args.restart).read_bytes()).hexdigest(),
            status='REVIEW_REQUIRED: validate chemistry, qmmask, formal charge, link atom and embedding before 1ps production')
        (folder/'region.json').write_text(json.dumps(dat,indent=2)+'\n')
        def write_input(nsteps,suffix):
            # Exact same electronic settings/thermostat/barostat/seed across scaling sizes.
            x=f'''GH125 QM_eMMa {name}, 300K NVT, {nsteps} x 1fs; PBE/def2-SVP
&cntrl
 imin=0, irest=1, ntx=5, nstlim={nsteps}, dt=0.001,
 ntb=1, ntp=0, ntt=3, gamma_ln=2.0, temp0=300.0, ig=71277,
 cut=10.0, ntc=1, ntf=1,
 ifqnt=1, ntpr=100, ntwx=1000, ntwr=1000, ioutfm=1,
/
&qmmm
 qmmask='{smask}', qmcharge={charge}, spin=1,
 qm_theory='EXTERN', qmmm_int=1, qmcut=10.0, qm_ewald=0,
 qmshake=0, lnk_method=1, adjust_q=2,
/
&tc
 method='pbe', basis='def2-svp',
/
'''
            (folder/f'{suffix}.in').write_text(x)
        write_input(20,'smoke');write_input(1000,'benchmark_1ps')
        rows.append(dict(model=name,real_qm_atoms=len(sel),predicted_link_atoms=len(cuts),predicted_electronic_centers=len(sel)+len(cuts),formal_charge_assumed=charge,selected_sidechains=';'.join(f"{candidate[r]['resname']}{r}" for r in ids),mask=smask))
        manifest[name]=dat
    with (o/'model_summary.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    (o/'selection_provenance.json').write_text(json.dumps(dict(parameters=vars(args),first_sphere_candidates=sorted(first),second_sphere_candidates=sorted(second),
         excluded=excluded,models=[x['model'] for x in rows],topology_atom_count=t['natom'],reference_has_velocities=has_vel,periodic_box=box.tolist() if box is not None else None),indent=2)+'\n')
    for row in rows:print(f"{row['model']:<17} QM real={row['real_qm_atoms']:3} links={row['predicted_link_atoms']:2} centers={row['predicted_electronic_centers']:3} charge={row['formal_charge_assumed']:+2} {row['selected_sidechains']}")
    if len(rows)==1:print('WARNING: No compatible interacting sidechains found at specified cutoffs; expand cutoff or inspect input geometry',file=sys.stderr)
    if second and not any(any(r not in first for r in ids) for _,ids in selections):
        print('WARNING: No 2nd-sphere side chain reached the planned QM-size range. Do not describe these models as including a second sphere.',file=sys.stderr)
    if max(x['predicted_electronic_centers'] for x in rows)<125:
        print('WARNING: Largest QM region is below 125 centers; adjust selection or explain limited range.',file=sys.stderr)
    print('Models are generated but require scientific validation before running.')
if __name__=='__main__':main()
