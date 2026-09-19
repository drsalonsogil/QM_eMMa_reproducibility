#!/usr/bin/env python3
import json, sys
from pathlib import Path

if len(sys.argv) != 4:
    raise SystemExit("usage: summarize_eq5ps.py run_metadata.json mdout report.txt")

meta = json.load(open(sys.argv[1]))
mdout = Path(sys.argv[2])
report = Path(sys.argv[3])

wall = float(meta["wall_s"])
target_ps = float(meta["target_ps"])
ps_day = target_ps * 86400.0 / wall if wall > 0 else float("nan")
us10ps_wall_h = 10.0 / ps_day * 24.0 if ps_day > 0 else float("nan")
us15ps_wall_h = 15.0 / ps_day * 24.0 if ps_day > 0 else float("nan")

lines = [
    "NH3 + CH3Br | QM_eMMa D | PBE0/def2-SVPD | EQ5PS",
    "===================================================",
    f"node                : {meta.get('node')}",
    f"GPU                 : {meta.get('gpu')}",
    f"steps               : {meta.get('steps')}",
    f"dt                  : {meta.get('dt_ps')} ps",
    f"target trajectory   : {target_ps:.3f} ps",
    f"wall time           : {wall:.3f} s = {wall/3600:.3f} h",
    f"throughput          : {ps_day:.3f} ps/day",
    "",
    "Simple wall-time projection at the same measured throughput:",
    f"10 ps/window        : {us10ps_wall_h:.3f} h/window",
    f"15 ps/window        : {us15ps_wall_h:.3f} h/window",
    f"30 x 10 ps windows  : {30*us10ps_wall_h:.3f} GPU-h serial",
    f"30 x 15 ps windows  : {30*us15ps_wall_h:.3f} GPU-h serial",
    "",
    "These are throughput projections only; US equilibration/analysis overhead is not included.",
]
report.write_text("\n".join(lines) + "\n")
print("\n".join(lines))
