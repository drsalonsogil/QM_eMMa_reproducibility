from __future__ import annotations
import argparse, json, re
from pathlib import Path
import numpy as np


def read_plumed(path):
    p=Path(path)
    if not p.exists(): return None
    fields=None; rows=[]
    for raw in p.read_text(errors="replace").splitlines():
        line=raw.strip()
        if not line: continue
        if line.startswith("#!"):
            m=re.match(r"#!\s+FIELDS\s+(.+)",line)
            if m: fields=m.group(1).split()
            continue
        if line.startswith("#"): continue
        try: rows.append([float(x) for x in line.split()])
        except ValueError: pass
    arr=np.asarray(rows,float) if rows else np.empty((0,0))
    out={"fields":fields,"rows":int(arr.shape[0]),
         "finite":bool(np.isfinite(arr).all()) if arr.size else False}
    if arr.size:
        out.update(first=arr[0].tolist(), last=arr[-1].tolist(),
                   time_start_ps=float(arr[0,0]), time_end_ps=float(arr[-1,0]))
    return out


def med(vals):
    vals=[x for x in vals if x is not None]
    return float(np.median(np.asarray(vals,float))) if vals else None


def parse_ps_day(text):
    m=re.findall(r"ps/day\s*=\s*([0-9.]+)", text)
    return float(m[-1]) if m else None


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--server-dir",required=True)
    ap.add_argument("--mdout",required=True)
    ap.add_argument("--puck",required=True)
    ap.add_argument("--reaction",required=True)
    ap.add_argument("--output",required=True)
    a=ap.parse_args()

    results=[json.loads(p.read_text()) for p in sorted(Path(a.server_dir).glob("result_*.json"))]
    text=Path(a.mdout).read_text(errors="replace")

    summary={
        "benchmark":"GH125 NVT1000 safe previous-density reuse",
        "qm_evaluations":len(results),
        "scf_converged":sum(bool(r.get("converged")) for r in results),
        "all_gradient":all(r.get("run")=="gradient" for r in results) if results else False,
        "ps_day":parse_ps_day(text),
        "modes":{},
        "density_guess_counts":{},
        "fallback_count":0,
        "n_mm_change_count":0,
        "reuse_across_n_mm_change_count":0,
        "n_mm_min":None,"n_mm_max":None,
        "median_scf_cycles":None,
        "median_scf_s":None,
        "median_compute_total_s":None,
        "p95_compute_total_s":None,
        "median_cycles_when_n_mm_changed":None,
        "median_cycles_when_n_mm_unchanged":None,
        "median_scf_s_when_n_mm_changed":None,
        "median_scf_s_when_n_mm_unchanged":None,
        "gpu_free_mb_first":None,"gpu_free_mb_last":None,
        "cupy_pool_mb_first":None,"cupy_pool_mb_last":None,
        "sander_bomb":("SANDER BOMB" in text),
        "nan_in_mdout":bool(re.search(r"\bnan\b",text,re.I)),
        "puckering":read_plumed(a.puck),
        "reaction_distances":read_plumed(a.reaction),
    }

    if results:
        for r in results:
            m=r.get("mode","UNKNOWN")
            summary["modes"][m]=summary["modes"].get(m,0)+1
            g=r.get("density_guess","UNKNOWN")
            summary["density_guess_counts"][g]=summary["density_guess_counts"].get(g,0)+1
        summary["fallback_count"]=sum(bool(r.get("fallback_used")) for r in results)
        summary["n_mm_change_count"]=sum(bool(r.get("n_mm_changed")) for r in results)
        summary["reuse_across_n_mm_change_count"]=sum(
            bool(r.get("n_mm_changed")) and r.get("density_guess","").startswith("previous_dm")
            for r in results
        )
        nmm=np.asarray([r["n_mm"] for r in results],int)
        times=np.asarray([r["compute_total_s"] for r in results],float)
        summary["n_mm_min"]=int(nmm.min()); summary["n_mm_max"]=int(nmm.max())
        summary["median_scf_cycles"]=med([r.get("scf_cycles") for r in results])
        summary["median_scf_s"]=med([r.get("scf_s") for r in results])
        summary["median_compute_total_s"]=float(np.median(times))
        summary["p95_compute_total_s"]=float(np.percentile(times,95))
        changed=[r for r in results if r.get("n_mm_changed")]
        unchanged=[r for r in results if not r.get("n_mm_changed") and r.get("previous_n_mm") is not None]
        summary["median_cycles_when_n_mm_changed"]=med([r.get("scf_cycles") for r in changed])
        summary["median_cycles_when_n_mm_unchanged"]=med([r.get("scf_cycles") for r in unchanged])
        summary["median_scf_s_when_n_mm_changed"]=med([r.get("scf_s") for r in changed])
        summary["median_scf_s_when_n_mm_unchanged"]=med([r.get("scf_s") for r in unchanged])
        summary["gpu_free_mb_first"]=float(results[0]["gpu_free_mb"])
        summary["gpu_free_mb_last"]=float(results[-1]["gpu_free_mb"])
        summary["cupy_pool_mb_first"]=float(results[0]["cupy_pool_total_mb"])
        summary["cupy_pool_mb_last"]=float(results[-1]["cupy_pool_total_mb"])

    Path(a.output).write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary,indent=2))

if __name__=="__main__": main()
