# NH3 + CH3Br WT-MetaD | QM_eMMa D | 250 -> 275 ps | BF45

Direct continuation from the completed D trajectory supplied in the
uploaded result archive. The archive filename is historical, but its contents
contain the 250 ps restart and 1660 accumulated HILLS.

Starting state:
- exact 250 ps AMBER restart
- accumulated HILLS = 1660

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
- BIASFACTOR = 45
- TEMP = 300 K
- RESTART = YES
- same C-N/C-Br upper walls

This block adds 25 ps, reaching 275 ps total.
Expected new hills = 166
Expected accumulated HILLS at 275 ps = 1826

Run:

    cd wtmetaD_250_275PS_BF45
    sbatch run_wtmetaD_250_275PS_BF45_methionine.sbatch
