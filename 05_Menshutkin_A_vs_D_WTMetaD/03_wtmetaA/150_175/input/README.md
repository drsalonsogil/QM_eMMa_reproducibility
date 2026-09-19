# NH3 + CH3Br WT-MetaD | QM_eMMa A | 150 -> 175 ps | BF35

Direct continuation of the uploaded completed A 125-150 ps calculation
(job 801613).

Starting state
--------------
- exact 150 ps AMBER restart from the completed run
- accumulated HILLS history: 996 hills

QM_eMMa A
----------
- PBE0/def2-SVPD
- density fitting ON
- previous-density reuse ON
- conv_tol = 1e-10 Eh
- PySCF grid level = 3
- max_cycle = 100

WT-MetaD
--------
- xi = d(C-Br) - d(C-N)
- SIGMA = 0.10 A
- HEIGHT = 1.00 kcal/mol
- PACE = 150 fs
- BIASFACTOR = 35
- TEMP = 300 K
- RESTART = YES
- same C-N and C-Br upper walls as previous blocks

This block adds 25 ps (25,000 steps x 1 fs), reaching 175 ps total.
Expected new hills: 166
Expected accumulated hills at 175 ps: 1162

Run
---
    cd wtmetaA_150_175PS_BF35
    sbatch run_wtmetaA_150_175PS_BF35_methionine.sbatch

The cumulative 0-175 ps FES is reconstructed automatically at the end.
