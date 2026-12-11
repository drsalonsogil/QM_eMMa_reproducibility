#!/usr/bin/env python3
"""Pack completed 1-ps paired trajectories and common-geometry force probes for analysis."""
from pathlib import Path
import tarfile,re,sys
root=Path(__file__).resolve().parent.parent
sources={
    'QM_eMMa': root/'runs/bench1ps_D',
    'QUICK': root/'runs/bench1ps_QUICK',
}
for name,base in sources.items():
    out=base/'qmmm.out'
    if not out.is_file():raise SystemExit(f'Missing {name}: {out}')
    txt=out.read_text(errors='replace')
    steps=[int(x) for x in re.findall(r'\bNSTEP\s*=\s*(\d+)',txt)]
    if not steps or max(steps)<1000:
        raise SystemExit(f'{name} has not completed 1000 steps (found {max(steps) if steps else "none"})')
    print(name,'max step',max(steps))
archive=root/'QM_eMMa_vs_QUICK_1ps_plus_forceprobes.tar.gz'
if archive.exists():raise SystemExit(f'Refusing to overwrite {archive}')
files=[]
for base in sources.values():
    for fname in ['qmmm.in','qmmm.out','qmmm.mdinfo','start.rst7','end.rst7',
                  'trajectory.nc','walltime.json','input_hashes.sha256','run_metadata.txt',
                  '.qm_emma/metrics.csv','.qm_emma/metrics_checkpoint.csv','.qm_emma/daemon.log']:
        p=base/fname
        if p.is_file():files.append(p)
base=root/'runs/quickmatch_forceprobes'
if base.is_dir():
    for p in base.rglob('*'):
        if p.is_file() and p.suffix not in ('.tmp',):
            files.append(p)
files += [root/'qmmm/benchmark_1ps_QMEMMA.in',root/'qmmm/benchmark_1ps_QUICK.in']
with tarfile.open(archive,'w:gz') as tar:
    for p in sorted(set(files)):
        if p.is_file():tar.add(p,arcname=p.relative_to(root))
print('Archive:',archive,'size MB:',round(archive.stat().st_size/1024**2,2),'files:',len(set(files)))
