from __future__ import annotations

import gc
import os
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
    molecule_update_seconds: float
    mf_setup_seconds: float
    scf_seconds: float
    qm_grad_seconds: float
    mm_grad_seconds: float
    d2h_seconds: float
    total_seconds: float
    density_guess: str
    fallback_used: bool
    warm_attempt_seconds: float
    warm_attempt_cycles: Optional[int]
    cold_attempt_seconds: float
    cold_attempt_cycles: Optional[int]


class GPU4PySCFEngine:
    """Production-oriented GH125 GPU4PySCF engine.

    Physics/numerics are deliberately preserved relative to DMREUSE_SAFE:
      * PBE/def2-SVP (provided by caller)
      * density fitting ON by default
      * same grid level / conv_tol / max_cycle
      * same QM/MM point-charge embedding
      * previous converged AO density reused as dm0
      * cold fallback if the warm SCF fails

    Performance changes:
      * cache only the CPU Mole/basis definition; update coordinates in place
      * construct a fresh MF/DF/QMMM object at every geometry (safe w.r.t. DF auxmol)
      * no diagnostic CUDA synchronizations in normal production
      * no per-step GPU memory queries or disk output
      * optional engine variants are exposed for OFFLINE benchmarking only
    """

    def __init__(
        self, symbols, mm_charges, basis="def2-svp", xc="PBE",
        charge=0, spin=0, conv_tol=1e-10, max_cycle=100,
        grid_level=3, verbose=0, use_df=True, diis_space=None,
        dm_predictor="previous", sync_timing=False,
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
        self.use_df = bool(use_df)
        self.diis_space = None if diis_space is None else int(diis_space)
        self.dm_predictor = str(dm_predictor).lower()
        self.sync_timing = bool(sync_timing)

        self.previous_dm = None
        self.previous_previous_dm = None
        self.mol = None
        self.step = 0

        cp.cuda.Device().use()
        # One-time CUDA context warm-up only.
        cp.zeros(1)
        cp.cuda.Stream.null.synchronize()

    def reset_density(self):
        self.previous_dm = None
        self.previous_previous_dm = None

    def _sync(self):
        if self.sync_timing:
            cp.cuda.Stream.null.synchronize()

    def _prepare_mol(self, qm_coords):
        coords = np.asarray(qm_coords, dtype=float)
        t0 = time.perf_counter()
        if self.mol is None:
            self.mol = gto.M(
                atom=[(s, xyz) for s, xyz in zip(self.symbols, coords)],
                basis=self.basis,
                charge=self.charge,
                spin=self.spin,
                unit="Angstrom",
                verbose=self.verbose,
            )
        else:
            # PySCF updates the coordinate slots in _env directly for ndarray
            # coordinates when symmetry is off. Basis parsing is therefore not
            # repeated, but all geometry-dependent integrals remain current.
            self.mol.set_geom_(coords, unit="Angstrom", inplace=True)
        return self.mol, time.perf_counter() - t0

    def _build_mf(self, mol, mm_coords):
        t0 = time.perf_counter()
        mf = dft.RKS(mol) if self.spin == 0 else dft.UKS(mol)
        mf.xc = self.xc
        if self.use_df:
            # IMPORTANT: fresh DF object every step.  We intentionally do NOT
            # call reset() on a reused GPU DF object because current GPU4PySCF
            # versions can retain stale auxiliary-basis geometry in that path.
            mf = mf.density_fit()
        mf = mf.to_gpu()
        mf = gpu_qmmm.mm_charge(
            mf, np.asarray(mm_coords, dtype=float), self.mm_charges,
            unit="Angstrom"
        )
        mf.conv_tol = self.conv_tol
        mf.max_cycle = self.max_cycle
        mf.grids.level = self.grid_level
        if self.diis_space is not None:
            mf.diis_space = self.diis_space
        return mf, time.perf_counter() - t0

    @staticmethod
    def _cycles(mf):
        cycles = getattr(mf, "cycles", None)
        try:
            return int(cycles) if cycles is not None else None
        except Exception:
            return None

    def _initial_dm(self, use_previous_density):
        if not use_previous_density or self.previous_dm is None:
            return None, "cold"
        if self.dm_predictor == "linear" and self.previous_previous_dm is not None:
            # OFFLINE/experimental option.  Default production mode is
            # dm_predictor='previous', identical to DMREUSE_SAFE semantics.
            return 2.0*self.previous_dm - self.previous_previous_dm, "linear_dm"
        return self.previous_dm, "previous_dm"

    def _run_scf(self, mf, dm0=None):
        self._sync()
        t0 = time.perf_counter()
        energy = mf.kernel() if dm0 is None else mf.kernel(dm0=dm0)
        self._sync()
        seconds = time.perf_counter() - t0
        return energy, bool(mf.converged), self._cycles(mf), float(seconds)

    def compute(self, qm_coords, mm_coords, use_previous_density=True):
        ttotal = time.perf_counter()
        qm_coords = np.asarray(qm_coords, dtype=float)
        mm_coords = np.asarray(mm_coords, dtype=float)

        mol, mol_s = self._prepare_mol(qm_coords)
        mf, setup_s = self._build_mf(mol, mm_coords)

        dm0, density_guess = self._initial_dm(use_previous_density)
        fallback_used = False
        warm_s = 0.0
        warm_cycles = None
        cold_s = 0.0
        cold_cycles = None

        energy, converged, cycles, this_s = self._run_scf(mf, dm0=dm0)
        if dm0 is None:
            cold_s, cold_cycles = this_s, cycles
        else:
            warm_s, warm_cycles = this_s, cycles

        # If an experimental linear predictor is selected and fails, first
        # retry with the already validated previous-density guess.  Default
        # production never enters this branch because it uses previous_dm.
        if dm0 is not None and not converged and density_guess == "linear_dm":
            fallback_used = True
            del mf
            gc.collect()
            mol, extra_mol_s = self._prepare_mol(qm_coords)
            mf, extra_setup_s = self._build_mf(mol, mm_coords)
            mol_s += extra_mol_s
            setup_s += extra_setup_s
            energy, converged, cycles, retry_s = self._run_scf(mf, dm0=self.previous_dm)
            warm_s += retry_s
            warm_cycles = cycles
            density_guess = "linear_then_previous_dm"

        # Validated SAFE fallback from the original implementation.
        if dm0 is not None and not converged:
            fallback_used = True
            del mf
            gc.collect()
            mol, extra_mol_s = self._prepare_mol(qm_coords)
            mf, extra_setup_s = self._build_mf(mol, mm_coords)
            mol_s += extra_mol_s
            setup_s += extra_setup_s
            energy, converged, cold_cycles, cold_s = self._run_scf(mf, dm0=None)
            cycles = cold_cycles
            density_guess = density_guess + "_then_cold"

        if not converged:
            raise RuntimeError(
                f"SCF did not converge at engine step {self.step}; "
                f"fallback_used={fallback_used}"
            )

        dm = mf.make_rdm1()

        self._sync()
        t0 = time.perf_counter()
        gobj = mf.nuc_grad_method()
        gq = gobj.kernel()
        self._sync()
        qmg_s = time.perf_counter() - t0

        self._sync()
        t0 = time.perf_counter()
        gm = gobj.grad_hcore_mm(dm) + gobj.grad_nuc_mm()
        self._sync()
        mmg_s = time.perf_counter() - t0

        # One unavoidable host transfer for Amber output.  In current
        # GPU4PySCF grad_hcore_mm already returns a host array; gq may remain on
        # device until this point.
        t0 = time.perf_counter()
        if hasattr(gq, "get"):
            gq = gq.get()
        if hasattr(gm, "get"):
            gm = gm.get()
        gq = np.asarray(gq, dtype=float)
        gm = np.asarray(gm, dtype=float)
        d2h_s = time.perf_counter() - t0

        self.previous_previous_dm = self.previous_dm
        self.previous_dm = dm
        self.step += 1

        return EngineResult(
            energy=float(energy),
            grad_qm=gq,
            grad_mm=gm,
            converged=True,
            scf_cycles=cycles,
            molecule_update_seconds=float(mol_s),
            mf_setup_seconds=float(setup_s),
            scf_seconds=float(warm_s + cold_s),
            qm_grad_seconds=float(qmg_s),
            mm_grad_seconds=float(mmg_s),
            d2h_seconds=float(d2h_s),
            total_seconds=float(time.perf_counter() - ttotal),
            density_guess=density_guess,
            fallback_used=bool(fallback_used),
            warm_attempt_seconds=float(warm_s),
            warm_attempt_cycles=warm_cycles,
            cold_attempt_seconds=float(cold_s),
            cold_attempt_cycles=cold_cycles,
        )


def engine_from_environment(symbols, mm_charges, basis, xc, charge, spin,
                            conv_tol, max_cycle, grid_level, verbose=0):
    """Factory used by the direct daemon and offline benchmark."""
    use_df = os.environ.get("G4P_USE_DF", "1").strip().lower() not in {"0","false","no"}
    diis = os.environ.get("G4P_DIIS_SPACE", "").strip()
    predictor = os.environ.get("G4P_DM_PREDICTOR", "previous")
    sync = os.environ.get("G4P_SYNC_TIMING", "0").strip().lower() in {"1","true","yes"}
    return GPU4PySCFEngine(
        symbols=symbols,
        mm_charges=mm_charges,
        basis=basis,
        xc=xc,
        charge=charge,
        spin=spin,
        conv_tol=conv_tol,
        max_cycle=max_cycle,
        grid_level=grid_level,
        verbose=verbose,
        use_df=use_df,
        diis_space=(int(diis) if diis else None),
        dm_predictor=predictor,
        sync_timing=sync,
    )
