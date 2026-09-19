from __future__ import annotations
import argparse,json
from pathlib import Path

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("new_summary")
    ap.add_argument("--baseline",default="baseline_705879.json")
    a=ap.parse_args()
    n=json.loads(Path(a.new_summary).read_text()); b=json.loads(Path(a.baseline).read_text())
    print("GH125 NVT1000 OPTIMIZED_SAFE_v3 comparison")
    print("="*50)
    print(f"baseline ps/day:              {b.get('ps_day')}")
    print(f"optimized ps/day:             {n.get('ps_day') or n.get('wall_ps_day_from_timer')}")
    newps=n.get('ps_day') or n.get('wall_ps_day_from_timer')
    if newps and b.get('ps_day'):
        print(f"throughput speedup:            {newps/b['ps_day']:.3f}x")
    print(f"baseline median SCF cycles:   {b.get('median_scf_cycles')}")
    print(f"optimized median SCF cycles:  {n.get('median_scf_cycles')}")
    print(f"baseline median QM eval:      {b.get('median_compute_total_s')} s")
    print(f"optimized median compute:     {n.get('median_compute_total_s')} s")
    print(f"optimized daemon request:     {n.get('median_daemon_request_total_s')} s")
    print(f"optimized outside daemon:     {n.get('outside_daemon_per_eval_s')} s/eval")
    print(f"fallbacks:                    {n.get('fallback_count')}")
    print(f"nMM changes:                  {n.get('n_mm_change_count')}")

if __name__=="__main__": main()
