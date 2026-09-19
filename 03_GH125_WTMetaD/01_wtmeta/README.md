# qm_emma — GH125 WT-MetaD puckering, block 1 (150 ps)

This package starts the first qm_emma well-tempered metadynamics block from the **completed 10-ps qm_emma-D unrestrained equilibration restart** produced by job 770250.

## Production protocol

- System: GH125, same topology and QM region used in the validated GH125 tests.
- Start: `GH125_QM_EMMA_D_EQ10PS_FINAL.rst7` (coordinates, velocities and periodic box).
- Ensemble: NPT, 300 K, 1 bar.
- Langevin `gamma_ln=20 ps^-1`.
- Monte-Carlo barostat every 25 MD steps.
- No positional restraints.
- No SHAKE; `qmshake=0`.
- `dt = 0.001 ps = 1 fs`.
- Block length: 150,000 steps = **150 ps**.
- Node request: `tryptophane`, 1 GPU; no explicit `#SBATCH --time`.

## qm_emma D electronic settings

- PBE/def2-SVP.
- Density fitting.
- `conv_tol=1e-9`.
- PySCF `grid_level=2`.
- `max_cycle=100`.
- Previous-density reuse across frames and changing MM-charge counts, with cold fallback.
- Persistent daemon/FIFO bridge.

## WT-MetaD

Biased CVs are the Cremer–Pople `puck.phi` and `puck.theta` of O5-C1-C2-C3-C4-C5.

```
HEIGHT     = 0.50 kcal/mol
SIGMA      = 0.1,0.1 rad
PACE       = 100 MD steps = 0.1 ps at 1 fs
BIASFACTOR = 15.0
TEMP       = 300 K
```

`BIASFACTOR=15.0` is used literally. No alternative value is inferred from an energy-scale conversion.

A 150-ps block deposits **1500 Gaussian hills**. This mirrors the 150-ps block structure of the prior ML/MM protocol while using 1-fs QM/MM dynamics (the ML/MM calculation used 0.5 fs and PACE 200 for the same 0.1-ps deposition interval).

## Run

```bash
chmod +x preflight.sh terachem monitor_qm_emma_wtmeta.sh reconstruct_fes.sh
./preflight.sh
JOBID=$(sbatch --parsable run_qm_emma_GH125_WTMETA_PUCK_150PS_TRYPTOPHANE.sbatch)
echo "$JOBID"
./monitor_qm_emma_wtmeta.sh "$JOBID"
```

## Main outputs

- `HILLS_QM_EMMA_PUCK`: accumulated first-block hills.
- `COLVAR_QM_EMMA_PUCK`: phi, theta, puckering amplitude and MetaD bias every MD step.
- `REACTION_QM_EMMA_WTMETA`: active-site observational distances every 10 steps.
- `GH125_QM_EMMA_D_WTMETA_PUCK_150PS.rst7`: restart for block 2.
- `GH125_QM_EMMA_D_WTMETA_PUCK_150PS.nc`: trajectory (retained on HPC).
- `FES_QM_EMMA_PUCK.dat`: 2D FES reconstructed with `plumed sum_hills` at completion.
- `WTMETA_QM_EMMA_trajectory.png` and `WTMETA_QM_EMMA_FES.png` when plotting succeeds.

The results tarball intentionally excludes the large trajectory unless the job is submitted with `INCLUDE_TRAJ=1`.

## Continuation

Do **not** start block 2 from a blank HILLS file. Block 2 must use the final restart from block 1 and PLUMED restart mode with the accumulated `HILLS_QM_EMMA_PUCK`. A dedicated continuation package can be generated after block 1 is checked.
