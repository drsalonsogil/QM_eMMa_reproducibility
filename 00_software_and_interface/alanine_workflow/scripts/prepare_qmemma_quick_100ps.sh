#!/usr/bin/env bash
# Prepare a matched 100 ps NVT benchmark on ACE-ALA-NME/TIP3P.
# No MD is launched here; existing runs are never changed.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$ROOT"
SOURCE="runs/equil_D/qmmm.in"
RESTART="runs/equil_D/end.rst7"
OUT_EMMA="qmmm/benchmark_100ps_QMEMMA.in"
OUT_QUICK="qmmm/benchmark_100ps_QUICK.in"
for f in "$SOURCE" "$RESTART" aa.prmtop classical/box_validated.ok scripts/run_qmmm.sh submit_gpu.slurm; do
  [[ -s "$f" ]] || { echo "Missing input: $f" >&2; exit 2; }
done
for f in "$OUT_EMMA" "$OUT_QUICK"; do
  [[ ! -e "$f" ]] || { echo "Refusing to overwrite: $f" >&2; exit 3; }
done
for d in runs/bench100_D runs/bench100_QUICK; do
  [[ ! -e "$d" ]] || { echo "Refusing to overwrite existing run: $d" >&2; exit 4; }
done
python3 - "$SOURCE" "$OUT_EMMA" "$OUT_QUICK" <<'PY'
import re, sys, pathlib
src, out_e, out_q = map(pathlib.Path, sys.argv[1:])
s=src.read_text()

def section(txt,name):
    m=re.search(r'(?im)^\s*&'+re.escape(name)+r'\s*\n(.*?)^\s*/\s*$',txt,flags=re.S|re.M)
    if not m: raise SystemExit(f'Missing &{name} in executed original: {src}')
    return m

def get(section,key):
    m=re.search(r'\b'+re.escape(key)+r'\s*=\s*([^,\n]+)',section,re.I)
    return m.group(1).strip().strip('"\'').lower() if m else None

def update(txt,name, values):
    m=section(txt,name)
    body=m.group(1)
    for key,value in values.items():
        pattern=r'(?i)\b'+re.escape(key)+r'\s*=\s*([^,\n]+)'
        if re.search(pattern,body):
            body,n=re.subn(pattern,f'{key}={value}',body,count=1)
            if n!=1: raise SystemExit(f'Failed to update {key}')
        else:
            body+=f' {key}={value},\n'
    return txt[:m.start(1)]+body+txt[m.end(1):]

ctrl=section(s,'cntrl').group(1)
qmmm=section(s,'qmmm').group(1)
tc=section(s,'tc').group(1)
for key,value in {'ntb':'1','ntp':'0','ntt':'3','ifqnt':'1','ntc':'1','ntf':'1'}.items():
    if get(ctrl,key)!=value: raise SystemExit(f'Unexpected equilibration input: &cntrl {key}={get(ctrl,key)} != {value}')
for key,value in {'qm_theory':'extern','qmmask':':1-3','qmcharge':'0','spin':'1','qmmm_int':'1','qmcut':'10.0','qm_ewald':'0'}.items():
    if get(qmmm,key)!=value: raise SystemExit(f'Unexpected &qmmm {key}={get(qmmm,key)} != {value}')
for key,value in {'method':'pbe','basis':'def2-svp'}.items():
    if get(tc,key)!=value: raise SystemExit(f'Unexpected &tc {key}={get(tc,key)} != {value}')
if re.search(r'\bplumed\s*=\s*1\b',s,re.I):
    raise SystemExit('Unexpected PLUMED in equilibrium input; will not perform a biased comparison')

s=update(s,'cntrl',{
    'imin':'0', 'irest':'1', 'ntx':'5', 'nstlim':'100000', 'dt':'0.001',
    'ntb':'1', 'ntp':'0', 'ntt':'3', 'gamma_ln':'2.0', 'temp0':'300.0',
    'ig':'14783', 'cut':'10.0', 'ntc':'1', 'ntf':'1',
    'ntpr':'1000', 'ntwx':'1000', 'ntwr':'10000', 'ioutfm':'1', 'ifqnt':'1',
})
s=update(s,'qmmm',{'qm_theory':"'EXTERN'",'qmmm_int':'1','qmcut':'10.0','qm_ewald':'0'})
s=s.replace('QM_eMMa ACE-ALA-NME PBE/def2-SVP NVT equil 5ps x0.5fs',
            'QM_eMMa vs QUICK 100 ps NVT | ACE-ALA-NME PBE/def2-SVP | engine QM_eMMa')
# Preserve &tc for the existing EXTERN runner; it is part of the working setup.
quick=update(s,'qmmm',{'qm_theory':"'quick'"})
quick=re.sub(r'(?im)^\s*&tc\s*\n.*?^\s*/\s*$',
             "&quick\n method='PBE', basis='def2-SVP', scf_cyc=200,\n/",quick, count=1,flags=re.S|re.M)
quick=quick.replace('engine QM_eMMa','engine QUICK')
assert quick.count('&quick')==1
assert 'qm_theory=\'quick\'' in quick
# For numerical comparisons, note QUICK and PySCF do not have equivalent grid controls.
for path,content in [(out_e,s),(out_q,quick)]:
    path.write_text(content)
    print('[CREATED]',path)
PY
printf '\n[INPUT RESTART] %s\n' "$RESTART"
sha256sum "$RESTART" aa.prmtop "$SOURCE" "$OUT_EMMA" "$OUT_QUICK"
cat <<'EOF'
[OK] Both benchmarks: 100000 steps x 1 fs, 300 K NVT, same seed 14783.
[OK] Same topology, restart (including velocities), cutoffs and QM region.
[NOTE] Distinct DFT grids / SCF numerical conventions are engine-specific.
EOF
