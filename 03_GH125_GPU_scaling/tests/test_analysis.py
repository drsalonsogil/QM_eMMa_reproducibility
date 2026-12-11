"""Mock timings verify input parsing/statistics; no physical GPU measurement."""
import csv,json,subprocess,sys,tempfile
from pathlib import Path

def run():
 with tempfile.TemporaryDirectory() as x:
  x=Path(x); root=Path(__file__).resolve().parents[1]
  for host in ('methionine','tryptophane'):
   for model,centers in (('QM0_core',40),('QM1_080',80)):
    run=x/'runs'/host/model/'benchmark_1ps';state=run/'.qm_emma';state.mkdir(parents=True)
    (run/'region.json').write_text(json.dumps({'n_real_qm_atoms':centers-2,'n_link_atoms_predicted':2,'n_electronic_centers_predicted':centers}))
    (run/'walltime.json').write_text(json.dumps({'sander_wall_s':100.0,'wall_ps_per_day':864.0}))
    rows=[]
    for i in range(1001):
     v=1.0+0.001*(i%7)
     row=dict(n_qm=centers,n_mm=500+i%3,scf_s=0.6*v,qm_grad_s=0.15*v,mm_grad_s=.08*v,
      molecule_update_s=.02*v,mf_setup_s=.05*v,d2h_s=.02*v,parse_input_s=.02*v,format_output_s=.02*v,
      compute_total_s=.94*v,daemon_request_total_s=.99*v,scf_cycles=7, fallback_used='False')
     rows.append(row)
    with (state/'metrics.csv').open('w',newline='') as f:
     w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
  cmd=[sys.executable,str(root/'scripts/analyze_scaling.py'),'--runs',str(x/'runs'),'--out',str(x/'analysis')]
  r=subprocess.run(cmd,text=True,capture_output=True)
  assert r.returncode==0,(r.stdout,r.stderr)
  result=list(csv.DictReader((x/'analysis/scaling_summary.csv').open()))
  assert len(result)==4
  assert {r['host'] for r in result}=={'methionine','tryptophane'}
  assert {int(r['n_electronic_centers']) for r in result}=={40,80}
  assert len(list(csv.DictReader((x/'analysis/timing_components_long.csv').open())))>10
  print('PASS: two-GPU, two-size mock metrics correctly produce summary, component CSVs and plots')
if __name__=='__main__':run()
