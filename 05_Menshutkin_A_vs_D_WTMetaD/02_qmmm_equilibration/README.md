# NH3 + CH3Br — QM_eMMa D — 5 ps QM/MM equilibration

Purpose
-------
Initial QM/MM equilibration and direct cost measurement before umbrella sampling
of the Menshutkin reaction in explicit TIP3P water.

Physical setup
--------------
- QM region: residues :1-2 = CH3Br + NH3 (9 atoms)
- QM charge: 0
- multiplicity: singlet
- target electronic structure: PBE0/def2-SVPD
- density fitting: ON
- electrostatic embedding: Amber EXTERN / QM_eMMa
- qmmm_int = 1
- qmcut = 10 Å
- qm_ewald = 0
- qm_pme = 1
- no SHAKE in the QM/MM run
- NVT at 300 K
- timestep: 1 fs
- 5000 steps = 5 ps
- weak positional restraint on residues :1-2:
  0.25 kcal mol^-1 Å^-2
- no PLUMED and no metadynamics during this equilibration

QM_eMMa configuration D
-----------------------
- G4P_USE_DF=1
- G4P_DM_PREDICTOR=previous
- G4P_CONV_TOL=1e-9
- G4P_GRID_LEVEL=2
- G4P_MAX_CYCLE=100
- G4P_DIIS_SPACE unset
- persistent daemon/FIFO architecture
- cold fallback retained

Why the backend is copied and patched locally
---------------------------------------------
The validated GH125 D backend currently targets PBE/def2-SVP.  The exact
functional/basis controls were not exposed as environment variables in the
working sbatch.  Therefore this package does NOT guess new environment
variables.

prepare_qmmm_equilibration.sh copies the validated daemon and the `terachem`
shim from:

/home/santi/tests_QMMM/qm_emma/qm_emma_GH125_EQ10PS_D_TRYPTOPHANE_v2

It then uses patch_daemon_method.py.  That patcher changes ONLY Python string
literals whose complete values are exactly `pbe` and `def2-svp`.
If those literal values are not found, preparation aborts rather than silently
running the wrong method.

Preparation
-----------
After the classical equilibration has finished:

    ./prepare_qmmm_equilibration.sh \
      /absolute/path/to/EQUILIBRATION_<JOBID>/NH3_CH3Br_EQ_FINAL.rst7

This creates the sibling folder:

    reaction/qmmm_equilibration/

Then:

    cd ../qmmm_equilibration
    sbatch run_qm_emma_NH3_CH3Br_EQ5PS_D_METHIONINE.sbatch

Output
------
The job creates:

    QM_EMMA_EQ5PS_<JOBID>/

including the 5 ps NetCDF trajectory, final restart, Amber output/mdinfo,
daemon log, engine metrics, GPU metadata, final C-N/C-Br distances and a
throughput report.

The throughput report includes:
- measured ps/day
- projected wall time for 10 ps/window
- projected wall time for 15 ps/window
- serial GPU-hour estimates for 30 umbrella windows

Scientific role
---------------
This trajectory is only the common reactant-state QM/MM equilibration and cost
test.  It is not yet part of the production umbrella-sampling PMF.  The final
restart can be used as the common starting point for the A and D US branches,
with per-window equilibration performed separately.
