from __future__ import annotations

import argparse
import json
import socket
import threading
import time
import traceback
from pathlib import Path

import numpy as np

from persistent_engine import GPU4PySCFEngine
from wire_protocol import recv_message, send_message


SERVER_NAME = "GPU4PySCF Amber-EXTERN Persistent Server"
PROTOCOL_VERSION = 2


def signature_from(meta):
    """Signature of the QM electronic space, not the external MM list."""
    symbols = tuple(str(x) for x in meta["symbols"])
    return {
        "symbols": symbols,
        "n_qm": len(symbols),
        "basis": str(meta.get("basis", "def2-svp")).lower(),
        "method": str(meta.get("method", "PBE")).upper(),
        "charge": int(meta.get("charge", 0)),
        "spin": int(meta.get("spin", 0)),
        "conv_tol": float(meta.get("conv_tol", 1e-10)),
        "max_cycle": int(meta.get("max_cycle", 100)),
        "grid_level": int(meta.get("grid_level", 3)),
    }


class State:
    def __init__(self, outdir):
        self.lock = threading.RLock()
        self.profile_lock = threading.Lock()
        self.engine = None
        self.engine_signature = None
        self.job_state = "idle"
        self.job_id = None
        self.result = None
        self.error = None
        self.jobs_completed = 0
        self.request_counter = 0
        self.previous_n_mm = None
        self.outdir = Path(outdir)
        self.outdir.mkdir(parents=True, exist_ok=True)
        self.server_profile_path = self.outdir / "server_profile.jsonl"
        self.transport_summary_path = self.outdir / "server_transport_summary.json"
        self.transport_aggregate = {}

    def _append_jsonl(self, path, record):
        line = json.dumps(record, separators=(",", ":")) + "\n"
        with self.profile_lock:
            with path.open("a") as f:
                f.write(line)

    def acc_transport(self, key, seconds=0.0, nbytes=0):
        with self.profile_lock:
            x = self.transport_aggregate.setdefault(str(key), {"count": 0, "seconds": 0.0, "bytes": 0})
            x["count"] += 1
            x["seconds"] += float(seconds)
            x["bytes"] += int(nbytes)

    def write_transport_summary(self):
        self.transport_summary_path.write_text(json.dumps(self.transport_aggregate, indent=2))

    def status(self):
        with self.lock:
            return {
                "state": self.job_state,
                "job_id": self.job_id,
                "jobs_completed": self.jobs_completed,
                "engine_initialized": self.engine is not None,
                "engine_signature": self.engine_signature,
                "error": self.error,
            }

    def submit(self, meta, arrays):
        submit_t = time.perf_counter()
        with self.lock:
            if self.job_state == "working":
                return False, "busy"
            self.job_id = str(meta.get("job_id", f"extern-{self.request_counter:06d}"))
            self.job_state = "working"
            self.result = None
            self.error = None
            req_index = self.request_counter
            self.request_counter += 1

        t = threading.Thread(
            target=self._run,
            args=(req_index, dict(meta), dict(arrays), submit_t),
            daemon=True,
        )
        t.start()
        return True, "accepted"

    def _validate(self, qm, mm, q):
        if qm.ndim != 2 or qm.shape[1] != 3:
            raise ValueError(f"qm_coords must be (N,3), got {qm.shape}")
        if mm.ndim != 2 or mm.shape[1] != 3:
            raise ValueError(f"mm_coords must be (M,3), got {mm.shape}")
        if q.ndim != 1 or len(q) != len(mm):
            raise ValueError(f"MM charges/coords mismatch: {q.shape}, {mm.shape}")

    def _run(self, idx, meta, arrays, submit_t):
        worker_t0 = time.perf_counter()
        profile = {
            "request_index": idx,
            "job_id": str(meta.get("job_id", "")),
            "thread_start_delay_s": float(worker_t0 - submit_t),
            "timestamp_start": time.time(),
        }
        try:
            t0 = time.perf_counter()
            qm = np.asarray(arrays["qm_coords"], dtype=float)
            mm = np.asarray(arrays["mm_coords"], dtype=float)
            q = np.asarray(arrays["mm_charges"], dtype=float)
            self._validate(qm, mm, q)

            units = str(meta.get("units", "ANGSTROM")).upper()
            if units in ("ANGSTROM", "ANG", "A"):
                qm_ang, mm_ang = qm, mm
            elif units in ("BOHR", "AU", "A.U."):
                f = 0.529177210903
                qm_ang, mm_ang = qm*f, mm*f
            else:
                raise ValueError(f"Unsupported coordinate units {units!r}")
            profile["server_array_validate_units_s"] = time.perf_counter() - t0

            t0 = time.perf_counter()
            sig = signature_from(meta)
            with self.lock:
                reuse = self.engine is not None and self.engine_signature == sig
                eng = self.engine
                previous_n_mm = self.previous_n_mm

            current_n_mm = int(len(mm))
            n_mm_changed = previous_n_mm is not None and current_n_mm != previous_n_mm
            delta_n_mm = None if previous_n_mm is None else current_n_mm - previous_n_mm
            profile["signature_state_s"] = time.perf_counter() - t0

            t0 = time.perf_counter()
            if not reuse:
                eng = GPU4PySCFEngine(
                    symbols=meta["symbols"],
                    mm_charges=q,
                    basis=meta.get("basis", "def2-svp"),
                    xc=meta.get("method", "PBE"),
                    charge=int(meta.get("charge", 0)),
                    spin=int(meta.get("spin", 0)),
                    conv_tol=float(meta.get("conv_tol", 1e-10)),
                    max_cycle=int(meta.get("max_cycle", 100)),
                    grid_level=int(meta.get("grid_level", 3)),
                    verbose=0,
                )
                use_dm = False
                mode = "NEW_CONDITION"
            else:
                # Same production behavior: current MM charges are refreshed;
                # only previous converged QM density is reused as dm0.
                eng.mm_charges = q
                use_dm = True
                mode = "CONTINUE"
            profile["engine_init_or_update_s"] = time.perf_counter() - t0

            # Preserve the existing diagnostic I/O and measure its real cost.
            t0 = time.perf_counter()
            np.savez_compressed(
                self.outdir / f"request_{idx:03d}.npz",
                qm_coords_ang=qm_ang,
                mm_coords_ang=mm_ang,
                mm_charges=q,
                symbols=np.asarray(meta["symbols"], dtype="U3"),
            )
            profile["request_npz_write_s"] = time.perf_counter() - t0

            request_summary = {
                "request_index": idx,
                "mode": mode,
                "n_qm": int(len(qm)),
                "n_mm": current_n_mm,
                "previous_n_mm": previous_n_mm,
                "delta_n_mm": delta_n_mm,
                "n_mm_changed": bool(n_mm_changed),
                "reuse_density_requested": bool(use_dm),
                "mm_charge_sum": float(np.sum(q)),
                "qm_charge": int(meta.get("charge", 0)),
                "spin": int(meta.get("spin", 0)),
                "multiplicity": int(meta.get("spin", 0)) + 1,
                "method": str(meta.get("method", "PBE")),
                "basis": str(meta.get("basis", "def2-svp")),
                "run": str(meta.get("run", "gradient")),
                "units": "ANGSTROM",
                "symbols": list(meta["symbols"]),
                "source_input": meta.get("source_input"),
            }
            t0 = time.perf_counter()
            (self.outdir / f"request_{idx:03d}.json").write_text(
                json.dumps(request_summary, indent=2)
            )
            profile["request_json_write_s"] = time.perf_counter() - t0

            t0 = time.perf_counter()
            result = eng.compute(qm_ang, mm_ang, use_previous_density=use_dm)
            profile["engine_compute_call_s"] = time.perf_counter() - t0

            t0 = time.perf_counter()
            result_meta = {
                **request_summary,
                "energy_Eh": result.energy,
                "converged": result.converged,
                "scf_cycles": result.scf_cycles,
                "build_s": result.build_seconds,
                "scf_s": result.scf_seconds,
                "qm_grad_s": result.qm_grad_seconds,
                "mm_grad_s": result.mm_grad_seconds,
                "compute_total_s": result.total_seconds,
                "input_array_s": result.input_array_seconds,
                "mol_build_s": result.mol_build_seconds,
                "mf_setup_s": result.mf_setup_seconds,
                "density_fit_wrap_s": result.density_fit_wrap_seconds,
                "to_gpu_s": result.to_gpu_seconds,
                "mm_charge_setup_s": result.mm_charge_setup_seconds,
                "settings_s": result.settings_seconds,
                "make_rdm1_s": result.make_rdm1_seconds,
                "grad_object_s": result.grad_object_seconds,
                "d2h_s": result.d2h_seconds,
                "density_guess": result.density_guess,
                "fallback_used": result.fallback_used,
                "warm_attempt_s": result.warm_attempt_seconds,
                "warm_attempt_cycles": result.warm_attempt_cycles,
                "cold_attempt_s": result.cold_attempt_seconds,
                "cold_attempt_cycles": result.cold_attempt_cycles,
                "gpu_free_mb_before": result.gpu_free_mb_before,
                "gpu_free_mb": result.gpu_free_mb,
                "cupy_pool_total_mb_before": result.cupy_pool_total_mb_before,
                "cupy_pool_total_mb": result.cupy_pool_total_mb,
                "energy_units": "Eh",
                "gradient_units": "Eh/Bohr",
                "qm_grad_rms_Eh_Bohr": float(np.sqrt(np.mean(result.grad_qm**2))),
                "mm_grad_rms_Eh_Bohr": (
                    float(np.sqrt(np.mean(result.grad_mm**2)))
                    if result.grad_mm.size else 0.0
                ),
            }
            profile["result_meta_build_s"] = time.perf_counter() - t0

            t0 = time.perf_counter()
            (self.outdir / f"result_{idx:03d}.json").write_text(
                json.dumps(result_meta, indent=2)
            )
            profile["result_json_write_s"] = time.perf_counter() - t0

            profile.update({
                "mode": mode,
                "n_qm": int(len(qm)),
                "n_mm": current_n_mm,
                "previous_n_mm": previous_n_mm,
                "delta_n_mm": delta_n_mm,
                "n_mm_changed": bool(n_mm_changed),
                "reuse_density_requested": bool(use_dm),
                "density_guess": result.density_guess,
                "fallback_used": bool(result.fallback_used),
                "scf_cycles": result.scf_cycles,
                "build_s": result.build_seconds,
                "scf_s": result.scf_seconds,
                "qm_grad_s": result.qm_grad_seconds,
                "mm_grad_s": result.mm_grad_seconds,
                "d2h_s": result.d2h_seconds,
                "compute_total_s": result.total_seconds,
                "input_array_s": result.input_array_seconds,
                "mol_build_s": result.mol_build_seconds,
                "mf_setup_s": result.mf_setup_seconds,
                "density_fit_wrap_s": result.density_fit_wrap_seconds,
                "to_gpu_s": result.to_gpu_seconds,
                "mm_charge_setup_s": result.mm_charge_setup_seconds,
                "settings_s": result.settings_seconds,
                "make_rdm1_s": result.make_rdm1_seconds,
                "grad_object_s": result.grad_object_seconds,
                "gpu_free_mb_before": result.gpu_free_mb_before,
                "gpu_free_mb_after": result.gpu_free_mb,
                "cupy_pool_mb_before": result.cupy_pool_total_mb_before,
                "cupy_pool_mb_after": result.cupy_pool_total_mb,
            })

            # server_worker_total_s includes request diagnostic I/O + engine +
            # result JSON, but not idle waiting for Amber.
            profile["server_worker_total_s"] = time.perf_counter() - worker_t0
            profile["timestamp_end"] = time.time()

            # One compact line per request. This adds only a small profiling write.
            pt0 = time.perf_counter()
            self._append_jsonl(self.server_profile_path, profile)
            profile_write_s = time.perf_counter() - pt0

            # Expose the profiling write time to the client without rewriting the
            # per-request result JSON (which would perturb the I/O under study).
            result_meta["server_profile_write_s"] = float(profile_write_s)
            result_meta["server_worker_total_s"] = float(profile["server_worker_total_s"])
            result_meta["request_npz_write_s"] = float(profile["request_npz_write_s"])
            result_meta["request_json_write_s"] = float(profile["request_json_write_s"])
            result_meta["result_json_write_s"] = float(profile["result_json_write_s"])
            result_meta["engine_init_or_update_s"] = float(profile["engine_init_or_update_s"])
            result_meta["thread_start_delay_s"] = float(profile["thread_start_delay_s"])

            with self.lock:
                self.engine = eng
                self.engine_signature = sig
                self.previous_n_mm = current_n_mm
                self.result = (
                    result_meta,
                    {
                        "grad_qm": np.asarray(result.grad_qm, dtype=float),
                        "grad_mm": np.asarray(result.grad_mm, dtype=float),
                    },
                )
                self.job_state = "completed"
                self.jobs_completed += 1

        except Exception as exc:
            tb = traceback.format_exc()
            (self.outdir / f"ERROR_{idx:03d}.txt").write_text(tb)
            profile["server_worker_total_s"] = time.perf_counter() - worker_t0
            profile["error"] = f"{type(exc).__name__}: {exc}"
            profile["timestamp_end"] = time.time()
            try:
                self._append_jsonl(self.server_profile_path, profile)
            except Exception:
                pass
            with self.lock:
                self.error = f"{type(exc).__name__}: {exc}"
                self.result = ({"traceback": tb}, {})
                self.job_state = "error"


def serve_connection(conn, addr, state):
    print(f"CLIENT_CONNECTED {addr}", flush=True)
    try:
        while True:
            t0 = time.perf_counter()
            mtype, meta, arrays, nbytes = recv_message(conn)
            recv_s = time.perf_counter() - t0
            state.acc_transport(f"rx:{mtype}", recv_s, nbytes)
            p0 = time.perf_counter()
            print(f"RX {mtype} {nbytes} bytes", flush=True)
            state.acc_transport(f"print_rx:{mtype}", time.perf_counter()-p0, 0)

            if mtype == "HELLO":
                payload = {
                    "server": SERVER_NAME,
                    "protocol_version": PROTOCOL_VERSION,
                    "engine_initialized": state.engine is not None,
                    "semantics": "SAFE_DM_REUSE: reuse previous converged QM density across MM-membership changes; cold fallback on warm-SCF nonconvergence",
                    "output_energy": "Eh",
                    "output_gradient": "Eh/Bohr",
                }
                t0 = time.perf_counter()
                nb = send_message(conn, "HELLO_REPLY", payload)
                state.acc_transport("tx:HELLO_REPLY", time.perf_counter()-t0, nb)

            elif mtype == "SUBMIT":
                ok, status = state.submit(meta, arrays)
                payload = {**state.status(), "state": status}
                t0 = time.perf_counter()
                nb = send_message(conn, "STATUS", payload)
                state.acc_transport("tx:SUBMIT_STATUS", time.perf_counter()-t0, nb)

            elif mtype == "STATUS":
                t0 = time.perf_counter()
                nb = send_message(conn, "STATUS", state.status())
                state.acc_transport("tx:POLL_STATUS", time.perf_counter()-t0, nb)

            elif mtype == "RESULT":
                st = state.status()
                if st["state"] == "completed":
                    with state.lock:
                        mout, aout = state.result
                    t0 = time.perf_counter()
                    nb = send_message(conn, "RESULT", mout, aout)
                    state.acc_transport("tx:RESULT", time.perf_counter()-t0, nb)
                    with state.lock:
                        state.job_state = "idle"
                        state.result = None
                        state.error = None
                elif st["state"] == "error":
                    with state.lock:
                        mout, _ = state.result
                    t0 = time.perf_counter()
                    nb = send_message(conn, "ERROR", {"error": st["error"], **mout})
                    state.acc_transport("tx:ERROR", time.perf_counter()-t0, nb)
                    with state.lock:
                        state.job_state = "idle"
                        state.result = None
                        state.error = None
                else:
                    t0 = time.perf_counter()
                    nb = send_message(conn, "STATUS", st)
                    state.acc_transport("tx:RESULT_NOT_READY", time.perf_counter()-t0, nb)

            elif mtype == "SHUTDOWN":
                if state.status()["state"] == "working":
                    t0 = time.perf_counter()
                    nb = send_message(conn, "STATUS", {**state.status(), "state": "busy"})
                    state.acc_transport("tx:SHUTDOWN_BUSY", time.perf_counter()-t0, nb)
                else:
                    t0 = time.perf_counter()
                    nb = send_message(conn, "SHUTDOWN_OK", {"state": "stopping"})
                    state.acc_transport("tx:SHUTDOWN_OK", time.perf_counter()-t0, nb)
                    return "shutdown"

            else:
                t0 = time.perf_counter()
                nb = send_message(conn, "ERROR", {"error": f"Unknown type {mtype}"})
                state.acc_transport("tx:UNKNOWN_ERROR", time.perf_counter()-t0, nb)

    except EOFError:
        return None
    finally:
        try:
            conn.close()
        except Exception:
            pass
        print(f"CLIENT_DISCONNECTED {addr}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--ready-file", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()

    state = State(args.output)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((args.host, args.port))
        srv.listen(8)
        srv.settimeout(1.0)

        info = {
            "host": args.host,
            "port": args.port,
            "server": SERVER_NAME,
            "protocol_version": PROTOCOL_VERSION,
            "output": str(Path(args.output).resolve()),
        }
        Path(args.ready_file).write_text(json.dumps(info, indent=2))
        print("SERVER_READY " + json.dumps(info), flush=True)

        stopping = False
        while not stopping:
            try:
                conn, addr = srv.accept()
            except socket.timeout:
                continue
            action = serve_connection(conn, addr, state)
            stopping = action == "shutdown"

    state.write_transport_summary()
    print("SERVER_STOPPED", flush=True)


if __name__ == "__main__":
    main()
