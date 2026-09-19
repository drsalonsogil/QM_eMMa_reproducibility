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
    build_seconds: float
    scf_seconds: float
    qm_grad_seconds: float
    mm_grad_seconds: float
    total_seconds: float
    gpu_free_mb: float
    cupy_pool_total_mb: float
    density_guess: str
    fallback_used: bool
    warm_attempt_seconds: float
    warm_attempt_cycles: Optional[int]
    cold_attempt_seconds: float
    cold_attempt_cycles: Optional[int]


class GPU4PySCFEngine:
    """Persistent GPU4PySCF QM/MM engine.

    The previous converged QM density is an AO-space object.  Its dimensions
    depend on the QM atoms/basis, not on the number of external MM point
    charges.  Therefore changing MM membership does not invalidate the density
    as an SCF initial guess.

    In safe mode we always try the previous converged density when the QM
    electronic signature is unchanged.  If that warm SCF does not converge,
    we rebuild the current Hamiltonian and retry from a cold PySCF guess.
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

    def _memory(self):
        free_b, _ = cp.cuda.runtime.memGetInfo()
        pool = cp.get_default_memory_pool()
        mb = 1024.0**2
        return free_b/mb, pool.total_bytes()/mb

    def _build(self, qm_coords, mm_coords):
        mol = gto.M(
            atom=[(s, xyz) for s, xyz in zip(self.symbols, qm_coords)],
            basis=self.basis,
            charge=self.charge,
            spin=self.spin,
            unit="Angstrom",
            verbose=self.verbose,
        )
        mf = dft.RKS(mol) if self.spin == 0 else dft.UKS(mol)
        mf.xc = self.xc
        mf = mf.density_fit()
        mf = mf.to_gpu()
        mf = gpu_qmmm.mm_charge(
            mf, np.asarray(mm_coords, dtype=float),
            self.mm_charges, unit="Angstrom"
        )
        mf.conv_tol = self.conv_tol
        mf.max_cycle = self.max_cycle
        mf.grids.level = self.grid_level
        return mf

    @staticmethod
    def _cycles(mf):
        cycles = getattr(mf, "cycles", None)
        try:
            return int(cycles) if cycles is not None else None
        except Exception:
            return None

    def _run_scf(self, mf, dm0=None):
        cp.cuda.Stream.null.synchronize()
        t0 = time.perf_counter()
        energy = mf.kernel() if dm0 is None else mf.kernel(dm0=dm0)
        cp.cuda.Stream.null.synchronize()
        seconds = time.perf_counter() - t0
        return energy, bool(mf.converged), self._cycles(mf), float(seconds)

    def compute(self, qm_coords, mm_coords, use_previous_density=True):
        ttotal = time.perf_counter()
        build_s = 0.0

        # Build the Hamiltonian for the CURRENT QM geometry and CURRENT MM
        # point-charge list.  Only the initial density may come from the past.
        t0 = time.perf_counter()
        mf = self._build(np.asarray(qm_coords), np.asarray(mm_coords))
        cp.cuda.Stream.null.synchronize()
        build_s += time.perf_counter() - t0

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

        # Safe fallback: a bad previous-density guess must never kill a
        # production if a normal cold SCF would converge for this same request.
        if dm0 is not None and not converged:
            fallback_used = True
            del mf
            gc.collect()
            cp.cuda.Stream.null.synchronize()

            t0 = time.perf_counter()
            mf = self._build(np.asarray(qm_coords), np.asarray(mm_coords))
            cp.cuda.Stream.null.synchronize()
            build_s += time.perf_counter() - t0

            energy, converged, cold_cycles, cold_s = self._run_scf(mf, dm0=None)
            cycles = cold_cycles
            density_guess = "previous_dm_then_cold_fallback"

        if not converged:
            raise RuntimeError(
                f"SCF did not converge at server step {self.step}; "
                f"previous-density fallback_used={fallback_used}"
            )

        dm = mf.make_rdm1()

        cp.cuda.Stream.null.synchronize()
        t0 = time.perf_counter()
        gobj = mf.nuc_grad_method()
        gq = gobj.kernel()
        cp.cuda.Stream.null.synchronize()
        qmg_s = time.perf_counter() - t0

        cp.cuda.Stream.null.synchronize()
        t0 = time.perf_counter()
        gm = gobj.grad_hcore_mm(dm) + gobj.grad_nuc_mm()
        cp.cuda.Stream.null.synchronize()
        mmg_s = time.perf_counter() - t0

        if hasattr(gq, "get"):
            gq = gq.get()
        if hasattr(gm, "get"):
            gm = gm.get()
        gq = np.asarray(gq, dtype=float)
        gm = np.asarray(gm, dtype=float)

        # Store only the newly CONVERGED density.
        self.previous_dm = dm
        self.step += 1
        free_mb, pool_mb = self._memory()

        return EngineResult(
            energy=float(energy),
            grad_qm=gq,
            grad_mm=gm,
            converged=True,
            scf_cycles=cycles,
            build_seconds=float(build_s),
            scf_seconds=float(warm_s + cold_s),
            qm_grad_seconds=float(qmg_s),
            mm_grad_seconds=float(mmg_s),
            total_seconds=float(time.perf_counter() - ttotal),
            gpu_free_mb=float(free_mb),
            cupy_pool_total_mb=float(pool_mb),
            density_guess=density_guess,
            fallback_used=bool(fallback_used),
            warm_attempt_seconds=float(warm_s),
            warm_attempt_cycles=warm_cycles,
            cold_attempt_seconds=float(cold_s),
            cold_attempt_cycles=cold_cycles,
        )
