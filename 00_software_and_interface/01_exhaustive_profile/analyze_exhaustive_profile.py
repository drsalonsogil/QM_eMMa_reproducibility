#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import math
import re
from collections import defaultdict
from pathlib import Path

import numpy as np


def read_jsonl(path):
    p = Path(path)
    if not p.exists():
        return []
    out = []
    for line in p.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out


def read_wrapper(path):
    p = Path(path)
    if not p.exists():
        return []
    rows = []
    for raw in p.read_text(errors="replace").splitlines():
        sp = raw.split("\t")
        if len(sp) != 5:
            continue
        try:
            pid, t0, t1, dns, rc = map(int, sp)
            rows.append({
                "pid": pid,
                "start_ns": t0,
                "end_ns": t1,
                "elapsed_s": dns / 1e9,
                "rc": rc,
            })
        except Exception:
            pass
    return rows


def finite(vals):
    out = []
    for x in vals:
        try:
            y = float(x)
            if math.isfinite(y):
                out.append(y)
        except Exception:
            pass
    return np.asarray(out, dtype=float)


def stats(vals):
    x = finite(vals)
    if x.size == 0:
        return {"n": 0, "sum": None, "mean": None, "median": None, "p10": None, "p90": None, "p95": None, "max": None}
    return {
        "n": int(x.size),
        "sum": float(x.sum()),
        "mean": float(x.mean()),
        "median": float(np.median(x)),
        "p10": float(np.percentile(x, 10)),
        "p90": float(np.percentile(x, 90)),
        "p95": float(np.percentile(x, 95)),
        "max": float(x.max()),
    }


def parse_ps_day(mdout):
    p = Path(mdout)
    if not p.exists():
        return None
    text = p.read_text(errors="replace")
    m = re.findall(r"ps/day\s*=\s*([0-9.]+)", text)
    return float(m[-1]) if m else None


def med_for(rows, key, mask=None):
    vals = []
    for r in rows:
        if mask is not None and not mask(r):
            continue
        vals.append(r.get(key))
    s = stats(vals)
    return s["median"]


def fmt(x, nd=4):
    if x is None:
        return "n/a"
    return f"{x:.{nd}f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server-dir", required=True)
    ap.add_argument("--client-log", required=True)
    ap.add_argument("--wrapper-log", required=True)
    ap.add_argument("--mdout", required=True)
    ap.add_argument("--run-metrics", required=True)
    ap.add_argument("--baseline", default="baseline_705879.json")
    ap.add_argument("--output-prefix", required=True)
    args = ap.parse_args()

    server_dir = Path(args.server_dir)
    server = read_jsonl(server_dir / "server_profile.jsonl")
    transport_summary_path = server_dir / "server_transport_summary.json"
    transport_summary = json.loads(transport_summary_path.read_text()) if transport_summary_path.exists() else {}
    client = read_jsonl(args.client_log)
    wrapper = read_wrapper(args.wrapper_log)
    metrics = json.loads(Path(args.run_metrics).read_text()) if Path(args.run_metrics).exists() else {}
    baseline = json.loads(Path(args.baseline).read_text()) if Path(args.baseline).exists() else {}

    server_by_idx = {int(r["request_index"]): r for r in server if "request_index" in r}
    client_by_idx = {int(r["request_index"]): r for r in client if int(r.get("request_index", -1)) >= 0}
    wrapper_by_pid = {int(r["pid"]): r for r in wrapper}

    merged = []
    for idx in sorted(set(server_by_idx) | set(client_by_idx)):
        row = {"request_index": idx}
        sr = server_by_idx.get(idx, {})
        cr = client_by_idx.get(idx, {})
        for k, v in sr.items():
            if k not in ("request_index",):
                row[f"server_{k}"] = v
        for k, v in cr.items():
            if k not in ("request_index",):
                row[f"client_{k}"] = v
        pid = cr.get("pid")
        if pid is not None and int(pid) in wrapper_by_pid:
            wr = wrapper_by_pid[int(pid)]
            row["wrapper_elapsed_s"] = wr["elapsed_s"]
            row["wrapper_rc"] = wr["rc"]
            py_total = cr.get("python_total_s")
            if py_total is not None:
                row["wrapper_startup_import_shell_s"] = float(wr["elapsed_s"]) - float(py_total)
        merged.append(row)

    # Export a merged per-request table for later plotting/inspection.
    merged_path = Path(args.output_prefix + "_merged.csv")
    fieldnames = sorted({k for r in merged for k in r})
    with merged_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in merged:
            w.writerow(r)

    engine_components = [
        "input_array_s", "mol_build_s", "mf_setup_s", "density_fit_wrap_s",
        "to_gpu_s", "mm_charge_setup_s", "settings_s", "scf_s",
        "make_rdm1_s", "grad_object_s", "qm_grad_s", "mm_grad_s", "d2h_s",
    ]
    server_components = [
        "thread_start_delay_s", "server_array_validate_units_s", "signature_state_s",
        "engine_init_or_update_s", "request_npz_write_s", "request_json_write_s",
        "engine_compute_call_s", "result_meta_build_s", "result_json_write_s",
        "server_worker_total_s",
    ]
    client_components = [
        "python_import_s", "parse_input_files_s", "connect_s", "hello_roundtrip_s",
        "submit_roundtrip_s", "wait_result_s", "poll_roundtrip_s",
        "result_roundtrip_s", "postprocess_arrays_s", "emit_output_s", "python_total_s",
        "server_profile_write_s",
    ]

    summary = {
        "benchmark": "GH125 NVT1000 exhaustive profile of SAFE-DM-REUSE",
        "server_requests": len(server),
        "client_requests": len(client),
        "wrapper_launches": len(wrapper),
        "merged_requests": len(merged),
        "sander_rc": metrics.get("sander_rc"),
        "sander_wall_s": metrics.get("sander_wall_s"),
        "amber_reported_ps_day": parse_ps_day(args.mdout),
        "baseline": baseline,
        "server_timings": {},
        "engine_timings": {},
        "client_timings": {},
        "wrapper_timings": {},
        "layer_accounting": {},
        "nmm_analysis": {},
        "memory": {},
        "transport": {},
        "hypothesis_tests": {},
    }

    for k in engine_components:
        summary["engine_timings"][k] = stats([r.get(k) for r in server])
    for k in server_components:
        summary["server_timings"][k] = stats([r.get(k) for r in server])
    for k in client_components:
        summary["client_timings"][k] = stats([r.get(k) for r in client])
    summary["wrapper_timings"]["elapsed_s"] = stats([r.get("elapsed_s") for r in wrapper])
    summary["wrapper_timings"]["startup_import_shell_s"] = stats([
        r.get("wrapper_startup_import_shell_s") for r in merged
    ])

    wall = metrics.get("sander_wall_s")
    wrapper_sum = summary["wrapper_timings"]["elapsed_s"]["sum"]
    worker_sum = summary["server_timings"]["server_worker_total_s"]["sum"]
    engine_sum = stats([r.get("compute_total_s") for r in server])["sum"]
    nsteps = int(metrics.get("nstlim", 1000))
    sim_ps = float(metrics.get("simulated_ps", 1.0))

    layer = summary["layer_accounting"]
    layer["wrapper_sum_s"] = wrapper_sum
    layer["server_worker_sum_s"] = worker_sum
    layer["engine_compute_sum_s"] = engine_sum
    if wrapper_sum is not None and worker_sum is not None:
        layer["wrapper_minus_server_worker_sum_s"] = wrapper_sum - worker_sum
        layer["wrapper_minus_server_worker_per_eval_s"] = (wrapper_sum - worker_sum) / max(len(server), 1)
    if worker_sum is not None and engine_sum is not None:
        layer["server_worker_minus_engine_sum_s"] = worker_sum - engine_sum
        layer["server_worker_minus_engine_per_eval_s"] = (worker_sum - engine_sum) / max(len(server), 1)
    if wall is not None and wrapper_sum is not None:
        layer["amber_outside_wrapper_sum_s"] = float(wall) - wrapper_sum
        layer["amber_outside_wrapper_per_md_step_s"] = (float(wall) - wrapper_sum) / max(nsteps, 1)
        layer["wall_s_per_md_step"] = float(wall) / max(nsteps, 1)
        layer["wall_ps_day"] = sim_ps / float(wall) * 86400.0 if float(wall) > 0 else None

    # Engine accounting without double-counting build_s aggregate.
    comp_sums = {k: summary["engine_timings"][k]["sum"] for k in engine_components}
    known_engine = sum(v for v in comp_sums.values() if v is not None)
    if engine_sum is not None:
        layer["engine_known_components_sum_s"] = known_engine
        layer["engine_unattributed_sum_s"] = engine_sum - known_engine
        layer["engine_unattributed_per_eval_s"] = (engine_sum - known_engine) / max(len(server), 1)

    changed = [r for r in server if bool(r.get("n_mm_changed"))]
    unchanged = [r for r in server if r.get("previous_n_mm") is not None and not bool(r.get("n_mm_changed"))]
    summary["nmm_analysis"] = {
        "changed_count": len(changed),
        "unchanged_count": len(unchanged),
        "n_mm_min": int(min([r.get("n_mm") for r in server])) if server else None,
        "n_mm_max": int(max([r.get("n_mm") for r in server])) if server else None,
        "median_server_worker_changed_s": med_for(changed, "server_worker_total_s"),
        "median_server_worker_unchanged_s": med_for(unchanged, "server_worker_total_s"),
        "median_engine_changed_s": med_for(changed, "compute_total_s"),
        "median_engine_unchanged_s": med_for(unchanged, "compute_total_s"),
        "median_scf_changed_s": med_for(changed, "scf_s"),
        "median_scf_unchanged_s": med_for(unchanged, "scf_s"),
        "median_mm_charge_setup_changed_s": med_for(changed, "mm_charge_setup_s"),
        "median_mm_charge_setup_unchanged_s": med_for(unchanged, "mm_charge_setup_s"),
        "median_build_changed_s": med_for(changed, "build_s"),
        "median_build_unchanged_s": med_for(unchanged, "build_s"),
    }

    if server:
        for key in ("gpu_free_mb_before", "gpu_free_mb_after", "cupy_pool_mb_before", "cupy_pool_mb_after"):
            vals = finite([r.get(key) for r in server])
            if vals.size:
                summary["memory"][key] = {
                    "first": float(vals[0]), "last": float(vals[-1]),
                    "min": float(vals.min()), "max": float(vals.max()),
                    "delta_last_minus_first": float(vals[-1] - vals[0]),
                }

    summary["transport"] = transport_summary

    # Quantitative hypothesis tests. These are indicators, not automatic proof.
    med_engine = stats([r.get("compute_total_s") for r in server])["median"]
    med_scf = summary["engine_timings"]["scf_s"]["median"]
    med_qg = summary["engine_timings"]["qm_grad_s"]["median"]
    med_mg = summary["engine_timings"]["mm_grad_s"]["median"]
    med_d2h = summary["engine_timings"]["d2h_s"]["median"]
    io_med_parts = [summary["server_timings"][k]["median"] for k in ("request_npz_write_s", "request_json_write_s", "result_json_write_s")]
    io_med = sum(x for x in io_med_parts if x is not None)
    wrapper_extra = layer.get("wrapper_minus_server_worker_per_eval_s")
    amber_extra = layer.get("amber_outside_wrapper_per_md_step_s")
    nmm_c = summary["nmm_analysis"]["median_server_worker_changed_s"]
    nmm_u = summary["nmm_analysis"]["median_server_worker_unchanged_s"]
    pool = summary["memory"].get("cupy_pool_mb_after", {})

    ht = summary["hypothesis_tests"]
    ht["scf_fraction_of_engine_median"] = (med_scf / med_engine) if med_scf is not None and med_engine else None
    ht["gradients_combined_median_s"] = (med_qg + med_mg) if med_qg is not None and med_mg is not None else None
    ht["gradients_vs_scf_ratio"] = ((med_qg + med_mg) / med_scf) if med_qg is not None and med_mg is not None and med_scf else None
    ht["d2h_fraction_of_engine_median"] = (med_d2h / med_engine) if med_d2h is not None and med_engine else None
    ht["diagnostic_file_io_median_s"] = io_med
    ht["diagnostic_file_io_fraction_server_median"] = (io_med / summary["server_timings"]["server_worker_total_s"]["median"]) if summary["server_timings"]["server_worker_total_s"]["median"] else None
    ht["wrapper_nonserver_per_eval_s"] = wrapper_extra
    ht["amber_outside_wrapper_per_md_step_s"] = amber_extra
    ht["nmm_change_penalty_ratio_server_median"] = (nmm_c / nmm_u) if nmm_c is not None and nmm_u else None
    ht["cupy_pool_growth_mb"] = pool.get("delta_last_minus_first")
    _sp = transport_summary.get("print_rx:STATUS", {})
    ht["server_status_print_total_s"] = _sp.get("seconds")
    ht["server_status_print_count"] = _sp.get("count")
    ht["server_status_print_s_per_eval"] = (float(_sp.get("seconds",0.0))/max(len(server),1)) if _sp else None

    # Baseline comparison.
    if baseline and layer.get("wall_ps_day"):
        summary["baseline_comparison"] = {
            "baseline_ps_day": baseline.get("ps_day"),
            "profile_ps_day_wall": layer.get("wall_ps_day"),
            "throughput_ratio_profile_over_baseline": layer.get("wall_ps_day") / baseline.get("ps_day") if baseline.get("ps_day") else None,
            "baseline_median_compute_s": baseline.get("median_compute_total_s"),
            "profile_median_compute_s": med_engine,
        }

    out_json = Path(args.output_prefix + "_summary.json")
    out_json.write_text(json.dumps(summary, indent=2))

    # Human-readable report designed to guide the next optimization.
    lines = []
    lines.append("GH125 NVT1000 EXHAUSTIVE PROFILE")
    lines.append("=" * 72)
    lines.append(f"Server requests: {len(server)} | client calls: {len(client)} | wrapper launches: {len(wrapper)}")
    lines.append(f"Sander RC: {metrics.get('sander_rc')} | wall: {fmt(wall,3)} s | wall ps/day: {fmt(layer.get('wall_ps_day'),3)}")
    lines.append("")
    lines.append("GLOBAL LAYER ACCOUNTING")
    lines.append(f"  Amber/sander wall                         {fmt(wall,3)} s")
    lines.append(f"  Sum complete EXTERN wrapper lifetimes     {fmt(wrapper_sum,3)} s")
    lines.append(f"  Sum active server workers                 {fmt(worker_sum,3)} s")
    lines.append(f"  Sum GPU4PySCF engine compute()             {fmt(engine_sum,3)} s")
    lines.append(f"  Amber outside wrapper / MD step            {fmt(layer.get('amber_outside_wrapper_per_md_step_s'),4)} s")
    lines.append(f"  Wrapper outside active server / QM eval    {fmt(layer.get('wrapper_minus_server_worker_per_eval_s'),4)} s")
    lines.append(f"  Server outside engine / QM eval            {fmt(layer.get('server_worker_minus_engine_per_eval_s'),4)} s")
    lines.append("")
    lines.append("MEDIAN ENGINE COMPONENTS (s/evaluation)")
    parts = []
    for k in engine_components:
        m = summary["engine_timings"][k]["median"]
        if m is not None:
            parts.append((m, k))
    for m, k in sorted(parts, reverse=True):
        frac = 100*m/med_engine if med_engine else float("nan")
        lines.append(f"  {k:28s} {m:9.4f}   ({frac:5.1f}% of median engine)")
    lines.append(f"  {'compute_total_s':28s} {fmt(med_engine,4):>9s}")
    lines.append("")
    lines.append("SERVER I/O / ORCHESTRATION")
    for k in ("request_npz_write_s", "request_json_write_s", "result_json_write_s", "engine_init_or_update_s", "thread_start_delay_s"):
        lines.append(f"  {k:28s} median {fmt(summary['server_timings'][k]['median'],5)} s")
    lines.append("")
    lines.append("CLIENT / PROCESS")
    lines.append(f"  Full wrapper lifetime median               {fmt(summary['wrapper_timings']['elapsed_s']['median'],4)} s")
    lines.append(f"  Python body median                         {fmt(summary['client_timings']['python_total_s']['median'],4)} s")
    lines.append(f"  Shell+interpreter startup/import residual  {fmt(summary['wrapper_timings']['startup_import_shell_s']['median'],4)} s")
    lines.append(f"  Input-file parsing median                   {fmt(summary['client_timings']['parse_input_files_s']['median'],4)} s")
    lines.append(f"  HELLO roundtrip median                      {fmt(summary['client_timings']['hello_roundtrip_s']['median'],4)} s")
    lines.append(f"  SUBMIT roundtrip median                     {fmt(summary['client_timings']['submit_roundtrip_s']['median'],4)} s")
    lines.append(f"  Wait/result median                          {fmt(summary['client_timings']['wait_result_s']['median'],4)} s")
    lines.append(f"  Poll count median                           {fmt(stats([r.get('poll_count') for r in client])['median'],1)}")
    _poll_rx = transport_summary.get("rx:STATUS", {})
    _poll_print = transport_summary.get("print_rx:STATUS", {})
    _poll_tx = transport_summary.get("tx:POLL_STATUS", {})
    lines.append(f"  Server STATUS polls total                   {_poll_rx.get('count','n/a')}")
    lines.append(f"  Server RX STATUS decode time total          {fmt(_poll_rx.get('seconds'),4)} s")
    lines.append(f"  Server flushed RX STATUS print time total   {fmt(_poll_print.get('seconds'),4)} s")
    lines.append(f"  Server POLL STATUS send time total          {fmt(_poll_tx.get('seconds'),4)} s")
    lines.append(f"  Added server-profile write median           {fmt(summary['client_timings']['server_profile_write_s']['median'],5)} s/eval")
    lines.append("")
    lines.append("nMM CHANGE TEST")
    nm = summary["nmm_analysis"]
    lines.append(f"  Changed / unchanged requests                {nm['changed_count']} / {nm['unchanged_count']}")
    lines.append(f"  Server median changed / unchanged           {fmt(nm['median_server_worker_changed_s'],4)} / {fmt(nm['median_server_worker_unchanged_s'],4)} s")
    lines.append(f"  Engine median changed / unchanged           {fmt(nm['median_engine_changed_s'],4)} / {fmt(nm['median_engine_unchanged_s'],4)} s")
    lines.append(f"  SCF median changed / unchanged              {fmt(nm['median_scf_changed_s'],4)} / {fmt(nm['median_scf_unchanged_s'],4)} s")
    lines.append(f"  MM-charge setup changed / unchanged         {fmt(nm['median_mm_charge_setup_changed_s'],5)} / {fmt(nm['median_mm_charge_setup_unchanged_s'],5)} s")
    lines.append("")
    lines.append("HYPOTHESIS INDICATORS")
    lines.append(f"  SCF fraction of engine                      {fmt(ht['scf_fraction_of_engine_median'],3)}")
    lines.append(f"  (QM+MM gradients) / SCF                    {fmt(ht['gradients_vs_scf_ratio'],3)}")
    lines.append(f"  D2H fraction of engine                      {fmt(ht['d2h_fraction_of_engine_median'],3)}")
    lines.append(f"  Diagnostic request/result file I/O          {fmt(ht['diagnostic_file_io_median_s'],4)} s/eval")
    lines.append(f"  nMM-change server penalty ratio             {fmt(ht['nmm_change_penalty_ratio_server_median'],3)}x")
    lines.append(f"  CuPy pool growth                            {fmt(ht['cupy_pool_growth_mb'],1)} MB")
    lines.append("")
    lines.append("FILES")
    lines.append(f"  JSON summary: {out_json.name}")
    lines.append(f"  Per-request merged table: {merged_path.name}")

    report_path = Path(args.output_prefix + "_report.txt")
    report_path.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\nWrote {out_json}")
    print(f"Wrote {merged_path}")
    print(f"Wrote {report_path}")


if __name__ == "__main__":
    main()
