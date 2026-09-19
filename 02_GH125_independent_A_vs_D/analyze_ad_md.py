#!/usr/bin/env python3
import argparse, csv, json, math, re
from pathlib import Path
import numpy as np

RNG=np.random.default_rng(20260902)


def stats(x):
    x=np.asarray(x,float); x=x[np.isfinite(x)]
    if len(x)==0: return {k:None for k in ('n','mean','sd','median','p05','p25','p75','p95','min','max')}
    return {
      'n':int(len(x)), 'mean':float(np.mean(x)), 'sd':float(np.std(x,ddof=1)) if len(x)>1 else 0.0,
      'median':float(np.median(x)), 'p05':float(np.percentile(x,5)), 'p25':float(np.percentile(x,25)),
      'p75':float(np.percentile(x,75)), 'p95':float(np.percentile(x,95)),
      'min':float(np.min(x)), 'max':float(np.max(x))}


def bootstrap_ci(x, stat=np.mean, nboot=5000):
    x=np.asarray(x,float); x=x[np.isfinite(x)]
    if len(x)<2: return [None,None]
    idx=RNG.integers(0,len(x),size=(nboot,len(x)))
    vals=np.apply_along_axis(stat,1,x[idx])
    return [float(np.percentile(vals,2.5)),float(np.percentile(vals,97.5))]


def block_bootstrap_mean_diff(a,b,block=5,nboot=5000):
    a=np.asarray(a,float); b=np.asarray(b,float)
    n=min(len(a),len(b)); a=a[:n]; b=b[:n]
    ok=np.isfinite(a)&np.isfinite(b); a=a[ok]; b=b[ok]; n=len(a)
    if n<2: return [None,None]
    d=a-b
    block=max(1,min(int(block),n)); starts=np.arange(0,n,block)
    blocks=[d[s:min(s+block,n)] for s in starts]
    vals=[]
    for _ in range(nboot):
        parts=[]
        while sum(len(x) for x in parts)<n:
            parts.append(blocks[int(RNG.integers(0,len(blocks)))])
        vals.append(np.mean(np.concatenate(parts)[:n]))
    return [float(np.percentile(vals,2.5)),float(np.percentile(vals,97.5))]


def wasserstein_equal(a,b):
    a=np.asarray(a,float); b=np.asarray(b,float)
    a=a[np.isfinite(a)]; b=b[np.isfinite(b)]
    if not len(a) or not len(b): return None
    n=max(len(a),len(b)); q=(np.arange(n)+0.5)/n
    qa=np.quantile(a,q); qb=np.quantile(b,q)
    return float(np.mean(np.abs(qa-qb)))


def ks_stat(a,b):
    a=np.sort(np.asarray(a,float)); b=np.sort(np.asarray(b,float))
    a=a[np.isfinite(a)]; b=b[np.isfinite(b)]
    if not len(a) or not len(b): return None
    x=np.sort(np.unique(np.concatenate([a,b])))
    ca=np.searchsorted(a,x,side='right')/len(a)
    cb=np.searchsorted(b,x,side='right')/len(b)
    return float(np.max(np.abs(ca-cb)))


def smd(a,b):
    a=np.asarray(a,float); b=np.asarray(b,float)
    a=a[np.isfinite(a)]; b=b[np.isfinite(b)]
    if len(a)<2 or len(b)<2: return None
    sp=np.sqrt((np.var(a,ddof=1)+np.var(b,ddof=1))/2)
    return float((np.mean(b)-np.mean(a))/sp) if sp>0 else 0.0


def corr(a,b):
    a=np.asarray(a,float); b=np.asarray(b,float); n=min(len(a),len(b)); a=a[:n]; b=b[:n]
    ok=np.isfinite(a)&np.isfinite(b); a=a[ok]; b=b[ok]
    if len(a)<3 or np.std(a)==0 or np.std(b)==0: return None
    return float(np.corrcoef(a,b)[0,1])


def wrap_pi(x): return (np.asarray(x)+np.pi)%(2*np.pi)-np.pi

def circ_mean(x):
    z=np.mean(np.exp(1j*np.asarray(x,float))); return float(np.angle(z))
def circ_R(x):
    z=np.mean(np.exp(1j*np.asarray(x,float))); return float(abs(z))


def parse_mdout(path):
    text=Path(path).read_text(errors='replace')
    rows=[]; cur=None
    for raw in text.splitlines():
        if 'NSTEP' in raw and 'TIME(PS)' in raw and 'TEMP(K)' in raw:
            m=re.search(r'NSTEP\s*=\s*(\d+).*?TIME\(PS\)\s*=\s*([-+0-9.Ee]+).*?TEMP\(K\)\s*=\s*([-+0-9.Ee]+)',raw)
            if m:
                if cur: rows.append(cur)
                cur={'step':int(m.group(1)),'time_ps':float(m.group(2)),'TEMP':float(m.group(3))}
        if cur is not None:
            for key in ('Etot','EKtot','EPtot','EXTERNESCF'):
                m=re.search(r'\b'+re.escape(key)+r'\s*=\s*([-+0-9.Ee]+)',raw)
                if m: cur[key]=float(m.group(1))
    if cur: rows.append(cur)
    # remove duplicated step blocks if any
    ded={r['step']:r for r in rows}; rows=[ded[k] for k in sorted(ded)]
    all_timing=re.findall(r'Average timings for all steps:.*?Per Step\(ms\)\s*=\s*([0-9.]+).*?ps/day\s*=\s*([0-9.]+)',text,re.S)
    per_ms=psday=None
    if all_timing:
        per_ms=float(all_timing[-1][0]); psday=float(all_timing[-1][1])
    return {'rows':rows,'text':text,'per_step_ms':per_ms,'ps_day':psday,'sander_bomb':'SANDER BOMB' in text,'nan':bool(re.search(r'\bnan\b',text,re.I))}


def parse_plumed(path):
    fields=None; arr=[]
    for raw in Path(path).read_text(errors='replace').splitlines():
        s=raw.strip()
        if s.startswith('#! FIELDS'): fields=s.split()[2:]
        elif s and not s.startswith('#'):
            try: arr.append([float(x) for x in s.split()])
            except ValueError: pass
    a=np.asarray(arr,float) if arr else np.empty((0,0))
    return fields,a


def parse_rms(path):
    vals=[]
    p=Path(path)
    if not p.exists(): return np.asarray(vals,float)
    for raw in p.read_text(errors='replace').splitlines():
        s=raw.strip()
        if not s or s.startswith('#'): continue
        try: vals.append(float(s.split()[-1]))
        except Exception: pass
    return np.asarray(vals,float)


def metric_rows(metrics):
    x=json.loads(Path(metrics).read_text()); return x, x.get('rows',[])


def perf_summary(payload,rows,wall,dt=0.001):
    def vals(k): return np.array([float(r[k]) for r in rows if r.get(k) is not None],float)
    n=len(rows)
    out={'requests':n,'settings':payload.get('settings',{}),'fallback_count':sum(bool(r.get('fallback_used')) for r in rows)}
    for k in ('scf_cycles','scf_s','qm_grad_s','mm_grad_s','compute_total_s','daemon_request_total_s','parse_input_s','mf_setup_s'):
        out[k]=stats(vals(k))
    out['n_mm']=stats(vals('n_mm'))
    out['wall_s']=wall
    out['wall_s_per_step']=wall/n if n else None
    out['wall_ps_day']=(n*dt/wall)*86400 if wall and n else None
    return out


def compare_scalar(a,b,block):
    a=np.asarray(a,float); b=np.asarray(b,float); n=min(len(a),len(b)); a=a[:n]; b=b[:n]
    return {
      'A':stats(a),'D':stats(b),'D_minus_A_mean':float(np.mean(b-a)) if n else None,
      'D_minus_A_mean_block95ci':block_bootstrap_mean_diff(b,a,block=block) if n else [None,None],
      'standardized_mean_difference_D_minus_A':smd(a,b),
      'wasserstein':wasserstein_equal(a,b),'ks_D':ks_stat(a,b),
      'paired_rmse':float(np.sqrt(np.mean((b-a)**2))) if n else None,
      'correlation_full':corr(a,b),
    }


def write_csv(path,rows):
    if not rows: return
    fields=[]
    for r in rows:
        for k in r:
            if k not in fields: fields.append(k)
    with Path(path).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore'); w.writeheader(); w.writerows(rows)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--a-dir',required=True); ap.add_argument('--d-dir',required=True)
    ap.add_argument('--struct-dir',required=True); ap.add_argument('--ae-reference',required=True)
    ap.add_argument('--outdir',required=True)
    a=ap.parse_args(); A=Path(a.a_dir); D=Path(a.d_dir); out=Path(a.outdir); out.mkdir(parents=True,exist_ok=True)

    metaA=json.loads((A/'run_metadata.json').read_text()); metaD=json.loads((D/'run_metadata.json').read_text())
    mdA=parse_mdout(A/'GH125_A.out'); mdD=parse_mdout(D/'GH125_D.out')
    payA, rowsA=metric_rows(A/'engine_metrics.json'); payD, rowsD=metric_rows(D/'engine_metrics.json')
    perfA=perf_summary(payA,rowsA,float(metaA['wall_s'])); perfD=perf_summary(payD,rowsD,float(metaD['wall_s']))

    n=min(len(rowsA),len(rowsD))
    paired_perf={}
    for k in ('scf_cycles','scf_s','qm_grad_s','mm_grad_s','compute_total_s','daemon_request_total_s'):
        aa=np.array([float(r[k]) for r in rowsA[:n]],float); dd=np.array([float(r[k]) for r in rowsD[:n]],float)
        save=aa-dd
        paired_perf[k]={
          'mean_A_minus_D':float(np.mean(save)),'median_A_minus_D':float(np.median(save)),
          'mean_saved_95ci':bootstrap_ci(save,np.mean),
          'percent_D_faster':float(100*np.mean(save>0)),
          'median_speedup_A_over_D':float(np.median(aa/dd))}

    thermo={}; thermo_csv=[]
    mapA={r['step']:r for r in mdA['rows']}; mapD={r['step']:r for r in mdD['rows']}; common=sorted(set(mapA)&set(mapD))
    for key in ('TEMP','Etot','EKtot','EPtot','EXTERNESCF'):
        va=np.array([mapA[s].get(key,np.nan) for s in common],float); vd=np.array([mapD[s].get(key,np.nan) for s in common],float)
        c=compare_scalar(va,vd,block=5)
        # centered fluctuation distance is more interpretable for large energies
        c['centered_wasserstein']=wasserstein_equal(va-np.nanmean(va),vd-np.nanmean(vd))
        thermo[key]=c
        thermo_csv.append({'quantity':key,'A_mean':c['A']['mean'],'D_mean':c['D']['mean'],'A_sd':c['A']['sd'],'D_sd':c['D']['sd'],
                           'D_minus_A_mean':c['D_minus_A_mean'],'ci_low':c['D_minus_A_mean_block95ci'][0],'ci_high':c['D_minus_A_mean_block95ci'][1],
                           'smd':c['standardized_mean_difference_D_minus_A'],'wasserstein':c['wasserstein'],'centered_wasserstein':c['centered_wasserstein'],'ks_D':c['ks_D']})

    # PLUMED CVs, sampled every MD step.
    pfieldsA,pa=parse_plumed(A/'PUCK_QMMM_NVT1000_DMREUSE'); pfieldsD,pd=parse_plumed(D/'PUCK_QMMM_NVT1000_DMREUSE')
    rfieldsA,ra=parse_plumed(A/'REACTION_QMMM_NVT1000_DMREUSE'); rfieldsD,rd=parse_plumed(D/'REACTION_QMMM_NVT1000_DMREUSE')
    cvs={}; cv_csv=[]
    def add_cv(name,va,vd,kind='linear'):
        va=np.asarray(va,float); vd=np.asarray(vd,float); n=min(len(va),len(vd)); va=va[:n]; vd=vd[:n]
        if kind=='angle':
            ma,md=circ_mean(va),circ_mean(vd); dm=float(wrap_pi(md-ma))
            rot=ma
            aw=wrap_pi(va-rot); dw=wrap_pi(vd-rot)
            early=min(n,100)
            res={'kind':'periodic_angle','A_circular_mean':ma,'D_circular_mean':md,'circular_mean_diff_D_minus_A':dm,
                 'A_resultant_length':circ_R(va),'D_resultant_length':circ_R(vd),
                 'rotated_wasserstein':wasserstein_equal(aw,dw),
                 'paired_angular_rmse_first100':float(np.sqrt(np.mean(wrap_pi(vd[:early]-va[:early])**2))) if early else None,
                 'correlation_cos_full':corr(np.cos(va),np.cos(vd)),'correlation_sin_full':corr(np.sin(va),np.sin(vd))}
            cvs[name]=res
            cv_csv.append({'cv':name,'kind':kind,'A_mean':ma,'D_mean':md,'difference':dm,'wasserstein':res['rotated_wasserstein'],'early_rmse':res['paired_angular_rmse_first100']})
        else:
            res=compare_scalar(va,vd,block=50); early=min(n,100)
            res['paired_rmse_first100']=float(np.sqrt(np.mean((vd[:early]-va[:early])**2))) if early else None
            res['correlation_first100']=corr(va[:early],vd[:early]) if early>=3 else None
            cvs[name]=res
            cv_csv.append({'cv':name,'kind':kind,'A_mean':res['A']['mean'],'D_mean':res['D']['mean'],'difference':res['D_minus_A_mean'],
                           'wasserstein':res['wasserstein'],'ks_D':res['ks_D'],'smd':res['standardized_mean_difference_D_minus_A'],
                           'early_rmse':res['paired_rmse_first100'],'corr_first100':res['correlation_first100'],'corr_full':res['correlation_full']})
    if pa.size and pd.size:
        f=pfieldsA or ['time','puck.phi','puck.theta','puck.amplitude']
        idx={x:i for i,x in enumerate(f)}
        add_cv('puck.phi',pa[:,idx.get('puck.phi',1)],pd[:,idx.get('puck.phi',1)],'angle')
        add_cv('puck.theta',pa[:,idx.get('puck.theta',2)],pd[:,idx.get('puck.theta',2)])
        add_cv('puck.amplitude',pa[:,idx.get('puck.amplitude',3)],pd[:,idx.get('puck.amplitude',3)])
    if ra.size and rd.size:
        f=rfieldsA or ['time','d1','d2','d3']; idx={x:i for i,x in enumerate(f)}
        names=[x for x in f if x!='time']
        for j,name in enumerate(names,1): add_cv(name,ra[:,idx.get(name,j)],rd[:,idx.get(name,j)])

    S=Path(a.struct_dir)
    structural={}
    for name in ('CA','QM'):
        xa=parse_rms(S/f'A_{name}_RMSD.dat'); xd=parse_rms(S/f'D_{name}_RMSD.dat')
        structural[f'{name}_rmsd_to_start']=compare_scalar(xa,xd,block=2)
        fp=parse_rms(S/f'FINAL_{name}_A_vs_D.dat')
        structural[f'final_A_vs_D_{name}_rmsd_Ang']=float(fp[-1]) if len(fp) else None

    ae=json.loads(Path(a.ae_reference).read_text())
    wall_speedup=float(metaA['wall_s'])/float(metaD['wall_s'])
    tempA=thermo.get('TEMP',{}).get('A',{}).get('mean'); tempD=thermo.get('TEMP',{}).get('D',{}).get('mean')
    fallA=perfA['fallback_count']/max(1,perfA['requests']); fallD=perfD['fallback_count']/max(1,perfD['requests'])
    hard={
      'prior_same_frame_force_gate_D_md_tight':bool(ae.get('D_vs_A',{}).get('md_tight_pass')),
      'A_completed_1000':max(mapA,default=0)>=1000,
      'D_completed_1000':max(mapD,default=0)>=1000,
      'A_no_nan_or_bomb':not(mdA['nan'] or mdA['sander_bomb']),
      'D_no_nan_or_bomb':not(mdD['nan'] or mdD['sander_bomb']),
      'D_wall_speedup_ge_1p05':wall_speedup>=1.05,
      'D_fallback_rate_le_1pct':fallD<=0.01,
      'mean_temperatures_285_315K':bool(tempA is not None and tempD is not None and 285<=tempA<=315 and 285<=tempD<=315),
      'mean_temperature_difference_le_5K':bool(tempA is not None and tempD is not None and abs(tempD-tempA)<=5),
    }
    hard_pass=all(hard.values())

    # Gross-discrepancy screen only; trajectory divergence is expected in MD.
    supportive={}
    for key,v in cvs.items():
        if key=='puck.phi': supportive[key]=abs(v.get('circular_mean_diff_D_minus_A',0))<=0.50
        elif 'amplitude' in key: supportive[key]=(v.get('wasserstein') is not None and v['wasserstein']<=0.08)
        elif key=='puck.theta': supportive[key]=(v.get('wasserstein') is not None and v['wasserstein']<=0.25)
        else: supportive[key]=(v.get('wasserstein') is not None and v['wasserstein']<=0.20)
    for name in ('CA','QM'):
        v=structural.get(f'{name}_rmsd_to_start',{})
        supportive[f'{name}_rmsd_mean_difference_le_0p3A']=abs(v.get('D_minus_A_mean') or 0)<=0.30
    support_pass=all(supportive.values()) if supportive else False

    if hard_pass and support_pass:
        recommendation='PROMOTE_D_AS_GH125_DEFAULT_WITH_A_RETAINED_AS_REFERENCE_FALLBACK'
    elif hard_pass:
        recommendation='D_PASSES_HARD_GATE_BUT_EXTEND_DYNAMIC_VALIDATION_BEFORE_DEFAULT'
    else:
        recommendation='DO_NOT_PROMOTE_D_YET'

    result={
      'study':'GH125 paired A vs D NVT1000 default gate','A':{'conv_tol':1e-10,'grid_level':3},'D':{'conv_tol':1e-9,'grid_level':2},
      'same_restart':True,'same_mdin':True,'same_thermostat_seed':71277,'previous_AE_evidence':ae,
      'performance':{'A':perfA,'D':perfD,'wall_speedup_D_over_A':wall_speedup,'paired_step_metrics':paired_perf},
      'thermodynamics':thermo,'CVs':cvs,'structural_RMSD':structural,
      'hard_gate':hard,'hard_gate_pass':hard_pass,'supportive_similarity_screen':supportive,'supportive_screen_pass':support_pass,
      'recommendation':recommendation,
      'interpretation_notes':[
        'A and D start from the same coordinate restart, use the same positive Langevin seed, and use identical MD/QM-MM inputs except conv_tol/grid_level.',
        'Because A and D use slightly different forces, deterministic trajectory separation is expected; late-time frame-by-frame coordinate equality is not a valid requirement.',
        'The same-frame A-E replay is the primary force/energy-accuracy test. This paired MD test asks whether D remains stable, faster, and statistically consistent in thermodynamic/CV/structural observables.',
        'The supportive similarity thresholds are screening heuristics, not universal physical laws. A failure there should trigger a longer or replicated validation rather than automatic rejection.',
      ]}
    (out/'AD_summary.json').write_text(json.dumps(result,indent=2))
    write_csv(out/'AD_thermo_summary.csv',thermo_csv); write_csv(out/'AD_CV_summary.csv',cv_csv)
    perf_rows=[]
    for label,p in [('A',perfA),('D',perfD)]:
        perf_rows.append({'branch':label,'conv_tol':1e-10 if label=='A' else 1e-9,'grid_level':3 if label=='A' else 2,
                          'wall_s':p['wall_s'],'wall_s_per_step':p['wall_s_per_step'],'wall_ps_day':p['wall_ps_day'],
                          'cycles_median':p['scf_cycles']['median'],'scf_s_median':p['scf_s']['median'],'qm_grad_s_median':p['qm_grad_s']['median'],
                          'mm_grad_s_median':p['mm_grad_s']['median'],'compute_total_s_median':p['compute_total_s']['median'],
                          'daemon_request_s_median':p['daemon_request_total_s']['median'],'fallback_count':p['fallback_count']})
    write_csv(out/'AD_performance.csv',perf_rows)

    # Stepwise thermodynamics for optional inspection.
    step_rows=[]
    for s in common:
        row={'step':s,'time_ps':mapA[s].get('time_ps')}
        for key in ('TEMP','Etot','EKtot','EPtot','EXTERNESCF'):
            row[f'A_{key}']=mapA[s].get(key); row[f'D_{key}']=mapD[s].get(key); row[f'D_minus_A_{key}']=(mapD[s].get(key,np.nan)-mapA[s].get(key,np.nan))
        step_rows.append(row)
    write_csv(out/'AD_stepwise_thermodynamics.csv',step_rows)

    lines=['GH125 A vs D paired NVT1000 default gate','='*80,
           'A: conv_tol=1e-10, grid=3   |   D: conv_tol=1e-9, grid=2',
           'Same GH125_M2_frame0.rst7, same mdin, same Langevin seed ig=71277.','',
           'PERFORMANCE','-'*80,
           f"A wall: {perfA['wall_s']:.3f} s; {perfA['wall_ps_day']:.3f} ps/day; median compute {perfA['compute_total_s']['median']:.4f} s; median cycles {perfA['scf_cycles']['median']:.1f}",
           f"D wall: {perfD['wall_s']:.3f} s; {perfD['wall_ps_day']:.3f} ps/day; median compute {perfD['compute_total_s']['median']:.4f} s; median cycles {perfD['scf_cycles']['median']:.1f}",
           f"Wall-clock speedup D vs A: {wall_speedup:.4f}x  ({(wall_speedup-1)*100:.2f}% throughput gain)",
           '', 'THERMODYNAMICS','-'*80]
    for key in ('TEMP','Etot','EKtot','EPtot','EXTERNESCF'):
        v=thermo[key]; ci=v['D_minus_A_mean_block95ci']
        lines.append(f"{key:10s} A mean={v['A']['mean']:.6g}  D mean={v['D']['mean']:.6g}  D-A={v['D_minus_A_mean']:.6g}  block95CI=[{ci[0]:.6g},{ci[1]:.6g}]  centered-W1={v['centered_wasserstein']:.6g}")
    lines += ['', 'PLUMED / REACTIVE-GEOMETRY DIAGNOSTICS','-'*80]
    for key,v in cvs.items():
        if v.get('kind')=='periodic_angle': lines.append(f"{key:32s} circular mean diff={v['circular_mean_diff_D_minus_A']:.5g}; rotated-W1={v['rotated_wasserstein']:.5g}; first100 angular RMSE={v['paired_angular_rmse_first100']:.5g}")
        else: lines.append(f"{key:32s} W1={v['wasserstein']:.5g}; SMD={v['standardized_mean_difference_D_minus_A']:.4g}; first100 RMSE={v['paired_rmse_first100']:.5g}; corr(first100)={v['correlation_first100']}")
    lines += ['', 'STRUCTURE','-'*80]
    for name in ('CA','QM'):
        v=structural[f'{name}_rmsd_to_start']; lines.append(f"{name} RMSD-to-start: A mean={v['A']['mean']:.4f} A; D mean={v['D']['mean']:.4f} A; D-A={v['D_minus_A_mean']:.4f} A; final A-vs-D={structural[f'final_A_vs_D_{name}_rmsd_Ang']:.4f} A")
    lines += ['', 'GATES','-'*80]
    for k,v in hard.items(): lines.append(f"HARD  {str(v):5s}  {k}")
    for k,v in supportive.items(): lines.append(f"SCREEN {str(v):5s}  {k}")
    lines += ['', f'HARD GATE PASS: {hard_pass}', f'SUPPORTIVE SCREEN PASS: {support_pass}', f'RECOMMENDATION: {recommendation}', '', 'NOTES','-'*80]
    lines += ['- '+x for x in result['interpretation_notes']]
    (out/'AD_report.txt').write_text('\n'.join(lines)+'\n')

    # Separate plots; default matplotlib colors/styles only.
    try:
        import matplotlib.pyplot as plt
        def save_xy(name,x,ya,yd,ylabel,title):
            fig=plt.figure(figsize=(8,5)); ax=fig.add_subplot(111); ax.plot(x,ya,label='A'); ax.plot(x,yd,label='D'); ax.set_xlabel('Time (ps)'); ax.set_ylabel(ylabel); ax.set_title(title); ax.legend(); fig.tight_layout(); fig.savefig(out/name,dpi=180); plt.close(fig)
        if common:
            x=np.array([mapA[s]['time_ps'] for s in common]); save_xy('AD_temperature.png',x,[mapA[s]['TEMP'] for s in common],[mapD[s]['TEMP'] for s in common],'Temperature (K)','GH125 A vs D temperature')
        n=min(len(rowsA),len(rowsD)); x=np.arange(n)
        save_xy('AD_compute_time.png',x,[r['compute_total_s'] for r in rowsA[:n]],[r['compute_total_s'] for r in rowsD[:n]],'Electronic evaluation time (s)','A vs D electronic evaluation time')
        save_xy('AD_scf_cycles.png',x,[r['scf_cycles'] for r in rowsA[:n]],[r['scf_cycles'] for r in rowsD[:n]],'SCF cycles','A vs D SCF cycles')
        if pa.size and pd.size:
            n=min(len(pa),len(pd)); t=pa[:n,0]; idx={x:i for i,x in enumerate(pfieldsA or [])}
            for fld,fn,yl in [('puck.phi','AD_puck_phi.png','Puckering phi'),('puck.theta','AD_puck_theta.png','Puckering theta'),('puck.amplitude','AD_puck_amplitude.png','Puckering amplitude (A)')]:
                j=idx.get(fld, {'puck.phi':1,'puck.theta':2,'puck.amplitude':3}[fld]); save_xy(fn,t,pa[:n,j],pd[:n,j],yl,f'A vs D {fld}')
        if ra.size and rd.size:
            n=min(len(ra),len(rd)); t=ra[:n,0]; fields=rfieldsA or ['time','d1','d2','d3']
            for j,fld in enumerate(fields[1:],1): save_xy('AD_'+re.sub(r'[^A-Za-z0-9]+','_',fld)+'.png',t,ra[:n,j],rd[:n,j],'Distance (A)',f'A vs D {fld}')
        for name in ('CA','QM'):
            xa=parse_rms(S/f'A_{name}_RMSD.dat'); xd=parse_rms(S/f'D_{name}_RMSD.dat'); n=min(len(xa),len(xd)); t=np.arange(1,n+1)*0.01
            save_xy(f'AD_{name}_RMSD.png',t,xa[:n],xd[:n],'RMSD (A)',f'A vs D {name} RMSD to common start')
    except Exception as exc:
        (out/'PLOTS_SKIPPED.txt').write_text(f'{type(exc).__name__}: {exc}\n')

    print('\n'.join(lines))
    print(f'\nWrote analysis to {out}')

if __name__=='__main__': main()
