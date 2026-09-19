from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
import traceback
from pathlib import Path

import numpy as np

from persistent_engine_optimized import GPU4PySCFEngine


def read_tc_input(path: Path):
    opts = {}
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        opts[parts[0].lower()] = parts[1].strip() if len(parts) > 1 else ""
    return opts


def read_xyz(path: Path):
    lines = path.read_text().splitlines()
    n = int(lines[0].split()[0])
    symbols = []
    xyz = np.empty((n, 3), dtype=float)
    j = 0
    for line in lines[2:]:
        if not line.strip():
            continue
        p = line.split()
        if len(p) < 4:
            continue
        symbols.append(p[0])
        xyz[j] = (float(p[1]), float(p[2]), float(p[3]))
        j += 1
        if j == n:
            break
    if j != n:
        raise RuntimeError(f"{path}: expected {n} atoms, parsed {j}")
    return symbols, xyz


def read_point_charges(path: Path):
    lines = path.read_text().splitlines()
    n = int(lines[0].split()[0])
    q = np.empty(n, dtype=float)
    xyz = np.empty((n, 3), dtype=float)
    j = 0
    for line in lines[1:]:
        if not line.strip():
            continue
        p = line.split()
        if len(p) < 4:
            continue
        q[j] = float(p[0])
        xyz[j] = (float(p[1]), float(p[2]), float(p[3]))
        j += 1
        if j == n:
            break
    if j != n:
        raise RuntimeError(f"{path}: expected {n} charges, parsed {j}")
    return q, xyz


def f3(v):
    return f"{float(v[0]):16.10f} {float(v[1]):16.10f} {float(v[2]):16.10f} "


def write_amber_output_stream(f, energy, gqm, gmm):
    # Exact Amber22 qm2_extern_tc_module contract retained from the validated wrapper.
    f.write(f"FINAL ENERGY: {float(energy):.14f} a.u.\n")
    f.write("        dE/dX            dE/dY            dE/dZ\n")
    for v in np.asarray(gqm):
        f.write(f3(v) + "\n")
    if len(gmm):
        f.write("        MM / Point charge part\n")
        for v in np.asarray(gmm):
            f.write(f3(v) + "\n")


def signature(symbols, basis, method, charge, spin, conv_tol, max_cycle, grid_level):
    return (
        tuple(symbols), str(basis).lower(), str(method).upper(), int(charge), int(spin),
        float(conv_tol), int(max_cycle), int(grid_level),
        os.environ.get("G4P_USE_DF", "1"),
        os.environ.get("G4P_DIIS_SPACE", ""),
        os.environ.get("G4P_DM_PREDICTOR", "previous"),
    )


class DirectDaemon:
    def __init__(self, args):
        self.args = args
        self.engine = None
        self.sig = None
        self.prev_nmm = None
        self.rows = []
        self.started = time.perf_counter()
        self.result_fifo = Path(args.result_fifo)
        self.error_file = Path(args.error_file)
        self.metrics_path = Path(args.metrics)
        self.live_path = Path(args.live)
        self.checkpoint_stride = int(os.environ.get("G4P_CHECKPOINT_STRIDE", "100"))
        self.live_stride = int(os.environ.get("G4P_LIVE_STRIDE", "10"))
        cap = os.environ.get("G4P_CAPTURE_DIR", "").strip()
        self.capture_dir = Path(cap).resolve() if cap else None
        if self.capture_dir is not None:
            self.capture_dir.mkdir(parents=True, exist_ok=True)

    def make_engine(self, symbols, q, basis, method, charge, spin, conv_tol, max_cycle, grid_level):
        use_df = os.environ.get("G4P_USE_DF", "1").lower() not in {"0", "false", "no"}
        diis_s = os.environ.get("G4P_DIIS_SPACE", "").strip()
        predictor = os.environ.get("G4P_DM_PREDICTOR", "previous")
        sync = os.environ.get("G4P_SYNC_TIMING", "0").lower() in {"1", "true", "yes"}
        return GPU4PySCFEngine(
            symbols=symbols, mm_charges=q, basis=basis, xc=method,
            charge=charge, spin=spin, conv_tol=conv_tol, max_cycle=max_cycle,
            grid_level=grid_level, verbose=0, use_df=use_df,
            diis_space=(int(diis_s) if diis_s else None),
            dm_predictor=predictor, sync_timing=sync,
        )

    def handle(self, token, workdir, inp_name):
        t_req = time.perf_counter()
        wd = Path(workdir)
        inp = Path(inp_name)
        if not inp.is_absolute():
            inp = wd / inp

        t0 = time.perf_counter()
        opts = read_tc_input(inp)
        crdfile = opts.get("coordinates")
        if not crdfile:
            raise RuntimeError("TeraChem input has no coordinates entry")
        crdpath = Path(crdfile)
        if not crdpath.is_absolute():
            crdpath = wd / crdpath
        symbols, qm = read_xyz(crdpath)

        ptfile = opts.get("pointcharges")
        if ptfile:
            ptpath = Path(ptfile)
            if not ptpath.is_absolute():
                ptpath = wd / ptpath
            q, mm = read_point_charges(ptpath)
        else:
            q = np.zeros(0, dtype=float)
            mm = np.zeros((0,3), dtype=float)
        parse_s = time.perf_counter() - t0

        run = opts.get("run", "gradient").lower()
        if run not in ("gradient", "energy"):
            raise RuntimeError(f"Unsupported EXTERN run type {run!r}")
        charge = int(opts.get("charge", "0").split()[0])
        multiplicity = int(opts.get("spinmult", "1").split()[0])
        spin = multiplicity - 1
        method = opts.get("method", "pbe").split()[0]
        basis = opts.get("basis", "def2-svp").split()[0]
        conv_tol = float(os.environ.get("G4P_CONV_TOL", "1e-10"))
        max_cycle = int(os.environ.get("G4P_MAX_CYCLE", "100"))
        grid_level = int(os.environ.get("G4P_GRID_LEVEL", "3"))

        sig = signature(symbols, basis, method, charge, spin, conv_tol, max_cycle, grid_level)
        mode = "CONTINUE"
        if self.engine is None or sig != self.sig:
            self.engine = self.make_engine(symbols, q, basis, method, charge, spin,
                                           conv_tol, max_cycle, grid_level)
            self.sig = sig
            use_dm = False
            mode = "NEW_CONDITION"
        else:
            self.engine.mm_charges = q
            use_dm = True

        nmm = int(len(q))
        delta = None if self.prev_nmm is None else nmm - self.prev_nmm

        # Capture the exact Amber-generated electronic problem before evaluation.
        # np.savez (uncompressed) is intentional: this is a benchmark capture and
        # avoids adding compression CPU cost to the MD prefix.
        if self.capture_dir is not None:
            idx = len(self.rows)
            np.savez(
                self.capture_dir / f"request_{idx:03d}.npz",
                qm_coords_ang=np.asarray(qm, dtype=float),
                mm_coords_ang=np.asarray(mm, dtype=float),
                mm_charges=np.asarray(q, dtype=float),
                symbols=np.asarray(symbols, dtype="U4"),
            )

        result = self.engine.compute(qm, mm, use_previous_density=use_dm)

        t0 = time.perf_counter()
        # Stream directly to the fixed result FIFO.  The short-lived shell shim
        # is already blocked in cat(1), and Amber redirects its stdout to tc_job.dat.
        # This avoids a second per-step response file.
        with self.result_fifo.open("w") as f:
            write_amber_output_stream(f, result.energy, result.grad_qm, result.grad_mm)
        output_s = time.perf_counter() - t0

        row = {
            "request": len(self.rows),
            "mode": mode,
            "n_qm": int(len(qm)),
            "n_mm": nmm,
            "delta_n_mm": delta,
            "n_mm_changed": bool(delta not in (None, 0)),
            "parse_input_s": parse_s,
            "molecule_update_s": result.molecule_update_seconds,
            "mf_setup_s": result.mf_setup_seconds,
            "scf_s": result.scf_seconds,
            "scf_cycles": result.scf_cycles,
            "qm_grad_s": result.qm_grad_seconds,
            "mm_grad_s": result.mm_grad_seconds,
            "d2h_s": result.d2h_seconds,
            "compute_total_s": result.total_seconds,
            "format_output_s": output_s,
            "daemon_request_total_s": time.perf_counter() - t_req,
            "energy_Eh": result.energy,
            "density_guess": result.density_guess,
            "fallback_used": result.fallback_used,
            "use_df": self.engine.use_df,
            "dm_predictor": self.engine.dm_predictor,
            "diis_space": self.engine.diis_space,
            "sync_timing": self.engine.sync_timing,
        }
        self.rows.append(row)
        self.prev_nmm = nmm

        n = len(self.rows)
        if self.live_stride > 0 and n % self.live_stride == 0:
            self.write_live(row)
        if self.checkpoint_stride > 0 and n % self.checkpoint_stride == 0:
            self.write_metrics(checkpoint=True)
        if n == 1 or n % 100 == 0:
            print(
                f"STEP {n:4d} nMM={nmm:4d} dMM={delta} cycles={result.scf_cycles} "
                f"compute={result.total_seconds:.3f}s request={row['daemon_request_total_s']:.3f}s",
                flush=True,
            )
        return None

    def write_live(self, row):
        tmp = self.live_path.with_suffix(self.live_path.suffix + ".tmp")
        tmp.write_text(json.dumps({"requests": len(self.rows), "last": row}, indent=2))
        os.replace(tmp, self.live_path)

    def write_metrics(self, checkpoint=False):
        payload = {
            "version": "OPTIMIZED_SAFE_v3",
            "requests": len(self.rows),
            "wall_daemon_s": time.perf_counter() - self.started,
            "settings": {
                "use_df": os.environ.get("G4P_USE_DF", "1"),
                "dm_predictor": os.environ.get("G4P_DM_PREDICTOR", "previous"),
                "diis_space": os.environ.get("G4P_DIIS_SPACE", ""),
                "sync_timing": os.environ.get("G4P_SYNC_TIMING", "0"),
            },
            "rows": self.rows,
        }
        target = self.metrics_path if not checkpoint else self.metrics_path.with_name(self.metrics_path.stem + "_checkpoint.json")
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2))
        os.replace(tmp, target)

        csv_path = self.metrics_path.with_suffix(".csv") if not checkpoint else self.metrics_path.with_name(self.metrics_path.stem + "_checkpoint.csv")
        if self.rows:
            tmpcsv = csv_path.with_suffix(csv_path.suffix + ".tmp")
            with tmpcsv.open("w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(self.rows[0].keys()))
                w.writeheader(); w.writerows(self.rows)
            os.replace(tmpcsv, csv_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--request-fifo", required=True)
    ap.add_argument("--done-fifo", required=True)
    ap.add_argument("--result-fifo", required=True)
    ap.add_argument("--error-file", required=True)
    ap.add_argument("--ready-file", required=True)
    ap.add_argument("--metrics", required=True)
    ap.add_argument("--live", required=True)
    args = ap.parse_args()

    req_fifo = Path(args.request_fifo)
    done_fifo = Path(args.done_fifo)
    daemon = DirectDaemon(args)

    Path(args.ready_file).write_text(json.dumps({
        "pid": os.getpid(),
        "request_fifo": str(req_fifo.resolve()),
        "done_fifo": str(done_fifo.resolve()),
        "mode": "persistent_direct_fifo",
    }, indent=2))
    print(f"DIRECT_DAEMON_READY pid={os.getpid()}", flush=True)

    stopping = False
    while not stopping:
        # Each Amber wrapper is short lived.  Re-open the FIFO after each writer
        # closes; only one EXTERN call is active at a time in this sander workflow.
        with req_fifo.open("r") as rf:
            for raw in rf:
                line = raw.rstrip("\n")
                if not line:
                    continue
                if line == "__STOP__":
                    stopping = True
                    break
                parts = line.split("\t", 2)
                if len(parts) != 3:
                    print(f"BAD_REQUEST_LINE {line!r}", file=sys.stderr, flush=True)
                    continue
                token, workdir, inp = parts
                status = "OK"
                try:
                    daemon.handle(token, workdir, inp)
                except Exception as exc:
                    status = "ERROR"
                    tb = traceback.format_exc()
                    daemon.error_file.write_text(tb)
                    # Release the shell shim blocked on the result FIFO, but send no
                    # bogus TeraChem output.  The subsequent ERROR status makes the
                    # wrapper return non-zero to Amber.
                    with daemon.result_fifo.open("w"):
                        pass
                    print(f"REQUEST_ERROR token={token} {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
                # The wrapper keeps done_fifo open read/write, so this open cannot deadlock.
                with done_fifo.open("w") as df:
                    df.write(f"{token}\t{status}\n")
                    df.flush()

    daemon.write_metrics(checkpoint=False)
    print(f"DIRECT_DAEMON_STOPPED requests={len(daemon.rows)}", flush=True)


if __name__ == "__main__":
    main()
