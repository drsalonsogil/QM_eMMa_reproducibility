# NH3 + CH3Br WT-MetaD | QM_eMMa A | 225 -> 250 ps | BF45

Direct continuation from the uploaded completed A 200-225 ps result.

Starting state:
- exact 225 ps AMBER restart
- accumulated HILLS = 1494

QM_eMMa configuration A:
- PBE0/def2-SVPD
- density fitting ON
- previous-density reuse ON
- conv_tol = 1e-10 Eh
- PySCF grid level = 3
- max_cycle = 100

WT-MetaD:
- xi = d(C-Br) - d(C-N)
- SIGMA = 0.10 A
- HEIGHT = 1.00 kcal/mol
- PACE = 150 fs
- BIASFACTOR = 45
- TEMP = 300 K
- RESTART = YES
- same C-N/C-Br upper walls

This block adds 25 ps, reaching 250 ps total.
Expected new hills = 166
Expected accumulated HILLS at 250 ps = 1660

Run:

    cd wtmetaA_225_250PS_BF45
    sbatch run_wtmetaA_225_250PS_BF45_methionine.sbatch

The cumulative 0-250 ps FES is reconstructed automatically at the end.

BIASFACTOR is dimensionless; HEIGHT remains 1.00 kcal/mol.
