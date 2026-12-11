#!/usr/bin/env python3
"""Analyze real qm_emma daemon metrics; no invented timings, no double counting.

Request metrics have independent times; full SANDER walltime contains run startup and MM dynamics.
Run after both hosts finish their QM0...QM4 1000-step benchmarks.
"""
from __future__ import annotations
import argparse,csv,json,math,statistics
from pathlib import Path
import numpy as np

FIELDS=['parse_input_s','molecule_update_s','mf_setup_s','scf_s','qm_grad_s','mm_grad_s','d2h_s','format_output_s','compute_total_s','daemon_request_total_s','scf_cycles']
COMPONENTS=['parse_input_s','molecule_update_s','mf_setup_s','scf_s','qm_grad_s','mm_grad_s','d2h_s','format_output_s']

def main():
    p=argparse.ArgumentParser();p.add_argument('--runs',default='runs');p.add_argument('--out',default='analysis');p.add_argument('--skip',type=int,default=100)
    p.add_argument('--minimum-requests',type=int,default=1000)
    args=p.parse_args();out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
    summary=[];bars=[];details=[]
    for path in sorted(Path(args.runs).glob('*/QM*/benchmark_1ps/.qm_emma/metrics.csv')):
        run=path.parent.parent;node=run.parents[1].name;model=run.parent.name
        manifest=json.loads((run/'region.json').read_text());wall=json.loads((run/'walltime.json').read_text())
        with path.open() as f: rows=list(csv.DictReader(f))
        if len(rows)<args.minimum_requests:
            print('SKIPPING incomplete',path,len(rows));continue
        rows=rows[args.skip:]
        if len(rows)<2:print('Too few rows',path);continue
        for key in FIELDS:
            if any(row.get(key,'') in ('','None','nan') for row in rows):raise ValueError(f'Missing {key} from {path}; cannot compute timing')
        err_nqm={int(float(row['n_qm'])) for row in rows}
        wanted=manifest['n_electronic_centers_predicted']
        if err_nqm!={wanted}:
            raise ValueError(f'{model} ({node}) daemon n_qm {sorted(err_nqm)} != predicted {wanted}; reconcile AMBER link atoms before publishing')
        if any(str(row.get('fallback_used','False')).lower() in ('true','1','yes') for row in rows):
            print('WARNING: SCF fallback detected',model,node,'report separately')
        base=dict(host=node,model=model,nQM_real=manifest['n_real_qm_atoms'],n_links=manifest['n_link_atoms_predicted'],
            n_electronic_centers=wanted,n_MM_charges_mean=round(statistics.mean(float(x['n_mm']) for x in rows),1),n_requests_total=len(rows)+args.skip,
            n_requests_analyzed=len(rows),skipped_initial=args.skip,trajectory_wall_s=wall['sander_wall_s'],trajectory_ps_per_day=wall['wall_ps_per_day'])
        for key in FIELDS:
            vals=[float(r[key]) for r in rows]
            base[key+'_mean']=round(statistics.mean(vals),7)
            base[key+'_sd']=round(statistics.stdev(vals),7)
        for label,field in [('SCF','scf_s'),('QM_gradient','qm_grad_s'),('MM_gradient','mm_grad_s'),('MM_orbitals_setup','mf_setup_s'),('QM_geometry_update','molecule_update_s'),('input_parse','parse_input_s'),('D2H','d2h_s'),('format_output','format_output_s')]:
            bars.append(dict(host=node,model=model,n_centers=wanted,component=label,mean_s=base[field+'_mean'],sd_s=base[field+'_sd']))
        # Distinct timing scopes: engine and daemon totals contain the measured components.
        engine_fields=['molecule_update_s','mf_setup_s','scf_s','qm_grad_s','mm_grad_s','d2h_s']
        daemons=[];engines=[]
        for r in rows:
            engines.append(float(r['compute_total_s'])-sum(float(r[k]) for k in engine_fields))
            daemons.append(float(r['daemon_request_total_s'])-(float(r['parse_input_s'])+float(r['compute_total_s'])+float(r['format_output_s'])))
        for label,values in [('Unattributed_inside_engine',engines),('Unattributed_daemon_request',daemons)]:
            vals=np.array(values)
            bars.append(dict(host=node,model=model,n_centers=wanted,component=label,mean_s=round(float(vals.mean()),7),sd_s=round(float(vals.std(ddof=1)),7)))
        total_daemon_all=sum(float(r['daemon_request_total_s']) for r in list(csv.DictReader(path.open())))
        base['wall_minus_sum_daemon_requests_s']=round(wall['sander_wall_s']-total_daemon_all,5)
        base['wall_minus_sum_daemon_requests_per_md_step_s']=round((wall['sander_wall_s']-total_daemon_all)/1000,5)
        base['warning']='Non-daemon wall residual includes AMBER force assembly/integrator/IO/startup; not pure IPC overhead. SD is per request, not independent trajectory replicates.'
        summary.append(base)
    if not summary:raise SystemExit('No complete metrics.csv files found. Run after 1 ps trajectories finish.')
    with (out/'scaling_summary.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(summary[0]));w.writeheader();w.writerows(summary)
    with (out/'timing_components_long.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(bars[0]));w.writeheader();w.writerows(bars)
    # Matplotlib plots with default palette; never plot overlapping compute_total as an additive component.
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        groups=sorted(set(row['host'] for row in summary))
        fields={'SCF':'scf_s','QM gradient':'qm_grad_s','MM charge gradient':'mm_grad_s','Setup':'mf_setup_s','Daemon request':'daemon_request_total_s'}
        for host in groups:
            rr=sorted([r for r in summary if r['host']==host],key=lambda r:r['n_electronic_centers'])
            fig,ax=plt.subplots(figsize=(8.2,5.3))
            for name,key in fields.items():
                ax.errorbar([r['n_electronic_centers'] for r in rr],[r[key+'_mean'] for r in rr],
                    yerr=[r[key+'_sd'] for r in rr],marker='o',capsize=2,label=name)
            ax.set(xlabel='Electronic centers (QM atoms + link H)',ylabel='Time per force evaluation (s)',title=f'GH125 QM-region scaling: {host}')
            ax.legend(fontsize=8);fig.tight_layout();fig.savefig(out/f'GH125_scaling_{host}.png',dpi=180);plt.close(fig)
        # The additive stages below partition the *daemon request total*.
        # Compute-total and daemon-total are deliberately excluded from the stack.
        stage_names=['input_parse','QM_geometry_update','MM_orbitals_setup','SCF','QM_gradient','MM_gradient','D2H',
                     'format_output','Unattributed_inside_engine','Unattributed_daemon_request']
        for host in groups:
            rr=sorted([r for r in summary if r['host']==host],key=lambda r:r['n_electronic_centers'])
            stages={s:[next(v['mean_s'] for v in bars if v['host']==host and v['model']==r['model'] and v['component']==s) for r in rr] for s in stage_names}
            if any(v < -1e-5 for vlist in stages.values() for v in vlist):
                print('WARNING: timing categories are nonadditive for',host,'; omitting stacked breakdown and preserving raw data')
                continue
            x=np.arange(len(rr));fig,ax=plt.subplots(figsize=(10,5.4));bottom=np.zeros(len(rr))
            for stage in stage_names:
                heights=np.array(stages[stage]);ax.bar(x,heights,bottom=bottom,label=stage);bottom+=heights
            ax.set_xticks(x,[f"{r['model']}\n({r['n_electronic_centers']} centers)" for r in rr],rotation=0)
            ax.set(ylabel='Mean seconds per QM request (additive decomposition)',title=f'Daemon request breakdown: {host}')
            ax.legend(fontsize=7,loc='upper left',bbox_to_anchor=(1,1));fig.tight_layout();fig.savefig(out/f'additive_daemon_breakdown_{host}.png',dpi=180,bbox_inches='tight');plt.close(fig)
        fig,ax=plt.subplots(figsize=(8,5))
        for host in groups:
            rr=sorted([r for r in summary if r['host']==host],key=lambda r:r['n_electronic_centers'])
            ax.plot([r['n_electronic_centers'] for r in rr],[r['trajectory_ps_per_day'] for r in rr],marker='o',label=host)
        ax.set(xlabel='Electronic centers (including link H)',ylabel='Complete MD throughput (ps/day)',title='Measured SANDER walltime; 1 ps per point')
        ax.legend();fig.tight_layout();fig.savefig(out/'throughput_both_gpus.png',dpi=180);plt.close(fig)
    except ImportError:print('matplotlib missing; CSV exports created')
    (out/'ANALYSIS_NOTES.md').write_text('''# Timing interpretation\n\n- `*_mean` and `*_sd`: sample mean and sample SD of per-request values **after** excluding the first 100 evaluations by default.\n- Per-request measurements are autocorrelated MD samples. These SD values are within-trajectory fluctuations, not uncertainty of the mean or independent replicas.\n- `daemon_request_total_s` includes parse + computation + output and unclassified overhead. Never sum `compute_total_s` and its constituent SCF/gradients.\n- `trajectory_ps_per_day` derives from the complete measured SANDER wall clock, including startup and MM force integration. It is one value per 1 ps run; no meaningful SD without independent full runs.\n- `wall_minus_sum_daemon_requests_s` is only a difference of accounting scopes and may contain AMBER and startup/IPC overhead; do not label this as pure communication time.\n- Actual GPU type/MIG status is in every `run_metadata.json`; host alone is not a GPU model specification.\n- Compare nMM charges and SCF fallbacks among models; varying QM masks change embedding and charge environments as well as nQM.\n- For a confidence interval on throughput, repeat full 1 ps runs with the same model/hardware under independent allocations.\n''')
    print('Generated',out/'scaling_summary.csv',out/'timing_components_long.csv');print('Completed model/host pairs:',len(summary))
if __name__=='__main__':main()
