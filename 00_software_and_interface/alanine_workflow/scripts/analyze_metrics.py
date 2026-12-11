#!/usr/bin/env python3
"""Summarize QM_eMMa JSON/CSV timing logs without assuming one software version.

Pass files with repeated per-request records, not daemon's single summary object.
List fields first; only compute summary for scalar numeric times/cycles.
"""
import sys, csv, json, statistics
from pathlib import Path

def load_records(path):
    s=Path(path).read_text().strip()
    if not s:
        return []
    if path.lower().endswith('.csv'):
        return list(csv.DictReader(s.splitlines()))
    try:
        obj=json.loads(s)
    except json.JSONDecodeError:
        # JSON lines form, one dict per line
        return [json.loads(v) for v in s.splitlines() if v.strip()]
    if isinstance(obj,list): return [x for x in obj if isinstance(x,dict)]
    if isinstance(obj,dict):
        for key in ('records','requests','samples','metrics','data','frames'):
            if isinstance(obj.get(key),list):
                return [x for x in obj[key] if isinstance(x,dict)]
        # A single cumulative snapshot is metadata, not sampled timings
        print('JSON top-level dictionary keys:',', '.join(obj))
        return []
    return []

if len(sys.argv)<2:
    raise SystemExit('Usage: analyze_metrics.py metrics.json|metrics.csv [more files...]')
for path in sys.argv[1:]:
    rows=load_records(path)
    print('\nFILE',path,'n=',len(rows))
    if not rows:
        print('No per-request numeric records detected; inspect format or find the daemon request-level CSV/JSONL output.')
        continue
    cols=sorted(set().union(*(row.keys() for row in rows)))
    print('Columns:', ', '.join(cols))
    for col in cols:
        if not any(k in col.lower() for k in ('time','duration','wall','request','scf','gradient','cycle','setup','compute','overhead','transfer')):
            continue
        vals=[]
        for row in rows[1:]:  # exclude first warm-up request
            try: vals.append(float(row.get(col)))
            except (ValueError,TypeError): pass
        if not vals: continue
        vals.sort()
        p05=vals[int(.05*(len(vals)-1))]
        p95=vals[int(.95*(len(vals)-1))]
        print(f'{col:36s} median={statistics.median(vals):.6f} p05={p05:.6f} p95={p95:.6f} n={len(vals)}')
    print('NOTE: electronic request time, AMBER force-step time and whole-trajectory throughput are different metrics.')
