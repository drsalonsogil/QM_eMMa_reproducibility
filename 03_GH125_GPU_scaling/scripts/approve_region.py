#!/usr/bin/env python3
"""Human chemistry validation checkpoint for each topology-derived QM model."""
import hashlib,json,sys,time
from pathlib import Path
if len(sys.argv)!=2:raise SystemExit('Usage: python3 scripts/approve_region.py MODEL')
root=Path(__file__).resolve().parents[1];model=sys.argv[1];region=root/'regions'/model
manifest=region/'region.json'
if not manifest.is_file():raise SystemExit(f'Unknown model: {model}')
x=json.loads(manifest.read_text());
for path,key in ((root/'inputs/gh125.prmtop','topology_sha256'),(root/'inputs/gh125_start.rst7','restart_sha256')):
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    if digest!=x[key]:raise SystemExit(f'Inputs changed since region generation: {path}; regenerate regions')
print('MODEL:',model)
print('REAL QM ATOMS:',x['n_real_qm_atoms'],'LINK BONDS:',x['n_link_atoms_predicted'],'TOTAL CENTERS:',x['n_electronic_centers_predicted'])
print('ASSUMED QM CHARGE:',x['qmcharge_assumed_formal'])
print('MASK:',x['qm_mask'])
print('SELECTED SIDECHAINS:', ', '.join(f"{r['name']}{r['index']}({r['sphere']})" for r in x['protein_sidechains']))
print('REVIEW: core chemical identity, binding contacts, assigned QM charge, Cα–Cβ cut/link placement, Amber link/charge redistribution.')
answer=input(f'Type exactly APPROVE {model} after inspecting chemistry/topology (or Ctrl+C): ').strip()
if answer!=f'APPROVE {model}':raise SystemExit('No approval written')
checksum=hashlib.sha256(manifest.read_bytes()).hexdigest()
(region/'APPROVED_REGION.txt').write_text(f'manifest_sha256={checksum}\nreviewed_utc={time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime())}\n')
print('Recorded approval; an edited mask/manifest automatically invalidates it.')
