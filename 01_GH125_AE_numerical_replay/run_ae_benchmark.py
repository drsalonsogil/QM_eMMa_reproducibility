#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import gc
import json
import math
import time
from pathlib import Path

import cupy as cp
import numpy as np

from persistent_engine_optimized import GPU4PySCFEngine

CONFIGS = {
    "A": {"label": "reference: tol=1e-10 grid=3", "conv_tol": 1e-10, "grid_level": 3},
    "B": {"label": "TeraChem-like SCF tolerance: tol=1e-9 grid=3", "conv_tol": 1e-9, "grid_level": 3},
    "C": {"label": "lower grid only: tol=1e-10 grid=2", "conv_tol": 1e-10, "grid_level": 2},
    "D": {"label": "looser SCF + grid2: tol=1e-9 grid=2", "conv_tol": 1e-9, "grid_level": 2},
    "E": {"label": "aggressive grid: tol=1e-9 grid=1", "conv_tol": 1e-9, "grid_level": 1},
}


def load_request(path: Path):
    with np.load(path) as x:
        return {
            "qm": np.asarray(x["qm_coords_ang"], dtype=float),
            "mm": np.asarray(x["mm_coords_ang"], dtype=float),
            "q": np.asarray(x["mm_charges"], dtype=float),
            "symbols": [str(s) for s in x["symbols"]],
        }


def make_engine(req, cfg):
    return GPU4PySCFEngine(
        symbols=req["symbols"], mm_charges=req["q"],
        basis="def2-svp", xc="PBE", charge=0, spin=0,
        conv_tol=cfg["conv_tol"], max_cycle=100,
        grid_level=cfg["grid_level"], verbose=0,
        use_df=True, diis_space=None, dm_predictor="previous",
        # Benchmark timing must be CUDA-synchronized for fair attribution.
        sync_timing=True,
    )


def scalar_record(frame, key, cfg, req, result, wall_s, error=None):
    return {
        "frame": int(frame),
        "config": key,
        "label": cfg["label"],
        "conv_tol": cfg["conv_tol"],
        "grid_level": cfg["grid_level"],
        "n_qm": int(len(req["qm"])),
        "n_mm": int(len(req["q"])),
        "converged": bool(result is not None),
        "error": error or "",
        "cycles": None if result is None else result.scf_cycles,
        "molecule_update_s": None if result is None else result.molecule_update_seconds,
        "mf_setup_s": None if result is None else result.mf_setup_seconds,
        "scf_s": None if result is None else result.scf_seconds,
        "qm_grad_s": None if result is None else result.qm_grad_seconds,
        "mm_grad_s": None if result is None else result.mm_grad_seconds,
        "d2h_s": None if result is None else result.d2h_seconds,
        "total_s": None if result is None else result.total_seconds,
        "external_wall_s": float(wall_s),
        "energy_Eh": None if result is None else result.energy,
        "density_guess": "" if result is None else result.density_guess,
        "fallback": None if result is None else result.fallback_used,
    }


def write_checkpoint(path: Path, payload):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2))
    tmp.replace(path)


def main():
    ap = argparse.ArgumentParser(description="Interleaved A-E GH125 SCF/grid replay benchmark")
    ap.add_argument("capture_dir")
    ap.add_argument("--warmup", type=int, default=10,
                    help="Frames kept in density history but excluded from statistical conclusions")
    ap.add_argument("--output", default="AE_raw_results.json")
    args = ap.parse_args()

    cap = Path(args.capture_dir)
    files = sorted(cap.glob("request_*.npz"))
    if len(files) < args.warmup + 20:
        raise RuntimeError(f"Need at least {args.warmup+20} captured frames; found {len(files)}")

    first = load_request(files[0])
    engines = {k: make_engine(first, cfg) for k, cfg in CONFIGS.items()}
    rows = []
    detailed = []
    prev_nmm = None
    tstudy = time.perf_counter()

    keys = list(CONFIGS)
    for iframe, f in enumerate(files):
        req = load_request(f)
        delta_nmm = None if prev_nmm is None else int(len(req["q"]) - prev_nmm)
        # Latin/rotating order: each configuration occupies each execution slot
        # equally often, reducing GPU warm-up/thermal/order bias.
        shift = iframe % len(keys)
        order = keys[shift:] + keys[:shift]
        frame_results = {}

        print(f"FRAME {iframe:03d}/{len(files)-1:03d} nMM={len(req['q'])} dMM={delta_nmm} order={','.join(order)}", flush=True)
        for key in order:
            cfg = CONFIGS[key]
            eng = engines[key]
            eng.mm_charges = req["q"]
            cp.cuda.Stream.null.synchronize()
            t0 = time.perf_counter()
            result = None
            err = None
            try:
                result = eng.compute(req["qm"], req["mm"], use_previous_density=(iframe > 0))
            except Exception as exc:
                err = f"{type(exc).__name__}: {exc}"
                # Preserve the study instead of aborting all variants. The failed
                # variant is recreated cold for the next frame.
                engines[key] = make_engine(req, cfg)
            cp.cuda.Stream.null.synchronize()
            wall = time.perf_counter() - t0
            frame_results[key] = result
            rec = scalar_record(iframe, key, cfg, req, result, wall, err)
            rec["delta_n_mm"] = delta_nmm
            rec["analysis_frame"] = bool(iframe >= args.warmup)
            rows.append(rec)
            if result is not None:
                print(f"  {key}: cyc={result.scf_cycles:2d} scf={result.scf_seconds:7.4f}s total={result.total_seconds:7.4f}s", flush=True)
            else:
                print(f"  {key}: FAILED {err}", flush=True)

        # Paired accuracy is always measured against A at the exact same frame.
        ref = frame_results.get("A")
        frame_detail = {"frame": iframe, "n_mm": len(req["q"]), "delta_n_mm": delta_nmm, "variants": {}}
        for key in keys:
            r = frame_results.get(key)
            z = {}
            if r is not None:
                z.update({
                    "energy_Eh": r.energy, "cycles": r.scf_cycles,
                    "scf_s": r.scf_seconds, "qm_grad_s": r.qm_grad_seconds,
                    "mm_grad_s": r.mm_grad_seconds, "total_s": r.total_seconds,
                    "fallback": r.fallback_used, "density_guess": r.density_guess,
                })
            if ref is not None and r is not None:
                dq = np.asarray(r.grad_qm) - np.asarray(ref.grad_qm)
                dm = np.asarray(r.grad_mm) - np.asarray(ref.grad_mm)
                refq = np.asarray(ref.grad_qm)
                refm = np.asarray(ref.grad_mm)
                z.update({
                    "dE_signed_Eh": float(r.energy-ref.energy),
                    "dE_abs_Eh": float(abs(r.energy-ref.energy)),
                    "qm_grad_rms_diff_EhBohr": float(np.sqrt(np.mean(dq*dq))),
                    "qm_grad_max_diff_EhBohr": float(np.max(np.abs(dq))),
                    "mm_grad_rms_diff_EhBohr": float(np.sqrt(np.mean(dm*dm))) if dm.size else 0.0,
                    "mm_grad_max_diff_EhBohr": float(np.max(np.abs(dm))) if dm.size else 0.0,
                    "qm_grad_ref_rms_EhBohr": float(np.sqrt(np.mean(refq*refq))),
                    "mm_grad_ref_rms_EhBohr": float(np.sqrt(np.mean(refm*refm))) if refm.size else 0.0,
                })
            frame_detail["variants"][key] = z
        detailed.append(frame_detail)
        prev_nmm = len(req["q"])

        write_checkpoint(Path(args.output), {
            "configs": CONFIGS, "warmup": args.warmup,
            "captured_frames": len(files), "completed_frames": iframe+1,
            "elapsed_s": time.perf_counter()-tstudy,
            "rows": rows, "frames": detailed,
        })
        gc.collect()

    payload = {
        "configs": CONFIGS, "warmup": args.warmup,
        "captured_frames": len(files), "completed_frames": len(files),
        "elapsed_s": time.perf_counter()-tstudy,
        "rows": rows, "frames": detailed,
    }
    write_checkpoint(Path(args.output), payload)
    print(f"A-E replay complete: {len(files)} frames x {len(keys)} configs", flush=True)


if __name__ == "__main__":
    main()
