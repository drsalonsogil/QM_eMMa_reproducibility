#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import socket
import sys
import time
from pathlib import Path

PROCESS_T0 = time.perf_counter()
IMPORT_T0 = time.perf_counter()
import numpy as np
from wire_protocol import recv_message, send_message
IMPORT_S = time.perf_counter() - IMPORT_T0


def eprint(*args):
    print(*args, file=sys.stderr, flush=True)


def append_jsonl(path, record):
    if not path:
        return
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a") as f:
        f.write(json.dumps(record, separators=(",", ":")) + "\n")


def read_tc_input(path):
    opts = {}
    for raw in Path(path).read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        key = parts[0].lower()
        val = parts[1].strip() if len(parts) > 1 else ""
        opts[key] = val
    return opts


def read_xyz(path):
    lines = Path(path).read_text().splitlines()
    n = int(lines[0].split()[0])
    symbols = []
    xyz = []
    for line in lines[2:]:
        if not line.strip():
            continue
        p = line.split()
        if len(p) < 4:
            continue
        symbols.append(p[0])
        xyz.append([float(p[1]), float(p[2]), float(p[3])])
        if len(symbols) == n:
            break
    if len(symbols) != n:
        raise RuntimeError(f"{path}: expected {n} atoms, parsed {len(symbols)}")
    return symbols, np.asarray(xyz, dtype=float)


def read_point_charges(path):
    lines = Path(path).read_text().splitlines()
    n = int(lines[0].split()[0])
    q = []
    xyz = []
    for line in lines[1:]:
        if not line.strip():
            continue
        p = line.split()
        if len(p) < 4:
            continue
        q.append(float(p[0]))
        xyz.append([float(p[1]), float(p[2]), float(p[3])])
        if len(q) == n:
            break
    if len(q) != n:
        raise RuntimeError(f"{path}: expected {n} charges, parsed {len(q)}")
    return np.asarray(q, dtype=float), np.asarray(xyz, dtype=float)


def find_input_arg(argv):
    for a in argv[1:]:
        if a.startswith("--"):
            continue
        if Path(a).is_file():
            return a
    raise RuntimeError(f"No TeraChem input deck found in argv={argv!r}")


def wait_for_result(sock, poll=None, timeout=900.0):
    if poll is None:
        poll = float(os.environ.get("G4P_POLL_INTERVAL", "0.05"))
    t0 = time.perf_counter()
    polls = 0
    poll_roundtrip_s = 0.0
    result_roundtrip_s = 0.0
    while True:
        p0 = time.perf_counter()
        send_message(sock, "STATUS", {})
        mtype, meta, arrays, _ = recv_message(sock)
        poll_roundtrip_s += time.perf_counter() - p0
        polls += 1
        if mtype != "STATUS":
            raise RuntimeError(f"Expected STATUS, got {mtype}")
        state = meta.get("state")
        if state == "completed":
            r0 = time.perf_counter()
            send_message(sock, "RESULT", {})
            mtype, meta, arrays, _ = recv_message(sock)
            result_roundtrip_s = time.perf_counter() - r0
            if mtype == "ERROR":
                raise RuntimeError(meta.get("error", "server error"))
            if mtype != "RESULT":
                raise RuntimeError(f"Expected RESULT, got {mtype}")
            return meta, arrays, {
                "wait_result_s": time.perf_counter() - t0,
                "poll_count": polls,
                "poll_roundtrip_s": poll_roundtrip_s,
                "result_roundtrip_s": result_roundtrip_s,
            }
        if state == "error":
            r0 = time.perf_counter()
            send_message(sock, "RESULT", {})
            mtype, meta, arrays, _ = recv_message(sock)
            result_roundtrip_s = time.perf_counter() - r0
            raise RuntimeError(meta.get("error", "server error"))
        if time.perf_counter() - t0 > timeout:
            raise TimeoutError(f"GPU4PySCF server timed out after {timeout}s")
        time.sleep(poll)


def f3(v):
    x, y, z = [float(x) for x in v]
    return f"{x:16.10f} {y:16.10f} {z:16.10f} "


def emit_amber_terachem_output(energy, gqm, gmm):
    print(f"FINAL ENERGY: {float(energy):.14f} a.u.")
    print("        dE/dX            dE/dY            dE/dZ")
    for v in np.asarray(gqm):
        print(f3(v))
    if len(gmm):
        print("        MM / Point charge part")
        for v in np.asarray(gmm):
            print(f3(v))


def main():
    rec = {
        "pid": os.getpid(),
        "timestamp_start": time.time(),
        "python_import_s": float(IMPORT_S),
    }
    client_log = os.environ.get("G4P_CLIENT_PROFILE_LOG")
    try:
        t0 = time.perf_counter()
        inp = find_input_arg(sys.argv)
        opts = read_tc_input(inp)
        crdfile = opts.get("coordinates")
        if not crdfile:
            raise RuntimeError("TeraChem input has no 'coordinates' entry")
        symbols, qm = read_xyz(crdfile)
        ptfile = opts.get("pointcharges")
        if ptfile:
            mm_q, mm = read_point_charges(ptfile)
        else:
            mm_q = np.zeros(0, dtype=float)
            mm = np.zeros((0, 3), dtype=float)
        run = opts.get("run", "gradient").lower()
        if run not in ("gradient", "energy"):
            raise RuntimeError(f"Unsupported EXTERN run type {run!r}")
        charge = int(opts.get("charge", "0").split()[0])
        multiplicity = int(opts.get("spinmult", "1").split()[0])
        spin = multiplicity - 1
        method = opts.get("method", "pbe").split()[0]
        basis = opts.get("basis", "def2-svp").split()[0]
        rec["parse_input_files_s"] = time.perf_counter() - t0
        rec["n_qm"] = int(len(qm))
        rec["n_mm"] = int(len(mm))

        host = os.environ.get("G4P_EXTERN_HOST", "127.0.0.1")
        port = int(os.environ["G4P_EXTERN_PORT"])
        timeout = float(os.environ.get("G4P_EXTERN_TIMEOUT", "900"))
        meta = {
            "job_id": f"amber-extern-pid{os.getpid()}-{time.time_ns()}",
            "source_input": str(Path(inp).resolve()),
            "symbols": symbols,
            "units": "ANGSTROM",
            "charge": charge,
            "spin": spin,
            "multiplicity": multiplicity,
            "method": method,
            "basis": basis,
            "run": run,
            "conv_tol": float(os.environ.get("G4P_CONV_TOL", "1e-10")),
            "max_cycle": int(os.environ.get("G4P_MAX_CYCLE", "100")),
            "grid_level": int(os.environ.get("G4P_GRID_LEVEL", "3")),
        }
        rec["job_id"] = meta["job_id"]

        eprint(
            f"[g4p-extern] QM={len(qm)} MM={len(mm)} "
            f"charge={charge} mult={multiplicity} "
            f"{method}/{basis} -> {host}:{port}"
        )

        c0 = time.perf_counter()
        sock = socket.create_connection((host, port), timeout=30.0)
        rec["connect_s"] = time.perf_counter() - c0
        try:
            h0 = time.perf_counter()
            send_message(sock, "HELLO", {"client": "Amber EXTERN wrapper"})
            mtype, hello, _, _ = recv_message(sock)
            rec["hello_roundtrip_s"] = time.perf_counter() - h0
            if mtype != "HELLO_REPLY":
                raise RuntimeError(f"Bad server HELLO response {mtype}")

            s0 = time.perf_counter()
            send_message(
                sock,
                "SUBMIT",
                meta,
                {
                    "qm_coords": qm,
                    "mm_coords": mm,
                    "mm_charges": mm_q,
                },
            )
            mtype, st, _, _ = recv_message(sock)
            rec["submit_roundtrip_s"] = time.perf_counter() - s0
            if mtype != "STATUS" or st.get("state") not in ("accepted", "working"):
                raise RuntimeError(f"Server rejected job: {mtype} {st}")

            result_meta, arrays, waitstats = wait_for_result(sock, timeout=timeout)
            rec.update(waitstats)
        finally:
            sock.close()

        t0 = time.perf_counter()
        gqm = np.asarray(arrays["grad_qm"], dtype=float)
        gmm = np.asarray(arrays["grad_mm"], dtype=float)
        if gqm.shape != qm.shape:
            raise RuntimeError(f"QM gradient shape {gqm.shape} != {qm.shape}")
        if gmm.shape != mm.shape:
            raise RuntimeError(f"MM gradient shape {gmm.shape} != {mm.shape}")
        rec["postprocess_arrays_s"] = time.perf_counter() - t0

        rec["request_index"] = int(result_meta.get("request_index", -1))
        rec["server_worker_total_s"] = result_meta.get("server_worker_total_s")
        rec["compute_total_s"] = result_meta.get("compute_total_s")
        rec["scf_s"] = result_meta.get("scf_s")
        rec["scf_cycles"] = result_meta.get("scf_cycles")
        rec["mode"] = result_meta.get("mode")
        rec["delta_n_mm"] = result_meta.get("delta_n_mm")
        for _k in ("server_profile_write_s", "request_npz_write_s", "request_json_write_s",
                   "result_json_write_s", "engine_init_or_update_s", "thread_start_delay_s"):
            rec[_k] = result_meta.get(_k)

        eprint(
            f"[g4p-extern] E={result_meta['energy_Eh']:.14f} Eh "
            f"cycles={result_meta.get('scf_cycles')} "
            f"time={result_meta.get('compute_total_s'):.3f}s "
            f"mode={result_meta.get('mode')}"
        )

        t0 = time.perf_counter()
        emit_amber_terachem_output(result_meta["energy_Eh"], gqm, gmm)
        sys.stdout.flush()
        rec["emit_output_s"] = time.perf_counter() - t0
        rec["status"] = "OK"
        rec["python_total_s"] = time.perf_counter() - PROCESS_T0
        rec["timestamp_end"] = time.time()
        append_jsonl(client_log, rec)

    except Exception as exc:
        rec["status"] = "ERROR"
        rec["error"] = f"{type(exc).__name__}: {exc}"
        rec["python_total_s"] = time.perf_counter() - PROCESS_T0
        rec["timestamp_end"] = time.time()
        try:
            append_jsonl(client_log, rec)
        except Exception:
            pass
        raise


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        eprint(f"[g4p-extern] FATAL: {type(exc).__name__}: {exc}")
        raise
