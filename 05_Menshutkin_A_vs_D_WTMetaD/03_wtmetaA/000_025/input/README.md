# NH3 + CH3Br | WT-MetaD | QM_eMMa configuration A

This is one branch of the paired A/D Menshutkin benchmark.

## Common setup
Both branches start from the exact same 5 ps PBE0/def2-SVPD QM/MM-equilibrated
restart, including identical velocities and box.

- QM = :1-2 = CH3Br + NH3, 9 atoms
- charge 0, singlet
- PBE0/def2-SVPD + density fitting
- explicit TIP3P water, electrostatic embedding
- NVT 300 K
- dt = 1 fs
- 25,000 steps = 25 ps
- no SHAKE, no positional restraints
- same Langevin seed in A and D: 24680

## CV and WT-MetaD
xi = d(C-Br) - d(C-N)

Confirmed absolute atom indices:
- C = 1
- Br = 2
- N = 6

Reactant xi < 0; product xi > 0.

Parameters:
- SIGMA = 0.10 A
- HEIGHT = 0.50 kcal/mol
- PACE = 150 steps = 150 fs
- BIASFACTOR = 25 (dimensionless)
- TEMP = 300 K
- expected hills in 25 ps = 166

Soft path-retention walls:
- C-N upper wall = 4.00 A
- C-Br upper wall = 5.00 A
- KAPPA = 100 kcal mol^-1 A^-2

## QM_eMMa configuration A
- conv_tol = 1e-10 Eh
- DFT grid level = 3
- density fitting ON
- previous-density reuse ON
- DIIS defaults
- max_cycle = 100

Everything else in A and D is identical.

## Topology
The completed QM/MM results archive did not include the topology. The sbatch
automatically locates `NH3_CH3Br_tip3p_14A.prmtop` from the existing reaction
project (`../qmmm_equilibration`, `../prep`, or their absolute project paths)
and copies it locally if needed.

## Run
Unzip this folder under:
  /home/santi/tests_QMMM/qm_emma/reaction/

Then:
  cd wtmetaA
  sbatch run_wtmetaA_25ps_methionine.sbatch

Submit A and D separately to use two GPUs.

## Outputs
Inside `QM_EMMA_WTMETA_A_25PS_<JOBID>/`:
- HILLS_NH3_CH3Br
- COLVAR_NH3_CH3Br
- NH3_CH3Br_WTMETA_A_25PS.rst7
- NH3_CH3Br_WTMETA_A_25PS.nc
- engine_metrics.json
- daemon.log
- run_metadata.json
- FES_NH3_CH3Br.dat (if sum_hills succeeds)

The NetCDF is retained in the work directory and not placed in the compact
result tarball.

## Continuation
If 25 ps is insufficient, continue from the final restart AND the accumulated
HILLS file. The METAD action must then use `RESTART=YES`; do not start a fresh
HILLS history.
