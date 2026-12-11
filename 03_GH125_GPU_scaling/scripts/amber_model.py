#!/usr/bin/env python3
"""Small dependency-light AMBER prmtop / ASCII restart helper (not a topology editor)."""
from __future__ import annotations
import math,re
from pathlib import Path
import numpy as np

# Only these sections are needed to select QM atoms, determine covalent cuts,
# and identify residues. CMAP and other force-field parameters remain in the
# original prmtop, which is passed unchanged to AMBER for the actual simulation.
_REQUIRED_FLAGS = {
    'POINTERS', 'RESIDUE_POINTER', 'RESIDUE_LABEL', 'ATOM_NAME',
    'BONDS_INC_HYDROGEN', 'BONDS_WITHOUT_HYDROGEN',
}
_OPTIONAL_FLAGS = {'ATOMIC_NUMBER', 'MASS'}


def read_prmtop(path):
    """Read only topology/atom metadata from an AMBER prmtop.

    AMBER permits %COMMENT records between %FLAG and %FORMAT (common in
    CMAP-enabled protein topologies). Unneeded force-field parameter arrays
    are skipped instead of parsed; their original values remain untouched.
    Missing or malformed formats in required metadata still cause errors.
    """
    lines = Path(path).read_text().splitlines()
    out = {}
    i = 0
    while i < len(lines):
        line = lines[i].lstrip()
        if not line.startswith('%FLAG '):
            i += 1
            continue
        name = line.split(None, 1)[1].strip()
        i += 1

        # Find %FORMAT after any blank or %COMMENT lines, stopping at
        # the next %FLAG. This also tolerates unfamiliar optional flags.
        while i < len(lines):
            current = lines[i].lstrip()
            if not current or current.startswith('%COMMENT'):
                i += 1
                continue
            break
        has_format = i < len(lines) and lines[i].lstrip().startswith('%FORMAT(')
        if not has_format:
            if name in _REQUIRED_FLAGS:
                raise ValueError(f'Required AMBER topology flag {name} has no %FORMAT')
            # Skip an unneeded, non-standard/malformed optional section.
            while i < len(lines) and not lines[i].lstrip().startswith('%FLAG '):
                i += 1
            continue

        fmt = lines[i].lstrip()[len('%FORMAT('):].split(')', 1)[0].strip().replace(' ', '')
        i += 1
        # Skip data we do not use, including CMAP_PARAMETER_XX arrays.
        if name not in _REQUIRED_FLAGS | _OPTIONAL_FLAGS:
            while i < len(lines) and not lines[i].lstrip().startswith('%FLAG '):
                i += 1
            continue

        m = re.search(r'(\d+)([aAiIeEfFdD])(\d+)(?:\.\d+)?', fmt)
        if not m:
            if name in _REQUIRED_FLAGS:
                raise ValueError(f'Unsupported format for required {name}: {fmt}')
            continue
        typ = m.group(2).upper()
        width = int(m.group(3))
        if width < 1:
            raise ValueError(f'Invalid field width in {name}: {fmt}')
        vals = []
        while i < len(lines) and not lines[i].lstrip().startswith('%FLAG '):
            raw = lines[i]
            i += 1
            if raw.lstrip().startswith('%') or not raw.strip():
                continue
            for j in range(0, len(raw), width):
                field = raw[j:j + width]
                if not field.strip():
                    continue
                try:
                    if typ == 'A':
                        value = field.strip()
                    elif typ == 'I':
                        value = int(field)
                    else:
                        value = float(field.replace('D', 'E').replace('d', 'E'))
                except ValueError as exc:
                    raise ValueError(f'Invalid {name} value {field!r} using %FORMAT({fmt})') from exc
                vals.append(value)
        out[name] = vals

    missing = _REQUIRED_FLAGS - out.keys()
    if missing:
        raise ValueError(f'Missing required topology flags: {sorted(missing)}')
    return out

def topology(path):
    t=read_prmtop(path);nat=int(t['POINTERS'][0]);nres=int(t['POINTERS'][11])
    starts=[int(x)-1 for x in t['RESIDUE_POINTER']]
    if len(starts)!=nres or len(t['ATOM_NAME'])!=nat:raise ValueError('Topology length mismatch')
    rid=np.empty(nat,dtype=int)
    for i,start in enumerate(starts):rid[start:(starts[i+1] if i+1<nres else nat)]=i+1
    zs=t.get('ATOMIC_NUMBER')
    if zs and len(zs)==nat: heavy=np.array([z>1 for z in zs],dtype=bool)
    elif len(t.get('MASS',[]))==nat: heavy=np.array([m>2.5 for m in t['MASS']],dtype=bool)
    else: heavy=np.array([not name.lstrip('0123456789').startswith('H') for name in t['ATOM_NAME']],dtype=bool)
    edges=set()
    for key in ('BONDS_INC_HYDROGEN','BONDS_WITHOUT_HYDROGEN'):
        arr=t[key]
        for i in range(0,len(arr),3):
            x,y=int(arr[i])//3,int(arr[i+1])//3
            if x>=nat or y>=nat or x<0 or y<0:raise ValueError('Bond index out of range')
            edges.add(tuple(sorted((x,y))))
    adj=[set() for _ in range(nat)]
    for x,y in edges:adj[x].add(y);adj[y].add(x)
    return dict(raw=t,natom=nat,nres=nres,starts=starts,names=t['ATOM_NAME'],labels=t['RESIDUE_LABEL'],rid=rid,heavy=heavy,edges=sorted(edges),adj=adj)

def read_ascii_restart(path,natom):
    try: txt=Path(path).read_text()
    except UnicodeError:raise ValueError('NetCDF/binary restart not supported. Export ASCII restart with cpptraj.')
    lines=txt.splitlines()
    if len(lines)<3:raise ValueError('Restart too short')
    stated=int(lines[1].split()[0]);
    if stated!=natom:raise ValueError(f'Restart {stated} atoms, topology {natom}')
    values=[]
    for line in lines[2:]:
        # Amber ASCII restart uses 12-width floating point, generally also whitespace separated.
        parts=line.split()
        try:
            parsed=[float(part.replace('D','E')) for part in parts]
        except ValueError:
            # Standard ASCII AMBER rst7 may have adjacent signed F12.7 fields.
            parts=[line[i:i+12] for i in range(0,len(line),12)]
            try:parsed=[float(part.replace('D','E')) for part in parts if part.strip()]
            except ValueError:raise ValueError('Invalid numeric restart; is it a NetCDF restart?')
        values.extend(parsed)
    if len(values)<3*natom:raise ValueError('Restart coordinates truncated')
    coords=np.array(values[:3*natom]).reshape(natom,3)
    remain=values[3*natom:]
    if len(remain) not in (0,6,3*natom,3*natom+6):
        raise ValueError(f'Unexpected restart trailing coordinate values: {len(remain)}; inspect before use')
    has_vel=len(remain)>=3*natom
    box=np.array(remain[-6:]) if len(remain) in (6,3*natom+6) else None
    if box is not None and np.any(box[:3]<=0):raise ValueError('Nonpositive periodic box lengths')
    return coords,box,has_vel

def cell_from_box(box):
    if box is None:return None
    a,b,c,alpha,beta,gamma=map(float,box); ar,br,gr=np.deg2rad([alpha,beta,gamma]);cg=np.cos(gr);sg=np.sin(gr)
    if abs(sg)<1e-8:raise ValueError('Invalid gamma angle')
    va=np.array([a,0,0]);vb=np.array([b*cg,b*sg,0]);cx=c*np.cos(br);cy=c*(np.cos(ar)-np.cos(br)*cg)/sg
    cz2=c*c-cx*cx-cy*cy
    if cz2<=0:raise ValueError('Invalid cell geometry')
    vc=np.array([cx,cy,np.sqrt(cz2)])
    return np.array([va,vb,vc])

def min_distance(coords, idx_a,idx_b,cell=None):
    if not idx_a or not idx_b:return float('inf')
    a=coords[list(idx_a)];b=coords[list(idx_b)]
    best=float('inf')
    inv=np.linalg.inv(cell) if cell is not None else None
    for sub in np.array_split(a,max(1,math.ceil(len(a)/30))):
        delta=sub[:,None,:]-b[None,:,:]
        if cell is not None:
            frac=delta@inv; frac-=np.round(frac)
            # Truncated-octahedral Amber cells are tilted; component-wise
            # fractional wrapping alone is not always the closest image.
            ds=np.full(frac.shape[:-1],np.inf)
            for aa in (-1,0,1):
                for bb in (-1,0,1):
                    for cc in (-1,0,1):
                        shifted=(frac+np.array([aa,bb,cc]))@cell
                        ds=np.minimum(ds,np.sum(shifted**2,axis=2))
        else:
            ds=np.sum(delta**2,axis=2)
        best=min(best,float(np.min(ds)))
    return math.sqrt(best)

def mask_from_indices(indices):
    nums=sorted(i+1 for i in indices)
    ranges=[];start=end=nums[0]
    for x in nums[1:]:
        if x==end+1:end=x
        else:ranges.append(str(start) if start==end else f'{start}-{end}');start=end=x
    ranges.append(str(start) if start==end else f'{start}-{end}')
    return '@'+','.join(ranges)

def sidechain_atoms(t,residx):
    idxs=[i for i,r in enumerate(t['rid']) if r==residx]
    ca=next((i for i in idxs if t['names'][i]=='CA'),None)
    cb=next((i for i in idxs if t['names'][i]=='CB'),None)
    if ca is None or cb is None:return set()
    # Traverse the covalent branch from CB without entering CA or backbone atoms.
    out=set();queue=[cb]; banned={'N','C','O','OXT','CA','H','H1','H2','H3','HA','HA2','HA3'}
    while queue:
        i=queue.pop()
        if i in out:continue
        if int(t['rid'][i])!=residx or t['names'][i] in banned:continue
        out.add(i)
        queue.extend(j for j in t['adj'][i] if j not in out)
    # Exactly one expected covalent cut for a normal side-chain fragment: CA--CB.
    cuts=[(x,y) for x,y in t['edges'] if (x in out) != (y in out)]
    if len(cuts)!=1 or not ({t['names'][cuts[0][0]],t['names'][cuts[0][1]]}=={'CA','CB'}):return set()
    return out

