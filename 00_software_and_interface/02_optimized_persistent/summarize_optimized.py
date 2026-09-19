from __future__ import annotations
import argparse, json, re
from pathlib import Path
import numpy as np


def med(rows, key, mask=None):
    vals=[]
    for r in rows:
        if mask is not None and not mask(r):
            continue
        v=r.get(key)
        if v is not None:
            vals.append(float(v))
    return float(np.median(vals)) if vals else None


def p95(rows,key):
    vals=[float(r[key]) for r in rows if r.get(key) is not None]
    return float(np.percentile(vals,95)) if vals else None


def parse_ps_day(text):
    m=re.findall(r"ps/day\s*=\s*([0-9.]+)", text)
    return float(m[-1]) if m else None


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
    out={"fields":fields,"rows":int(arr.shape[0]),"finite":bool(np.isfinite(arr).all()) if arr.size else False}
    if arr.size:
        out.update(first=arr[0].tolist(),last=arr[-1].tolist(),time_start_ps=float(arr[0,0]),time_end_ps=float(arr[-1,0]))
    return out


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--metrics",required=True)
    ap.add_argument("--mdout",required=True)
    ap.add_argument("--puck",required=True)
    ap.add_argument("--reaction",required=True)
    ap.add_argument("--wall",type=float,default=None)
    ap.add_argument("--output",required=True)
    a=ap.parse_args()

    payload=json.loads(Path(a.metrics).read_text())
    rows=payload.get("rows",[])
    text=Path(a.mdout).read_text(errors="replace") if Path(a.mdout).exists() else ""
    changed=lambda r: bool(r.get("n_mm_changed"))
    same=lambda r: r.get("delta_n_mm") is not None and not r.get("n_mm_changed")

    s={
      "benchmark":"GH125 NVT1000 OPTIMIZED_SAFE_v3",
      "qm_evaluations":len(rows),
      "ps_day":parse_ps_day(text),
      "measured_sander_wall_s":a.wall,
      "settings":payload.get("settings",{}),
      "fallback_count":sum(bool(r.get("fallback_used")) for r in rows),
      "n_mm_change_count":sum(changed(r) for r in rows),
      "n_mm_min":min((int(r["n_mm"]) for r in rows),default=None),
      "n_mm_max":max((int(r["n_mm"]) for r in rows),default=None),
      "median_scf_cycles":med(rows,"scf_cycles"),
      "median_compute_total_s":med(rows,"compute_total_s"),
      "p95_compute_total_s":p95(rows,"compute_total_s"),
      "median_daemon_request_total_s":med(rows,"daemon_request_total_s"),
      "median_parse_input_s":med(rows,"parse_input_s"),
      "median_molecule_update_s":med(rows,"molecule_update_s"),
      "median_mf_setup_s":med(rows,"mf_setup_s"),
      "median_scf_s":med(rows,"scf_s"),
      "median_qm_grad_s":med(rows,"qm_grad_s"),
      "median_mm_grad_s":med(rows,"mm_grad_s"),
      "median_d2h_s":med(rows,"d2h_s"),
      "median_format_output_s":med(rows,"format_output_s"),
      "median_cycles_when_n_mm_changed":med(rows,"scf_cycles",changed),
      "median_cycles_when_n_mm_unchanged":med(rows,"scf_cycles",same),
      "median_compute_when_n_mm_changed":med(rows,"compute_total_s",changed),
      "median_compute_when_n_mm_unchanged":med(rows,"compute_total_s",same),
      "sander_bomb":"SANDER BOMB" in text,
      "nan_in_mdout":bool(re.search(r"\bnan\b",text,re.I)),
      "puckering":read_plumed(a.puck),
      "reaction_distances":read_plumed(a.reaction),
    }
    if a.wall and rows:
        s["wall_s_per_qm_eval"]=a.wall/len(rows)
        s["wall_ps_day_from_timer"]=(len(rows)*0.001/a.wall)*86400.0
        s["outside_daemon_per_eval_s"]=(a.wall-sum(float(r["daemon_request_total_s"]) for r in rows))/len(rows)
    Path(a.output).write_text(json.dumps(s,indent=2))
    print(json.dumps(s,indent=2))

if __name__=="__main__": main()
