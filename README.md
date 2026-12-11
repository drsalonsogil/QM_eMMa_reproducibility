# QM_eMMa Reproducibility — Version 2

Supporting computational data for the revised manuscript:

**QM_eMMa: An Open GPU-Accelerated Framework for
Ab Initio QM/MM Molecular Dynamics and Enhanced Sampling**

Santiago Alonso-Gil et al.
Journal of Chemical Theory and Computation.

## Repository contents

| Directory | Description |
|---|---|
| 00_software_and_interface | Interface, workflows and software provenance |
| 01_GH125_AE_numerical_replay | Numerical comparison of configurations A-E |
| 02_GH125_independent_A_vs_D | Independent QM/MM trajectories |
| 03_GH125_GPU_scaling | RTX 3090 and H200 NVL benchmarks |
| 04_ACE_ALA_NME_WTMetaD | 300 ps conformational metadynamics |
| 05_Menshutkin_A_vs_D_WTMetaD | 275 ps reactive metadynamics |
| 06_ACE_ALA_NME_NVE | QM/MM energy-conservation tests |
| 07_ACE_ALA_NME_QUICK_comparison | Performance and force comparisons |
| 08_figure_reproduction | Available analysis scripts |

## Software provenance

The original QM_eMMa software repository remains unchanged.

Snapshots of the spherical and Cartesian source trees
available on the production HPC system are included
under 00_software_and_interface/source_provenance.

These snapshots document the available production source
trees rather than historical Git commits recorded at
simulation time.

## Data organization

This repository accompanies the revised manuscript.
The exploratory GH125 puckering metadynamics, XccOpgD
benchmark and retrospective TeraChem comparison from
the original manuscript are no longer included as
scientific benchmarks.

Coordinate trajectories are generally omitted to limit
repository size. Force-probe NetCDF files are retained.

The large QUICK output is compressed without loss
of information.

## Data integrity

Verify deposited files with:

    sha256sum -c SHA256SUMS.txt

See FILE_INVENTORY.tsv for the deposited file inventory.

## Version

v2.0.0 — Revised manuscript reproducibility dataset.
