# NH3 + CH3Br WT-MetaD | QM_eMMa A | 75 -> 100 ps

Direct continuation of the uploaded successful **configuration A** 50-75 ps
block (job 801571).

The package contains:
- the exact 75 ps restart,
- the accumulated 0-75 ps HILLS history (498 hills),
- previous COLVAR segments and the 0-75 ps FES,
- the validated PBE0/def2-SVPD QM_eMMa daemon and `terachem` shim,
- the 75-100 ps AMBER/PLUMED inputs,
- a Slurm batch for methionine.

Configuration A is unchanged:
- DF = ON
- previous-density reuse = ON
- conv_tol = 1e-10 Eh
- PySCF grid level = 3
- max_cycle = 100
- default DIIS

WT-MetaD is unchanged from 50-75 ps:
- xi = d(C-Br) - d(C-N)
- SIGMA = 0.10 A
- HEIGHT = 1.00 kcal/mol
- PACE = 150 fs
- BIASFACTOR = 25
- TEMP = 300 K
- RESTART = YES
- C-N upper wall = 4.0 A
- C-Br upper wall = 5.0 A

The batch refuses to start unless the supplied accumulated HILLS file contains
exactly **498 hills**. Over the next 25 ps, 166 new hills are expected, for a
cumulative total of **664 hills**.

Run from the reaction directory:

    unzip wtmetaA_75_100PS.zip
    cd wtmetaA_75_100PS
    sbatch run_wtmetaA_75_100PS_methionine.sbatch

The topology is located automatically from the existing
`reaction/qmmm_equilibration/` or `reaction/prep/` directories.

The final restart will be:

    NH3_CH3Br_WTMETA_A_100PS.rst7

and the cumulative 0-100 ps FES will be reconstructed automatically.
