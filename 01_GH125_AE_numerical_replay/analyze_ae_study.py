#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np

HARTREE_TO_KCAL = 627.5094740631
BOHR_TO_ANG = 0.529177210903
FORCE_TO_KCAL_A = HARTREE_TO_KCAL / BOHR_TO_ANG
RNG = np.random.default_rng(20260902)


def q(x, p):
    x=np.asarray(x,float); x=x[np.isfinite(x)]
    return float(np.percentile(x,p)) if len(x) else None

def basic(x):
    x=np.asarray(x,float); x=x[np.isfinite(x)]
    if not len(x): return {k:None for k in ['n','mean','sd','median','p10','p25','p75','p90','p95','min','max']}
    return {
      'n':int(len(x)), 'mean':float(np.mean(x)), 'sd':float(np.std(x,ddof=1)) if len(x)>1 else 0.0,
      'median':float(np.median(x)), 'p10':q(x,10), 'p25':q(x,25), 'p75':q(x,75),
      'p90':q(x,90), 'p95':q(x,95), 'min':float(np.min(x)), 'max':float(np.max(x)),
    }

def bootstrap_ci(x, stat=np.median, nboot=10000):
    x=np.asarray(x,float); x=x[np.isfinite(x)]
    if len(x)<2: return [None,None]
    idx=RNG.integers(0,len(x),size=(nboot,len(x)))
    vals=np.apply_along_axis(stat,1,x[idx])
    return [float(np.percentile(vals,2.5)),float(np.percentile(vals,97.5))]

def signflip_p(diff, nperm=20000):
    d=np.asarray(diff,float); d=d[np.isfinite(d)]
    if len(d)==0: return None
    obs=abs(float(np.mean(d)))
    if np.allclose(d,0): return 1.0
    # Chunk to keep memory tiny.
    extreme=0; done=0
    chunk=1000
    while done<nperm:
        n=min(chunk,nperm-done)
        signs=RNG.choice((-1.0,1.0),size=(n,len(d)))
        vals=np.abs(np.mean(signs*d,axis=1))
        extreme += int(np.count_nonzero(vals >= obs-1e-15))
        done += n
    return float((extreme+1)/(nperm+1))

def centered_rms(x):
    x=np.asarray(x,float); x=x[np.isfinite(x)]
    if not len(x): return None
    y=x-np.mean(x)
    return float(np.sqrt(np.mean(y*y)))

def paired(records, key, field_cfg, field_A):
    by={(int(r['frame']),r['config']):r for r in records if r.get('analysis_frame') and r.get('converged')}
    out=[]
    for (frame,cfg),r in by.items():
        if cfg!=key: continue
        a=by.get((frame,'A'))
        if a is None: continue
        try: out.append((float(r[field_cfg]),float(a[field_A])))
        except (TypeError,ValueError): pass
    return np.asarray(out,float)

def write_csv(path, rows, fields):
    with Path(path).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore'); w.writeheader(); w.writerows(rows)

def fmt(x, nd=4):
    return 'n/a' if x is None else f'{x:.{nd}f}'


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('raw_json')
    ap.add_argument('--outdir',default='AE_analysis')
    a=ap.parse_args()
    raw=json.loads(Path(a.raw_json).read_text())
    out=Path(a.outdir); out.mkdir(parents=True,exist_ok=True)
    configs=raw['configs']; records=raw['rows']; frames=raw['frames']; warmup=int(raw['warmup'])
    analysis_records=[r for r in records if r.get('analysis_frame')]
    nframes=len({int(r['frame']) for r in analysis_records})

    # Per-config performance and accuracy.
    summary={}
    flat=[]
    for key,cfg in configs.items():
        rr=[r for r in analysis_records if r['config']==key]
        ok=[r for r in rr if r.get('converged')]
        perf={}
        for fld in ['cycles','scf_s','qm_grad_s','mm_grad_s','total_s','external_wall_s']:
            perf[fld]=basic([r[fld] for r in ok if r.get(fld) is not None])
        perf['scf_s_per_cycle']=basic([float(r['scf_s'])/float(r['cycles']) for r in ok if r.get('scf_s') is not None and r.get('cycles') not in (None,0)])
        fall=sum(bool(r.get('fallback')) for r in ok)
        conv_rate=len(ok)/len(rr) if rr else 0.0
        fallback_rate=fall/len(ok) if ok else None
        s={'label':cfg['label'],'conv_tol':cfg['conv_tol'],'grid_level':cfg['grid_level'],
           'n_frames':len(rr),'converged_frames':len(ok),'convergence_rate':conv_rate,
           'fallback_rate':fallback_rate,'performance':perf}

        if key=='A':
            accuracy={
              'dE_signed_mean_Eh':0.0,'dE_abs_median_Eh':0.0,'dE_abs_max_Eh':0.0,
              'dE_centered_rms_Eh':0.0,'dE_centered_rms_kcalmol':0.0,
              'qm_grad_rms_median_EhBohr':0.0,'qm_grad_rms_median_kcalmolA':0.0,
              'qm_grad_max_p95_EhBohr':0.0,'qm_grad_max_p95_kcalmolA':0.0,
              'qm_grad_max_max_EhBohr':0.0,
              'mm_grad_rms_median_EhBohr':0.0,'mm_grad_max_p95_EhBohr':0.0,
            }
        else:
            dz=[]
            for fr in frames:
                if int(fr['frame'])<warmup: continue
                z=fr['variants'].get(key,{})
                if 'dE_signed_Eh' in z: dz.append(z)
            dE=np.array([z['dE_signed_Eh'] for z in dz],float) if dz else np.array([])
            qr=np.array([z['qm_grad_rms_diff_EhBohr'] for z in dz],float) if dz else np.array([])
            qmax=np.array([z['qm_grad_max_diff_EhBohr'] for z in dz],float) if dz else np.array([])
            mr=np.array([z['mm_grad_rms_diff_EhBohr'] for z in dz],float) if dz else np.array([])
            mmax=np.array([z['mm_grad_max_diff_EhBohr'] for z in dz],float) if dz else np.array([])
            accuracy={
              'dE_signed_mean_Eh':float(np.mean(dE)) if len(dE) else None,
              'dE_signed_mean_kcalmol':float(np.mean(dE)*HARTREE_TO_KCAL) if len(dE) else None,
              'dE_abs_median_Eh':float(np.median(np.abs(dE))) if len(dE) else None,
              'dE_abs_max_Eh':float(np.max(np.abs(dE))) if len(dE) else None,
              'dE_centered_rms_Eh':centered_rms(dE),
              'dE_centered_rms_kcalmol':None if centered_rms(dE) is None else centered_rms(dE)*HARTREE_TO_KCAL,
              'qm_grad_rms_median_EhBohr':float(np.median(qr)) if len(qr) else None,
              'qm_grad_rms_median_kcalmolA':float(np.median(qr)*FORCE_TO_KCAL_A) if len(qr) else None,
              'qm_grad_rms_p95_EhBohr':q(qr,95),
              'qm_grad_max_p95_EhBohr':q(qmax,95),
              'qm_grad_max_p95_kcalmolA':None if q(qmax,95) is None else q(qmax,95)*FORCE_TO_KCAL_A,
              'qm_grad_max_max_EhBohr':float(np.max(qmax)) if len(qmax) else None,
              'mm_grad_rms_median_EhBohr':float(np.median(mr)) if len(mr) else None,
              'mm_grad_max_p95_EhBohr':q(mmax,95),
              'mm_grad_max_max_EhBohr':float(np.max(mmax)) if len(mmax) else None,
            }
        s['accuracy_vs_A']=accuracy

        # Paired timing relative to A.
        if key=='A':
            timing={'median_speedup_total_vs_A':1.0,'speedup_total_95ci':[1.0,1.0],
                    'mean_total_s_saved_vs_A':0.0,'total_saved_95ci':[0.0,0.0],
                    'percent_frames_faster':0.0,'paired_permutation_p':1.0,'cohen_dz_saved':0.0,
                    'median_cycles_change_vs_A':0.0}
        else:
            p=paired(analysis_records,key,'total_s','total_s')
            pc=paired(analysis_records,key,'cycles','cycles')
            if len(p):
                cfg_t=p[:,0]; A_t=p[:,1]; speed=A_t/cfg_t; saved=A_t-cfg_t
                sd=np.std(saved,ddof=1) if len(saved)>1 else 0.0
                timing={
                  'median_speedup_total_vs_A':float(np.median(speed)),
                  'speedup_total_95ci':bootstrap_ci(speed,np.median),
                  'mean_total_s_saved_vs_A':float(np.mean(saved)),
                  'median_total_s_saved_vs_A':float(np.median(saved)),
                  'total_saved_95ci':bootstrap_ci(saved,np.mean),
                  'percent_frames_faster':float(100*np.mean(saved>0)),
                  'paired_permutation_p':signflip_p(saved),
                  'cohen_dz_saved':None if sd==0 else float(np.mean(saved)/sd),
                  'median_cycles_change_vs_A':float(np.median(pc[:,0]-pc[:,1])) if len(pc) else None,
                  'corr_cycles_saved_vs_total_saved':None,
                }
                if len(pc)==len(saved) and len(saved)>2:
                    cyc_saved=pc[:,1]-pc[:,0]
                    if np.std(cyc_saved)>0 and np.std(saved)>0:
                        timing['corr_cycles_saved_vs_total_saved']=float(np.corrcoef(cyc_saved,saved)[0,1])
            else: timing={}
        s['timing_vs_A']=timing
        summary[key]=s

    # Accuracy gates: deliberately report two levels instead of pretending one
    # universal MD tolerance exists.
    gates={
      'ultra_strict': {
        'dE_centered_rms_Eh':1e-6,
        'qm_grad_rms_median_EhBohr':1e-6,
        'qm_grad_max_p95_EhBohr':1e-5,
        'mm_grad_rms_median_EhBohr':1e-7,
        'mm_grad_max_p95_EhBohr':1e-6,
      },
      'md_tight': {
        'dE_centered_rms_Eh':1e-5,
        'qm_grad_rms_median_EhBohr':1e-5,
        'qm_grad_max_p95_EhBohr':1e-4,
        'mm_grad_rms_median_EhBohr':1e-6,
        'mm_grad_max_p95_EhBohr':1e-5,
      }
    }
    recommendations={}
    for gname,lims in gates.items():
        passing=[]
        for key,s in summary.items():
            acc=s['accuracy_vs_A']
            good=s['convergence_rate']>=1.0-1e-12
            for fld,lim in lims.items():
                v=acc.get(fld); good=good and v is not None and v<=lim
            s.setdefault('accuracy_gates',{})[gname]=bool(good)
            if good: passing.append(key)
        if passing:
            best=min(passing,key=lambda k: summary[k]['performance']['total_s']['median'])
            recommendations[gname]={'passing':passing,'fastest_passing':best,
              'median_total_s':summary[best]['performance']['total_s']['median'],
              'median_speedup_vs_A':summary[best]['timing_vs_A'].get('median_speedup_total_vs_A',1.0)}
        else: recommendations[gname]={'passing':[],'fastest_passing':None}

    # Factor-effect decomposition using paired total/SCF times.
    effects=[
      ('B-A','Loosen SCF tolerance 1e-10 -> 1e-9 at grid 3','B','A'),
      ('C-A','Grid 3 -> 2 at strict 1e-10 tolerance','C','A'),
      ('D-C','Loosen SCF tolerance 1e-10 -> 1e-9 at grid 2','D','C'),
      ('D-B','Grid 3 -> 2 at 1e-9 tolerance','D','B'),
      ('E-D','Grid 2 -> 1 at 1e-9 tolerance','E','D'),
    ]
    by={(int(r['frame']),r['config']):r for r in analysis_records if r.get('converged')}
    factor=[]
    for code,label,target,base in effects:
        dt=[]; ds=[]; dc=[]
        for frame in sorted({k[0] for k in by}):
            t=by.get((frame,target)); b=by.get((frame,base))
            if not t or not b: continue
            dt.append(float(b['total_s'])-float(t['total_s']))
            ds.append(float(b['scf_s'])-float(t['scf_s']))
            dc.append(float(b['cycles'])-float(t['cycles']))
        factor.append({
          'effect':code,'description':label,'n':len(dt),
          'mean_total_s_saved':float(np.mean(dt)) if dt else None,
          'total_saved_95ci':bootstrap_ci(dt,np.mean) if dt else [None,None],
          'mean_scf_s_saved':float(np.mean(ds)) if ds else None,
          'median_cycles_saved':float(np.median(dc)) if dc else None,
          'percent_frames_total_faster':float(100*np.mean(np.asarray(dt)>0)) if dt else None,
          'paired_permutation_p_total':signflip_p(dt) if dt else None,
        })

    # Explicit 2x2 A-D factorial interaction. Positive means that loosening
    # the SCF tolerance saves more time at grid 2 than it does at grid 3.
    interaction=[]
    for frame in sorted({k[0] for k in by}):
        ra=by.get((frame,'A')); rb=by.get((frame,'B')); rc=by.get((frame,'C')); rd=by.get((frame,'D'))
        if not all((ra,rb,rc,rd)): continue
        tol_save_g3=float(ra['total_s'])-float(rb['total_s'])
        tol_save_g2=float(rc['total_s'])-float(rd['total_s'])
        interaction.append(tol_save_g2-tol_save_g3)
    factorial_interaction={
      'definition':'(C-D) - (A-B): extra total-time saving from loosening SCF tolerance when using grid 2 instead of grid 3',
      'n':len(interaction),
      'mean_interaction_s':float(np.mean(interaction)) if interaction else None,
      'median_interaction_s':float(np.median(interaction)) if interaction else None,
      'interaction_95ci':bootstrap_ci(interaction,np.mean) if interaction else [None,None],
      'paired_permutation_p':signflip_p(interaction) if interaction else None,
    }

    # nMM-change stratification for total speedup vs A.
    nmm_strata={}
    for key in configs:
        if key=='A': continue
        groups={'changed':[],'unchanged':[]}
        for frame in sorted({int(r['frame']) for r in analysis_records}):
            t=by.get((frame,key)); aa=by.get((frame,'A'))
            if not t or not aa: continue
            grp='changed' if (t.get('delta_n_mm') not in (None,0)) else 'unchanged'
            groups[grp].append(float(aa['total_s'])/float(t['total_s']))
        nmm_strata[key]={g:{'n':len(v),'median_speedup':float(np.median(v)) if v else None} for g,v in groups.items()}

    final={
      'study':'GH125 A-E SCF/grid study', 'warmup_frames_excluded':warmup,
      'analysis_frames':nframes, 'reference_config':'A', 'configs':configs,
      'summary':summary,'accuracy_gate_definitions':gates,'recommendations':recommendations,
      'factor_effects':factor,'factorial_interaction_A_to_D':factorial_interaction,'nmm_change_stratification':nmm_strata,
      'interpretation_notes':[
        'A is the current validated GPU4PySCF reference: conv_tol=1e-10, PySCF grid level 3.',
        'B uses conv_tol=1e-9, which gives a PySCF default orbital-gradient target near 3.2e-5; this is only approximately comparable to TeraChem convthre=3e-5, not mathematically identical.',
        'PySCF grid levels and TeraChem dftgrid integers are not one-to-one mappings; C-E test numerical sensitivity empirically on identical GH125 frames.',
        'Centered energy RMS removes a constant energy offset and therefore measures frame-to-frame relative-energy distortion, which is more relevant to dynamics than a constant shift.',
        'Force differences remain the primary numerical safety signal for an MD protocol change.',
        'This replay is a paired local numerical benchmark on a common A-generated trajectory; it does not by itself prove that a looser setting gives an indistinguishable long production trajectory. The fastest numerically safe candidate should next be validated in a short independent MD run.',
      ]
    }
    (out/'AE_summary.json').write_text(json.dumps(final,indent=2))

    # Compact config CSV.
    for key,s in summary.items():
        acc=s['accuracy_vs_A']; tim=s['timing_vs_A']; p=s['performance']
        flat.append({
          'config':key,'conv_tol':s['conv_tol'],'grid_level':s['grid_level'],
          'convergence_rate':s['convergence_rate'],'fallback_rate':s['fallback_rate'],
          'cycles_median':p['cycles']['median'],'scf_s_median':p['scf_s']['median'],
          'scf_s_per_cycle_median':p['scf_s_per_cycle']['median'],
          'qm_grad_s_median':p['qm_grad_s']['median'],'mm_grad_s_median':p['mm_grad_s']['median'],
          'total_s_median':p['total_s']['median'],
          'speedup_vs_A_median':tim.get('median_speedup_total_vs_A'),
          'speedup_ci_low':(tim.get('speedup_total_95ci') or [None,None])[0],
          'speedup_ci_high':(tim.get('speedup_total_95ci') or [None,None])[1],
          'dE_mean_kcalmol':acc.get('dE_signed_mean_kcalmol',0.0),
          'dE_centered_rms_kcalmol':acc.get('dE_centered_rms_kcalmol',0.0),
          'qm_grad_rms_med_kcalmolA':acc.get('qm_grad_rms_median_kcalmolA',0.0),
          'qm_grad_max_p95_kcalmolA':acc.get('qm_grad_max_p95_kcalmolA',0.0),
          'strict_pass':s['accuracy_gates']['ultra_strict'],'md_tight_pass':s['accuracy_gates']['md_tight'],
        })
    fields=list(flat[0])
    write_csv(out/'AE_config_summary.csv',flat,fields)
    write_csv(out/'AE_factor_effects.csv',factor,list(factor[0]))

    # Human-readable report.
    lines=[]
    lines += ['GH125 A-E SCF / DFT-grid benchmark','='*78,
              f'Captured frames: {raw["captured_frames"]}; warm-up excluded: {warmup}; analysis frames: {nframes}','']
    lines += ['CONFIGURATION SUMMARY', '-'*78,
              'Cfg  tol       grid  cycles  total(s)  speedup[A]  dErel_RMS(kcal/mol)  QMgrad_RMS(kcal/mol/A)  MD-tight']
    for r in flat:
        lines.append(f" {r['config']}  {r['conv_tol']:.0e}     {r['grid_level']:>1}    {fmt(r['cycles_median'],1):>5}   {fmt(r['total_s_median'],4):>8}    {fmt(r['speedup_vs_A_median'],4):>7}          {fmt(r['dE_centered_rms_kcalmol'],6):>10}              {fmt(r['qm_grad_rms_med_kcalmolA'],6):>10}       {str(r['md_tight_pass']):>5}")
    lines += ['', 'PAIRED PERFORMANCE EFFECTS','-'*78]
    for e in factor:
        ci=e['total_saved_95ci']
        lines.append(f"{e['effect']:4s} {e['description']}: mean total saved={fmt(e['mean_total_s_saved'],4)} s/frame (95% CI {fmt(ci[0],4)}..{fmt(ci[1],4)}), median cycles saved={fmt(e['median_cycles_saved'],2)}, p={fmt(e['paired_permutation_p_total'],5)}")
    lines += ['', 'A-D FACTORIAL INTERACTION','-'*78]
    ici=factorial_interaction['interaction_95ci']
    lines.append(f"Tolerance x grid interaction: mean={fmt(factorial_interaction['mean_interaction_s'],5)} s/frame (95% CI {fmt(ici[0],5)}..{fmt(ici[1],5)}), p={fmt(factorial_interaction['paired_permutation_p'],5)}")
    lines += ['', 'AUTOMATIC ACCURACY-GATED RECOMMENDATIONS','-'*78]
    for g,r in recommendations.items():
        lines.append(f"{g}: passing={','.join(r['passing']) if r['passing'] else 'none'}; fastest={r.get('fastest_passing')}; median speedup vs A={fmt(r.get('median_speedup_vs_A'),4)}")
    lines += ['', 'INTERPRETATION','-'*78]
    lines += ['- '+x for x in final['interpretation_notes']]
    lines += ['', 'Use AE_summary.json and AE_config_summary.csv for the quantitative decision; the automatic gates are deliberately conservative and are not universal physical laws.']
    (out/'AE_report.txt').write_text('\n'.join(lines)+'\n')

    # Optional plots; analysis still succeeds without matplotlib.
    try:
        import matplotlib.pyplot as plt
        cfgs=list(configs)
        vals=[]
        for k in cfgs:
            vals.append([float(r['total_s']) for r in analysis_records if r['config']==k and r.get('converged')])
        fig=plt.figure(figsize=(8,5)); ax=fig.add_subplot(111); ax.boxplot(vals,labels=cfgs,showfliers=False)
        ax.set_xlabel('Configuration'); ax.set_ylabel('Total electronic evaluation time (s)'); ax.set_title('GH125 A-E timing distribution')
        fig.tight_layout(); fig.savefig(out/'AE_total_time_boxplot.png',dpi=180); plt.close(fig)

        vals=[]
        for k in cfgs:
            vals.append([float(r['cycles']) for r in analysis_records if r['config']==k and r.get('converged')])
        fig=plt.figure(figsize=(8,5)); ax=fig.add_subplot(111); ax.boxplot(vals,labels=cfgs,showfliers=False)
        ax.set_xlabel('Configuration'); ax.set_ylabel('SCF cycles'); ax.set_title('GH125 A-E SCF-cycle distribution')
        fig.tight_layout(); fig.savefig(out/'AE_cycles_boxplot.png',dpi=180); plt.close(fig)

        xs=[]; ys=[]; labs=[]
        for r in flat[1:]:
            xs.append(r['speedup_vs_A_median']); ys.append(r['qm_grad_rms_med_kcalmolA']); labs.append(r['config'])
        fig=plt.figure(figsize=(7,5)); ax=fig.add_subplot(111); ax.scatter(xs,ys)
        for x,y,l in zip(xs,ys,labs): ax.annotate(l,(x,y),xytext=(4,4),textcoords='offset points')
        ax.set_xlabel('Median total speedup vs A'); ax.set_ylabel('Median QM gradient RMS difference (kcal mol$^{-1}$ Å$^{-1}$)'); ax.set_title('Performance / force-accuracy tradeoff')
        fig.tight_layout(); fig.savefig(out/'AE_accuracy_speedup.png',dpi=180); plt.close(fig)
    except Exception as exc:
        (out/'PLOTS_SKIPPED.txt').write_text(f'Plot generation skipped: {type(exc).__name__}: {exc}\n')

    print((out/'AE_report.txt').read_text())
    print(f'Wrote analysis to {out.resolve()}')

if __name__=='__main__': main()
