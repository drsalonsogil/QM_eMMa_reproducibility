#!/usr/bin/env python3
"""Compare SANDER force files for QM_eMMa and QUICK on common frames.
Interpretation: tiny-step force probes, nearly identical coordinates, not exact static-gradient jobs.
"""
from pathlib import Path
import sys,csv,re
import numpy as np

root=Path(sys.argv[1] if len(sys.argv)>1 else 'runs/quickmatch_forceprobes')

def read_forces(path):
    try:
        from scipy.io import netcdf_file
        with netcdf_file(str(path),mmap=False) as ds:
            keys=list(ds.variables)
            name=next((k for k in ('forces','force') if k in keys),None)
            if name is None:
                raise RuntimeError(f'{path}: expected forces/force variable; found {keys}')
            a=np.array(ds.variables[name][:],dtype=float)
    except (ImportError,ValueError,TypeError) as err:
        try:
            from netCDF4 import Dataset
        except ImportError as exc:
            raise RuntimeError('Install scipy or netCDF4 to read Amber NetCDF forces') from exc
        with Dataset(path) as ds:
            keys=list(ds.variables)
            name=next((k for k in ('forces','force') if k in keys),None)
            if name is None: raise RuntimeError(f'{path}: expected forces/force variable; found {keys}')
            a=np.asarray(ds.variables[name][:],dtype=float)
    if a.ndim==3: a=a[-1]
    if a.shape!=(9898,3):
        raise ValueError(f'Unexpected force shape: {a.shape} in {path}')
    return a

def energies(path):
    text=path.read_text(errors='replace')
    # Take the first actual energy sample rather than final AVERAGES and RMS tables.
    def value(key):
        m=re.search(r'(?m)^\s*'+re.escape(key)+r'\s*=\s*([+-]?\d+(?:\.\d+)?(?:[Ee][+-]?\d+)?)',text)
        return float(m.group(1)) if m else float('nan')
    qm=value('EXTERNESCF')
    if not np.isfinite(qm):qm=value('QUICKESCF')
    return value('EPtot'),qm

rows=[]
for label in ('000fs','050fs','100fs'):
    files={k:root/k/label/'forces.nc' for k in ('QM_eMMa','QUICK')}
    for p in files.values():
        if not p.is_file():raise SystemExit(f'Missing {p}')
    a=read_forces(files['QM_eMMa'])
    b=read_forces(files['QUICK'])
    d=b-a
    norms=np.linalg.norm(d,axis=1)
    ref=np.linalg.norm(a,axis=1)
    ep1,qm1=energies(root/'QM_eMMa'/label/'qmmm.out')
    ep2,qm2=energies(root/'QUICK'/label/'qmmm.out')
    record={'frame':label,'d_EPtot_kcalmol_QUICK_minus_QMEMMA':ep2-ep1,
            'd_QMterm_kcalmol_QUICK_minus_QMEMMA':qm2-qm1,
            'RMS_QM_force_vector_kcalmolA':float(np.sqrt(np.mean(norms[:22]**2))),
            'RMS_MM_force_vector_kcalmolA':float(np.sqrt(np.mean(norms[22:]**2))),
            'Max_QM_force_vector_kcalmolA':float(np.max(norms[:22])),
            'Max_MM_force_vector_kcalmolA':float(np.max(norms[22:])),
            'Relative_RMS_QM_force':float(np.sqrt(np.mean(norms[:22]**2))/np.sqrt(np.mean(ref[:22]**2))),
            'Relative_RMS_MM_force':float(np.sqrt(np.mean(norms[22:]**2))/np.sqrt(np.mean(ref[22:]**2)))}
    rows.append(record)
    print(record)
with (root/'force_comparison.csv').open('w',newline='') as f:
    writer=csv.DictWriter(f, fieldnames=rows[0].keys());writer.writeheader();writer.writerows(rows)
print(f'Report: {root / "force_comparison.csv"}')
