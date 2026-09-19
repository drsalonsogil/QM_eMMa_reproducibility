from __future__ import annotations

import gc
import time
from dataclasses import dataclass
from typing import Optional

import cupy as cp
import numpy as np
from pyscf import gto, dft
from gpu4pyscf.qmmm import itrf as gpu_qmmm


@dataclass
class EngineResult:
    energy: float
    grad_qm: np.ndarray
    grad_mm: np.ndarray
    converged: bool
    scf_cycles: Optional[int]

    # Backward-compatible aggregate timings
    build_seconds: float
    scf_seconds: float
    qm_grad_seconds: float
    mm_grad_seconds: float
    total_seconds: float

    # Exhaustive timing breakdown
    input_array_seconds: float
    mol_build_seconds: float
    mf_setup_seconds: float
    density_fit_wrap_seconds: float
    to_gpu_seconds: float
    mm_charge_setup_seconds: float
    settings_seconds: float
    make_rdm1_seconds: float
    grad_object_seconds: float
    d2h_seconds: float

    # GPU memory before/after the request
    gpu_free_mb_before: float
    gpu_free_mb: float
    cupy_pool_total_mb_before: float
    cupy_pool_total_mb: float

    density_guess: str
    fallback_used: bool
    warm_attempt_seconds: float
    warm_attempt_cycles: Optional[int]
    cold_attempt_seconds: float
    cold_attempt_cycles: Optional[int]


class GPU4PySCFEngine:
    """Persistent GPU4PySCF QM/MM engine with synchronized profiling.

    IMPORTANT: this is the same physical/algorithmic path as the safe-DM-reuse
    production version. Profiling adds timers and CUDA synchronization only; it
    does not add a cold reference calculation or a second gradient.
    """

    def __init__(
        self, symbols, mm_charges, basis="def2-svp", xc="PBE",
        charge=0, spin=0, conv_tol=1e-10, max_cycle=100,
        grid_level=3, verbose=0,
    ):
        self.symbols = list(symbols)
        self.mm_charges = np.asarray(mm_charges, dtype=float)
        self.basis = basis
        self.xc = xc
        self.charge = int(charge)
        self.spin = int(spin)
        self.conv_tol = float(conv_tol)
        self.max_cycle = int(max_cycle)
        self.grid_level = int(grid_level)
        self.verbose = int(verbose)
        self.previous_dm = None
        self.step = 0

        cp.cuda.Device().use()
        cp.zeros(1)
        cp.cuda.Stream.null.synchronize()

    def reset_density(self):
        self.previous_dm = None

    @staticmethod
    def _sync():
        cp.cuda.Stream.null.synchronize()

    def _memory(self):
        self._sync()
        free_b, _ = cp.cuda.runtime.memGetInfo()
        pool = cp.get_default_memory_pool()
        mb = 1024.0**2
        return free_b/mb, pool.total_bytes()/mb

    @staticmethod
    def _cycles(mf):
        cycles = getattr(mf, "cycles", None)
        try:
            return int(cycles) if cycles is not None else None
        except Exception:
            return None

    def _timed(self, func, *, sync_cuda=True):
        if sync_cuda:
            self._sync()
        t0 = time.perf_counter()
        out = func()
        if sync_cuda:
            self._sync()
        return out, float(time.perf_counter() - t0)

    def _build_profiled(self, qm_coords, mm_coords):
        """Build exactly the same current Hamiltonian, but time each stage."""
        timings = {
            "mol_build_seconds": 0.0,
            "mf_setup_seconds": 0.0,
            "density_fit_wrap_seconds": 0.0,
            "to_gpu_seconds": 0.0,
            "mm_charge_setup_seconds": 0.0,
            "settings_seconds": 0.0,
        }

        def make_mol():
            return gto.M(
                atom=[(s, xyz) for s, xyz in zip(self.symbols, qm_coords)],
                basis=self.basis,
                charge=self.charge,
                spin=self.spin,
                unit="Angstrom",
                verbose=self.verbose,
            )
        mol, timings["mol_build_seconds"] = self._timed(make_mol)

        def make_mf():
            x = dft.RKS(mol) if self.spin == 0 else dft.UKS(mol)
            x.xc = self.xc
            return x
        mf, timings["mf_setup_seconds"] = self._timed(make_mf)

        mf, timings["density_fit_wrap_seconds"] = self._timed(
            lambda: mf.density_fit()
        )
        mf, timings["to_gpu_seconds"] = self._timed(lambda: mf.to_gpu())

        def add_mm():
            return gpu_qmmm.mm_charge(
                mf,
                np.asarray(mm_coords, dtype=float),
                self.mm_charges,
                unit="Angstrom",
            )
        mf, timings["mm_charge_setup_seconds"] = self._timed(add_mm)

        def set_options():
            mf.conv_tol = self.conv_tol
            mf.max_cycle = self.max_cycle
            mf.grids.level = self.grid_level
            return mf
        mf, timings["settings_seconds"] = self._timed(set_options)

        return mf, timings

    def _run_scf(self, mf, dm0=None):
        self._sync()
        t0 = time.perf_counter()
        energy = mf.kernel() if dm0 is None else mf.kernel(dm0=dm0)
        self._sync()
        seconds = time.perf_counter() - t0
        return energy, bool(mf.converged), self._cycles(mf), float(seconds)

    def compute(self, qm_coords, mm_coords, use_previous_density=True):
        self._sync()
        total_t0 = time.perf_counter()
        free_before, pool_before = self._memory()

        # Input conversion is part of the active engine request and is measured.
        self._sync()
        t0 = time.perf_counter()
        qm_coords = np.asarray(qm_coords, dtype=float)
        mm_coords = np.asarray(mm_coords, dtype=float)
        self._sync()
        input_array_s = time.perf_counter() - t0

        component = {
            "mol_build_seconds": 0.0,
            "mf_setup_seconds": 0.0,
            "density_fit_wrap_seconds": 0.0,
            "to_gpu_seconds": 0.0,
            "mm_charge_setup_seconds": 0.0,
            "settings_seconds": 0.0,
        }

        # Build the Hamiltonian for the CURRENT QM geometry and CURRENT MM list.
        mf, bt = self._build_profiled(qm_coords, mm_coords)
        for k, v in bt.items():
            component[k] += v

        dm0 = self.previous_dm if (
            use_previous_density and self.previous_dm is not None
        ) else None

        density_guess = "previous_dm" if dm0 is not None else "cold"
        fallback_used = False
        warm_s = 0.0
        warm_cycles = None
        cold_s = 0.0
        cold_cycles = None

        energy, converged, cycles, this_s = self._run_scf(mf, dm0=dm0)
        if dm0 is None:
            cold_s = this_s
            cold_cycles = cycles
        else:
            warm_s = this_s
            warm_cycles = cycles

        # Identical safe fallback to the production code.
        if dm0 is not None and not converged:
            fallback_used = True
            del mf
            gc.collect()
            self._sync()

            mf, bt = self._build_profiled(qm_coords, mm_coords)
            for k, v in bt.items():
                component[k] += v

            energy, converged, cold_cycles, cold_s = self._run_scf(mf, dm0=None)
            cycles = cold_cycles
            density_guess = "previous_dm_then_cold_fallback"

        if not converged:
            raise RuntimeError(
                f"SCF did not converge at server step {self.step}; "
                f"previous-density fallback_used={fallback_used}"
            )

        dm, make_rdm1_s = self._timed(lambda: mf.make_rdm1())
        gobj, grad_obj_s = self._timed(lambda: mf.nuc_grad_method())
        gq, qmg_s = self._timed(lambda: gobj.kernel())
        gm, mmg_s = self._timed(
            lambda: gobj.grad_hcore_mm(dm) + gobj.grad_nuc_mm()
        )

        # Device -> host conversion was previously inside total_seconds but not
        # attributed to any component. Measure it explicitly.
        self._sync()
        t0 = time.perf_counter()
        if hasattr(gq, "get"):
            gq = gq.get()
        if hasattr(gm, "get"):
            gm = gm.get()
        gq = np.asarray(gq, dtype=float)
        gm = np.asarray(gm, dtype=float)
        self._sync()
        d2h_s = time.perf_counter() - t0

        # Store only the newly CONVERGED density, unchanged from production.
        self.previous_dm = dm
        self.step += 1
        free_after, pool_after = self._memory()

        self._sync()
        total_s = time.perf_counter() - total_t0
        build_s = float(sum(component.values()))

        return EngineResult(
            energy=float(energy),
            grad_qm=gq,
            grad_mm=gm,
            converged=True,
            scf_cycles=cycles,
            build_seconds=build_s,
            scf_seconds=float(warm_s + cold_s),
            qm_grad_seconds=float(qmg_s),
            mm_grad_seconds=float(mmg_s),
            total_seconds=float(total_s),
            input_array_seconds=float(input_array_s),
            mol_build_seconds=float(component["mol_build_seconds"]),
            mf_setup_seconds=float(component["mf_setup_seconds"]),
            density_fit_wrap_seconds=float(component["density_fit_wrap_seconds"]),
            to_gpu_seconds=float(component["to_gpu_seconds"]),
            mm_charge_setup_seconds=float(component["mm_charge_setup_seconds"]),
            settings_seconds=float(component["settings_seconds"]),
            make_rdm1_seconds=float(make_rdm1_s),
            grad_object_seconds=float(grad_obj_s),
            d2h_seconds=float(d2h_s),
            gpu_free_mb_before=float(free_before),
            gpu_free_mb=float(free_after),
            cupy_pool_total_mb_before=float(pool_before),
            cupy_pool_total_mb=float(pool_after),
            density_guess=density_guess,
            fallback_used=bool(fallback_used),
            warm_attempt_seconds=float(warm_s),
            warm_attempt_cycles=warm_cycles,
            cold_attempt_seconds=float(cold_s),
            cold_attempt_cycles=cold_cycles,
        )
