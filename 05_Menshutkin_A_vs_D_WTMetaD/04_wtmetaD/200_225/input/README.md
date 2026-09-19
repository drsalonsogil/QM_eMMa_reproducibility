# NH3 + CH3Br WT-MetaD | QM_eMMa D | 200 -> 225 ps | BF40

Direct continuation from the uploaded completed D 175-200 ps result (job 802102).

Starting state:
- exact 200 ps AMBER restart
- accumulated HILLS = 1328

QM_eMMa configuration D:
- PBE0/def2-SVPD
- density fitting ON
- previous-density reuse ON
- conv_tol = 1e-9 Eh
- PySCF grid level = 2
- max_cycle = 100

WT-MetaD:
- xi = d(C-Br) - d(C-N)
- SIGMA = 0.10 A
- HEIGHT = 1.00 kcal/mol
- PACE = 150 fs
- BIASFACTOR = 40
- TEMP = 300 K
- RESTART = YES
- same C-N/C-Br upper walls

This block adds 25 ps, reaching 225 ps total.
Expected new hills = 166
Expected accumulated HILLS at 225 ps = 1494

Run:
    cd wtmetaD_200_225PS_BF40
    sbatch run_wtmetaD_200_225PS_BF40_methionine.sbatch

The cumulative 0-225 ps FES is reconstructed automatically at the end.
BIASFACTOR is dimensionless; HEIGHT remains 1.00 kcal/mol.
