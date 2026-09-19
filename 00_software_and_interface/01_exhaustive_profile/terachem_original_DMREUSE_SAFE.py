#!/home/santi/venvs/gpu4pyscf-cu12/bin/python
from __future__ import annotations

import json
import os
import socket
import sys
import time
from pathlib import Path

import numpy as np

from wire_protocol import recv_message, send_message


def eprint(*args):
    print(*args, file=sys.stderr, flush=True)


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


def wait_for_result(sock, poll=0.05, timeout=900.0):
    t0 = time.monotonic()
    while True:
        send_message(sock, "STATUS", {})
        mtype, meta, arrays, _ = recv_message(sock)
        if mtype != "STATUS":
            raise RuntimeError(f"Expected STATUS, got {mtype}")
        state = meta.get("state")
        if state == "completed":
            send_message(sock, "RESULT", {})
            mtype, meta, arrays, _ = recv_message(sock)
            if mtype == "ERROR":
                raise RuntimeError(meta.get("error", "server error"))
            if mtype != "RESULT":
                raise RuntimeError(f"Expected RESULT, got {mtype}")
            return meta, arrays
        if state == "error":
            send_message(sock, "RESULT", {})
            mtype, meta, arrays, _ = recv_message(sock)
            raise RuntimeError(meta.get("error", "server error"))
        if time.monotonic() - t0 > timeout:
            raise TimeoutError(f"GPU4PySCF server timed out after {timeout}s")
        time.sleep(poll)


def f3(v):
    x, y, z = [float(x) for x in v]
    return f"{x:16.10f} {y:16.10f} {z:16.10f} "


def emit_amber_terachem_output(energy, gqm, gmm):
    # Exact contract from Amber22 qm2_extern_tc_module::read_results:
    # energy marker in columns 1:14;
    # gradient/MM markers in columns 9:13 and 9:31;
    # rows read with (3(f16.10,1x)).
    print(f"FINAL ENERGY: {float(energy):.14f} a.u.")
    print("        dE/dX            dE/dY            dE/dZ")
    for v in np.asarray(gqm):
        print(f3(v))
    if len(gmm):
        print("        MM / Point charge part")
        for v in np.asarray(gmm):
            print(f3(v))


def main():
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

    eprint(
        f"[g4p-extern] QM={len(qm)} MM={len(mm)} "
        f"charge={charge} mult={multiplicity} "
        f"{method}/{basis} -> {host}:{port}"
    )

    with socket.create_connection((host, port), timeout=30.0) as sock:
        send_message(sock, "HELLO", {"client": "Amber EXTERN wrapper"})
        mtype, hello, _, _ = recv_message(sock)
        if mtype != "HELLO_REPLY":
            raise RuntimeError(f"Bad server HELLO response {mtype}")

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
        if mtype != "STATUS" or st.get("state") not in ("accepted", "working"):
            raise RuntimeError(f"Server rejected job: {mtype} {st}")

        result_meta, arrays = wait_for_result(sock, timeout=timeout)

    gqm = np.asarray(arrays["grad_qm"], dtype=float)
    gmm = np.asarray(arrays["grad_mm"], dtype=float)

    if gqm.shape != qm.shape:
        raise RuntimeError(f"QM gradient shape {gqm.shape} != {qm.shape}")
    if gmm.shape != mm.shape:
        raise RuntimeError(f"MM gradient shape {gmm.shape} != {mm.shape}")

    eprint(
        f"[g4p-extern] E={result_meta['energy_Eh']:.14f} Eh "
        f"cycles={result_meta.get('scf_cycles')} "
        f"time={result_meta.get('compute_total_s'):.3f}s "
        f"mode={result_meta.get('mode')}"
    )

    # stdout is redirected by Amber to tc_job.dat. Do not emit diagnostics here.
    emit_amber_terachem_output(
        result_meta["energy_Eh"],
        gqm,
        gmm,
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        eprint(f"[g4p-extern] FATAL: {type(exc).__name__}: {exc}")
        raise
