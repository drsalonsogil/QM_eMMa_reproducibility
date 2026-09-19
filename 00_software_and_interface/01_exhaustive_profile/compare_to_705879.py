from __future__ import annotations
import argparse, json
from pathlib import Path


def pct(new, old): return (new/old-1.0)*100.0

def main():
    ap=argparse.ArgumentParser(description="Compare safe-DM-reuse GH125 NVT1000 against completed job 705879")
    ap.add_argument("new_summary")
    ap.add_argument("--baseline", default="baseline_705879.json")
    a=ap.parse_args()
    b=json.loads(Path(a.baseline).read_text())
    n=json.loads(Path(a.new_summary).read_text())

    print("GH125 NVT1000 density-reuse benchmark")
    print("======================================")
    print(f"Baseline job:               {b['job_id']}")
    print(f"Baseline ps/day:            {b['ps_day']:.3f}")
    print(f"New ps/day:                 {n.get('ps_day')}")
    if n.get('ps_day'):
        print(f"Throughput speedup:          {n['ps_day']/b['ps_day']:.3f}x")
        print(f"Throughput change:           {pct(n['ps_day'],b['ps_day']):+.1f}%")
    print()
    print(f"Baseline median SCF cycles: {b['median_scf_cycles']}")
    print(f"New median SCF cycles:      {n.get('median_scf_cycles')}")
    if n.get('median_scf_cycles') is not None:
        print(f"Cycle reduction:             {(1-n['median_scf_cycles']/b['median_scf_cycles'])*100:.1f}%")
    print()
    print(f"Baseline median QM eval:    {b['median_compute_total_s']:.3f} s")
    print(f"New median QM eval:         {n.get('median_compute_total_s')} s")
    if n.get('median_compute_total_s'):
        print(f"QM-eval speedup:             {b['median_compute_total_s']/n['median_compute_total_s']:.3f}x")
    print()
    print(f"Baseline NEW_CONDITION:     {b['modes']['NEW_CONDITION']}")
    print(f"New NEW_CONDITION:          {n.get('modes',{}).get('NEW_CONDITION',0)}")
    print(f"New nMM changes:            {n.get('n_mm_change_count')}")
    print(f"DM reused across nMM change:{n.get('reuse_across_n_mm_change_count')}")
    print(f"Cold fallbacks:             {n.get('fallback_count')}")
    print(f"Median cycles (nMM change): {n.get('median_cycles_when_n_mm_changed')}")
    print(f"Median cycles (same nMM):   {n.get('median_cycles_when_n_mm_unchanged')}")

if __name__=="__main__": main()
