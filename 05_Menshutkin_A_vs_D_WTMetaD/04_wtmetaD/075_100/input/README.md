# NH3 + CH3Br WT-MetaD | QM_eMMa D | 75 -> 100 ps

This package continues directly from the uploaded completed D block
`50-75 ps` (job 801570).

## Continuation state included

- final 75 ps AMBER restart from job 801570
- accumulated `HILLS_NH3_CH3Br` containing 498 hills
- prior COLVAR segments when available
- FES through 75 ps for reference
- working PBE0/def2-SVPD QM_eMMa daemon + local `terachem` shim

The batch checks that the input HILLS contains exactly 498 hills before
starting, preventing accidental restart from the wrong bias history.

## New block

- additional length: 25 ps (25,000 steps x 1 fs)
- cumulative target: 100 ps
- NVT, 300 K, Langevin gamma = 5 ps^-1
- QM region: :1-2, 9 atoms, q=0, singlet
- PBE0/def2-SVPD
- QM_eMMa configuration D:
  - DF on
  - previous-density reuse
  - conv_tol = 1e-9 Eh
  - PySCF grid level 2
  - max_cycle = 100
- CV: xi = d(C-Br) - d(C-N)
- SIGMA = 0.10 A
- HEIGHT = 1.00 kcal/mol
- PACE = 150 steps = 150 fs
- BIASFACTOR = 25
- TEMP = 300 K
- RESTART = YES
- walls unchanged:
  - C-N upper wall 4.0 A
  - C-Br upper wall 5.0 A

The 1.00 kcal/mol hill height is intentionally retained from the completed
50-75 ps block; nothing in the sampling protocol is changed for this
continuation.

Expected additional hills: 166
Expected accumulated total after completion: 664

## Topology

The topology is not present in the uploaded results archive. The batch locates
the already-generated `NH3_CH3Br_tip3p_14A.prmtop` from the existing
`reaction/qmmm_equilibration/` or `reaction/prep/` folders and copies it
locally if necessary.

## Run

Unzip under the reaction directory, then:

    cd wtmetaD_75_100PS
    sbatch run_wtmetaD_75_100PS_methionine.sbatch

## Outputs

The job writes a new work directory:

    QM_EMMA_WTMETA_D_75_100PS_<JOBID>/

and, after successful completion, the compact/full results bundle:

    qm_emma_NH3_CH3Br_WTMETA_D_75_100PS_results_<JOBID>.tar.gz

The result bundle includes the cumulative HILLS, the new 75-100 ps COLVAR and
trajectory, the 100 ps restart, QM_eMMa timing metrics, and the cumulative
0-100 ps FES reconstructed with `plumed sum_hills`.
