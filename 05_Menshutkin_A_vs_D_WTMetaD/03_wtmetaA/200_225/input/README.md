# NH3 + CH3Br WT-MetaD | QM_eMMa A | 200 -> 225 ps | BF40

Direct continuation from the uploaded completed A 175-200 ps result (job 802101).

Starting state:
- exact 200 ps restart
- accumulated HILLS = 1328

Configuration A:
- PBE0/def2-SVPD
- density fitting ON
- previous-density reuse
- conv_tol = 1e-10 Eh
- grid level = 3
- max_cycle = 100

WT-MetaD:
- xi = d(C-Br) - d(C-N)
- SIGMA = 0.10 A
- HEIGHT = 1.00 kcal/mol
- PACE = 150 fs
- BIASFACTOR = 40
- TEMP = 300 K
- RESTART = YES
- same upper walls

Adds 25 ps, reaching 225 ps total.
Expected new hills = 166
Expected accumulated HILLS = 1494

Run:
    cd wtmetaA_200_225PS_BF40
    sbatch run_wtmetaA_200_225PS_BF40_methionine.sbatch

BIASFACTOR is dimensionless; HEIGHT remains 1.00 kcal/mol.
