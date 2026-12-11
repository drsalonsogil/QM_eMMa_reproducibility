"""Fast offline test: toy AMBER topology and physical coordinates; not a QM_eMMa simulation."""
import sys,subprocess,tempfile,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from amber_model import read_prmtop,topology,read_ascii_restart

def flag(name,values,fmt):
    import re
    m=re.fullmatch(r'(\d+)[a-zA-Z](\d+)(?:\.\d+)?',fmt)
    width=int(m.group(2));num=int(m.group(1));s=f'%FLAG {name}\n%FORMAT({fmt})\n'
    for i,x in enumerate(values):
        s+=(f'{x:<{width}}' if 'a' in fmt.lower() else f'{x:>{width}}')
        if (i+1)%num==0:s+='\n'
    if len(values)%num:s+='\n'
    return s

def run():
    with tempfile.TemporaryDirectory() as d:
        d=Path(d); t=Path(__file__).resolve().parents[1];atoms=['C1','O1','H1','C1','O1','H1','N','CA','CB','OG','HG','N','CA','CB','CG','HG']
        labels=['ROH','0MA','SER','THR']
        starts=[1,4,7,12];ptr=[0]*31;ptr[0]=len(atoms);ptr[11]=len(labels)
        edges=[(0,1),(1,2),(3,4),(4,5),(6,7),(7,8),(8,9),(9,10),(11,12),(12,13),(13,14),(14,15)]
        bond_trip=[]
        for i,j in edges:bond_trip.extend([3*i,3*j,1])
        # Use no hydrogen bonds separately for this synthetic case; production uses both arrays.
        content='%VERSION  VERSION_STAMP = V0001.000  DATE = 01/01/00\n'
        content+=flag('POINTERS',ptr,'10I8')
        content+=flag('ATOM_NAME',atoms,'20a4')
        content+=flag('RESIDUE_LABEL',labels,'20a4')
        content+=flag('RESIDUE_POINTER',starts,'10I8')
        content+=flag('MASS',[12 if x.startswith('C') else (16 if x.startswith('O') else (14 if x.startswith('N') else 1)) for x in atoms],'5E16.8')
        content+=flag('BONDS_INC_HYDROGEN',[],'10I8')
        content+=flag('BONDS_WITHOUT_HYDROGEN',bond_trip,'10I8')
        (d/'toy.prmtop').write_text(content)
        xyz=[(0,0,0),(1,0,0),(1.3,0,0),(1,1,0),(1,2,0),(1,3,0),
             (3.0,0,0),(3.5,0,0),(3.8,0,0),(4.4,0,0),(4.5,0,0),
             (7.2,0,0),(7.5,0,0),(7.7,0,0),(8.2,0,0),(8.5,0,0)]
        vals=[x for pt in xyz for x in pt]+[0.0]*3*len(xyz)+[30.,30.,30.,90.,90.,90.]
        with (d/'toy.rst7').open('w') as f:
            f.write('Synthetic GH125 toy\n%5d  0.0000000\n'%len(atoms))
            for i in range(0,len(vals),6):f.write(''.join(f'{v:12.7f}' for v in vals[i:i+6])+'\n')
        p=subprocess.run([sys.executable,str(t/'scripts/build_regions.py'),'--prmtop',str(d/'toy.prmtop'),'--restart',str(d/'toy.rst7'),'--core','1,2','--targets','8,12','--first-cutoff','4','--second-cutoff','4','--out',str(d/'regions')],capture_output=True,text=True)
        assert p.returncode==0,(p.stderr,p.stdout)
        models=list((d/'regions').glob('QM*/region.json'))
        assert len(models)>=2,p.stdout
        for m in models:
            x=json.loads(m.read_text())
            assert x['n_electronic_centers_predicted']==x['n_real_qm_atoms']+x['n_link_atoms_predicted']
            assert x['n_link_atoms_predicted']>=0
        x=json.loads((d/'regions/QM0_core/region.json').read_text())
        assert x['n_link_atoms_predicted']==0
        print('PASS: synthetic topology/restart parsed, nested masks generated, core no-link validated')
        print(p.stdout)
if __name__=='__main__':run()
