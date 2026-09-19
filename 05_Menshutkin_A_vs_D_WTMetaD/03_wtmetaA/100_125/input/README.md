# WT-MetaD A: 100 -> 125 ps

This package is the direct continuation of the uploaded completed
configuration A 75-100 ps calculation.

Starting state:
- exact 100 ps restart
- accumulated HILLS = 664 hills

New block:
- 25 ps, 1 fs
- PBE0/def2-SVPD
- QM_eMMa A: conv_tol=1e-10, grid=3
- density fitting and previous-density reuse
- SIGMA=0.10 A
- HEIGHT=1.00 kcal/mol
- PACE=150 fs
- BIASFACTOR=25
- RESTART=YES
- same C-N/C-Br walls

Expected accumulated HILLS at 125 ps: 830.

Run:
    cd wtmetaA_100_125PS
    sbatch run_wtmetaA_100_125PS_methionine.sbatch

The previous 75-100 ps packages completed the MD correctly but their optional
FES helper encountered an executable-permission issue after ZIP extraction.
This package calls the helper explicitly with `bash`, fixing that issue.
