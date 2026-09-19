# NH3 + CH3Br WT-MetaD | QM_eMMa A | 175 -> 200 ps | BF35

Direct continuation from the uploaded completed A 150-175 ps result.

Starting state:
- exact 175 ps AMBER restart
- accumulated HILLS = 1162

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
- BIASFACTOR = 35
- TEMP = 300 K
- RESTART = YES
- same C-N/C-Br upper walls

This block adds 25 ps, reaching 200 ps total.
Expected new hills = 166
Expected accumulated HILLS at 200 ps = 1328

Run:

    cd wtmetaA_175_200PS_BF35
    sbatch run_wtmetaA_175_200PS_BF35_methionine.sbatch

The cumulative 0-200 ps FES is reconstructed automatically at the end.
