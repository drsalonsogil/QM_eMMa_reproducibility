QM_eMMa reproducibility staging tree
====================================

This tree was assembled from /home/santi/tests_QMMM for the QM_eMMa manuscript.

Design choices:
- No coordinate trajectories are copied.
- AMBER topologies and restart files required to define/restart calculations are retained.
- Raw PLUMED HILLS/COLVAR data are retained for enhanced-sampling calculations.
- A-E captured QM/MM requests are retained for exact same-request replay.
- CSV timing/engine metrics are retained where they support manuscript performance claims.
- Large duplicated JSON/checkpoint metrics and transient EXTERN wrapper files are excluded.
- For GH125 WT-MetaD, the original 150 ps HILLS/COLVAR files are retained and a 145 ps HILLS
  subset is generated because the manuscript discusses the 145 ps exploratory FES.
- For the Menshutkin benchmark, each 25 ps block retains its own input, PLUMED file, restart,
  block-specific COLVAR, cumulative HILLS, output, mdinfo and run metadata. Historical COLVAR
  duplicates carried forward inside later result bundles are not copied.
