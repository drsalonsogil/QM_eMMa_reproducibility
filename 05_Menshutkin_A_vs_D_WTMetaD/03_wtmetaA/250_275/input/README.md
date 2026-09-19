# NH3 + CH3Br WT-MetaD | QM_eMMa A | 250 -> 275 ps | BF45

Direct continuation from the completed A trajectory supplied in the
uploaded result archive. The archive filename is historical, but its contents
contain the 250 ps restart and 1660 accumulated HILLS.

Starting state:
- exact 250 ps AMBER restart
- accumulated HILLS = 1660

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

This block adds 25 ps, reaching 275 ps total.
Expected new hills = 166
Expected accumulated HILLS at 275 ps = 1826

Run:

    cd wtmetaA_250_275PS_BF45
    sbatch run_wtmetaA_250_275PS_BF45_methionine.sbatch
