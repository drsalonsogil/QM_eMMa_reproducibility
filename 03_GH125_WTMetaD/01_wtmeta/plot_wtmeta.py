#!/usr/bin/env python3
import argparse
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt


def read_fields(path):
    fields=None; rows=[]
    with open(path) as f:
        for line in f:
            s=line.strip()
            if not s: continue
            if s.startswith('#! FIELDS'):
                fields=s.split()[2:]; continue
            if s.startswith('#'): continue
            if fields:
                p=s.split()
                if len(p)==len(fields): rows.append([float(x) for x in p])
    return fields, np.asarray(rows,float)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--colvar',default='COLVAR_QM_EMMA_PUCK')
    ap.add_argument('--fes',default='FES_QM_EMMA_PUCK.dat')
    ap.add_argument('--prefix',default='WTMETA_QM_EMMA')
    args=ap.parse_args()
    fields,a=read_fields(args.colvar)
    if a.size:
        t=a[:,fields.index('time')]; t=t-t[0]
        phi=np.degrees(a[:,fields.index('puck.phi')])
        theta=np.degrees(a[:,fields.index('puck.theta')])
        fig,ax=plt.subplots(figsize=(8,6))
        sc=ax.scatter(phi,theta,c=t,s=5)
        ax.set(xlabel='phi (degrees)',ylabel='theta (degrees)',title='qm_emma WT-MetaD puckering trajectory')
        ax.set_xlim(0,360); ax.set_ylim(0,180); ax.invert_yaxis()
        cb=fig.colorbar(sc,ax=ax); cb.set_label('MetaD elapsed time (ps)')
        fig.tight_layout(); fig.savefig(args.prefix+'_trajectory.png',dpi=220); plt.close(fig)
    fes=Path(args.fes)
    if fes.exists():
        dat=np.loadtxt(fes,comments='#')
        if dat.ndim==2 and dat.shape[1]>=3:
            ph=np.degrees(dat[:,0]); th=np.degrees(dat[:,1]); z=dat[:,2]
            ux=np.unique(ph); uy=np.unique(th)
            if len(ux)*len(uy)==len(dat):
                Z=z.reshape(len(ux),len(uy)).T
                fig,ax=plt.subplots(figsize=(8,6))
                cf=ax.contourf(ux,uy,Z,levels=30)
                ax.set(xlabel='phi (degrees)',ylabel='theta (degrees)',title='qm_emma WT-MetaD free-energy surface')
                ax.set_xlim(0,360); ax.set_ylim(0,180); ax.invert_yaxis()
                cb=fig.colorbar(cf,ax=ax); cb.set_label('Free energy (kcal/mol)')
                fig.tight_layout(); fig.savefig(args.prefix+'_FES.png',dpi=220); plt.close(fig)
if __name__=='__main__': main()
