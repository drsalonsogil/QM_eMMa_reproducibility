# NH3 + CH3Br WT-MetaD | QM_eMMa D | 125 -> 150 ps | BF35

This is the direct continuation of the uploaded successful configuration D
100-125 ps simulation.

Starting state:
- exact 125 ps restart
- accumulated HILLS = 830 hills

QM_eMMa configuration D:
- PBE0/def2-SVPD
- density fitting ON
- previous-density reuse ON
- conv_tol = 1e-9 Eh
- grid level = 2
- max_cycle = 100

WT-MetaD:
- xi = d(C-Br) - d(C-N)
- SIGMA = 0.10 A
- HEIGHT = 1.00 kcal/mol
- PACE = 150 fs
- TEMP = 300 K
- RESTART = YES
- same C-N/C-Br walls
- BIASFACTOR = 35 for this 125-150 ps block

Important: BIASFACTOR is dimensionless; the energy-valued Gaussian parameter
remains HEIGHT = 1.00 kcal/mol.

Expected new hills: 166
Expected accumulated hills at 150 ps: 996

Run:

    cd wtmetaD_125_150PS_BF35
    sbatch run_wtmetaD_125_150PS_BF35_methionine.sbatch
