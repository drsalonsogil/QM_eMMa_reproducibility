#!/usr/bin/env python3
from __future__ import annotations
import argparse, json, re
from pathlib import Path
import numpy as np

FLOAT = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[EeDd][-+]?\d+)?"

def fnum(x): return float(x.replace("D","E").replace("d","e"))

def med(rows,key,mask=None):
    vals=[]
    for r in rows:
        if mask is not None and not mask(r): continue
        v=r.get(key)
        if v is not None: vals.append(float(v))
    return float(np.median(vals)) if vals else None

def mean(rows,key):
    vals=[float(r[key]) for r in rows if r.get(key) is not None]
    return float(np.mean(vals)) if vals else None

def p95(rows,key):
    vals=[float(r[key]) for r in rows if r.get(key) is not None]
    return float(np.percentile(vals,95)) if vals else None

def stat(x):
    if not x: return None
    a=np.asarray(x,float)
    return {"n":int(a.size),"mean":float(a.mean()),"sd":float(a.std(ddof=1)) if a.size>1 else 0.0,
            "min":float(a.min()),"max":float(a.max()),"last":float(a[-1])}

def parse_md_steps(text):
    """Parse only instantaneous MD records, excluding Amber AVERAGES/RMS blocks.

    Amber prints synthetic NSTEP=nstlim records in the final AVERAGES and RMS
    FLUCTUATIONS sections.  The older parser treated those as real MD samples.
    We stop the instantaneous-data scan at the AVERAGES header while retaining
    the complete text for timing/error parsing.
    """
    production = text.split("A V E R A G E S",1)[0]
    rows=[]; cur=None
    for raw in production.splitlines():
        if "NSTEP" in raw and "TIME(PS)" in raw and "TEMP(K)" in raw:
            m=re.search(rf"NSTEP\s*=\s*(\d+).*?TIME\(PS\)\s*=\s*({FLOAT}).*?TEMP\(K\)\s*=\s*({FLOAT}).*?PRESS\s*=\s*({FLOAT})",raw)
            if m:
                if cur is not None: rows.append(cur)
                cur={"step":int(m.group(1)),"time_ps":fnum(m.group(2)),"TEMP":fnum(m.group(3)),"PRESS":fnum(m.group(4))}
                continue
        if cur is None: continue
        for key in ("Etot","EKtot","EPtot","EXTERNESCF","VOLUME"):
            m=re.search(rf"\b{re.escape(key)}\s*=\s*({FLOAT})",raw)
            if m: cur[key]=fnum(m.group(1))
        m=re.search(rf"\bDensity\s*=\s*({FLOAT})",raw)
        if m: cur["Density"]=fnum(m.group(1))
    if cur is not None: rows.append(cur)
    # Safety against repeated instantaneous records: preserve first occurrence.
    ded={}
    for r in rows: ded.setdefault(r["step"],r)
    return [ded[k] for k in sorted(ded)]

def parse_ps_day(text):
    m=re.findall(r"Average timings for all steps:.*?Per Step\(ms\)\s*=\s*([0-9.]+).*?ps/day\s*=\s*([0-9.]+)",text,re.S)
    return (float(m[-1][0]),float(m[-1][1])) if m else (None,None)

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
    if arr.size: out.update(first=arr[0].tolist(),last=arr[-1].tolist())
    return out

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--metrics",required=True); ap.add_argument("--mdout",required=True)
    ap.add_argument("--wall",type=float,default=None); ap.add_argument("--output",required=True)
    ap.add_argument("--plumed-files",nargs="*",default=[])
    a=ap.parse_args()
    payload=json.loads(Path(a.metrics).read_text())
    rows=payload.get("rows",[])
    text=Path(a.mdout).read_text(errors="replace") if Path(a.mdout).exists() else ""
    mdrows=parse_md_steps(text)
    per_ms,psday=parse_ps_day(text)
    changed=lambda r: bool(r.get("n_mm_changed"))
    same=lambda r: r.get("delta_n_mm") is not None and not r.get("n_mm_changed")
    series=lambda key:[float(r[key]) for r in mdrows if key in r]
    out={
      "benchmark":"XccOpgD NPT1000 DEFAULT_D_v1",
      "configuration_D":{"conv_tol":1e-9,"grid_level":2,"max_cycle":100,"density_fitting":True,"dm_predictor":"previous"},
      "qm_evaluations":len(rows),
      "md_records":len(mdrows),
      "last_md_step":max((r["step"] for r in mdrows),default=None),
      "reported_per_step_ms":per_ms,"ps_day":psday,
      "measured_sander_wall_s":a.wall,
      "settings":payload.get("settings",{}),
      "fallback_count":sum(bool(r.get("fallback_used")) for r in rows),
      "n_qm_min":min((int(r["n_qm"]) for r in rows),default=None),
      "n_qm_max":max((int(r["n_qm"]) for r in rows),default=None),
      "n_mm_change_count":sum(changed(r) for r in rows),
      "n_mm_min":min((int(r["n_mm"]) for r in rows),default=None),
      "n_mm_max":max((int(r["n_mm"]) for r in rows),default=None),
      "median_scf_cycles":med(rows,"scf_cycles"),"mean_scf_cycles":mean(rows,"scf_cycles"),
      "median_compute_total_s":med(rows,"compute_total_s"),"p95_compute_total_s":p95(rows,"compute_total_s"),
      "median_daemon_request_total_s":med(rows,"daemon_request_total_s"),
      "median_parse_input_s":med(rows,"parse_input_s"),"median_molecule_update_s":med(rows,"molecule_update_s"),
      "median_mf_setup_s":med(rows,"mf_setup_s"),"median_scf_s":med(rows,"scf_s"),
      "median_qm_grad_s":med(rows,"qm_grad_s"),"median_mm_grad_s":med(rows,"mm_grad_s"),
      "median_d2h_s":med(rows,"d2h_s"),"median_format_output_s":med(rows,"format_output_s"),
      "median_cycles_when_n_mm_changed":med(rows,"scf_cycles",changed),
      "median_cycles_when_n_mm_unchanged":med(rows,"scf_cycles",same),
      "median_compute_when_n_mm_changed":med(rows,"compute_total_s",changed),
      "median_compute_when_n_mm_unchanged":med(rows,"compute_total_s",same),
      "temperature_K":stat(series("TEMP")),"pressure":stat(series("PRESS")),
      "density":stat(series("Density")),"volume_A3":stat(series("VOLUME")),
      "Etot":stat(series("Etot")),"EPtot":stat(series("EPtot")),"EXTERNESCF":stat(series("EXTERNESCF")),
      "sander_bomb":"SANDER BOMB" in text,"nan_in_mdout":bool(re.search(r"\bnan\b",text,re.I)),"plumed":{},
      "parser_note":"Thermodynamic statistics use instantaneous NSTEP blocks only; Amber final AVERAGES/RMS FLUCTUATIONS blocks are excluded."
    }
    for f in a.plumed_files: out["plumed"][f]=read_plumed(f)
    if a.wall and rows:
        out["wall_s_per_qm_eval"]=a.wall/len(rows)
        out["wall_ps_day_from_timer"]=(len(rows)*0.001/a.wall)*86400.0
        out["outside_daemon_per_eval_s"]=(a.wall-sum(float(r["daemon_request_total_s"]) for r in rows))/len(rows)
    Path(a.output).write_text(json.dumps(out,indent=2)+"\n")
    print(json.dumps(out,indent=2))

if __name__=="__main__": main()
