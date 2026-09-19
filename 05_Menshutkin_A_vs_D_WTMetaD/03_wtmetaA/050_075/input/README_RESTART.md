# NH3 + CH3Br WT-MetaD configuration A: restart 50 -> 75 ps

This folder continues the completed configuration A trajectory from cumulative WT-MetaD 50 ps to 75 ps.

## Electronic-structure settings

- PBE0/def2-SVPD, density fitting
- configuration A: conv_tol=1e-10, grid level=3
- previous-density reuse
- QM region `:1-2` (CH3Br + NH3; 9 atoms), total QM charge 0, singlet

## WT-MetaD protocol for block 3

The accumulated 0-50 ps bias is retained exactly from the supplied completed run. The new 50-75 ps block changes only the nominal Gaussian height:

- CV: `xi = d(C-Br) - d(C-N)`
- SIGMA = 0.10 A
- HEIGHT = **1.00 kcal/mol** for 50-75 ps
- prior HEIGHT = 0.50 kcal/mol for 0-50 ps
- PACE = 150 steps = 0.15 ps
- BIASFACTOR = 25
- TEMP = 300 K
- same C-N and C-Br soft walls
- `RESTART=YES` is inside the `mtd: METAD ...` block
- block terminates with exact `... mtd:` syntax

There are exactly **332 accumulated hills** at the 50 ps restart point in this source trajectory. With 25,000 new steps and PACE=150, block 3 should add **166 new hills**, reaching 498 total deposition records.

Important WT-MetaD detail: `HEIGHT=1.00` is the nominal input height. In well-tempered metadynamics the actually deposited hill heights are reduced according to the local accumulated bias, so A and D will have the same number of deposition events and the same nominal protocol, but not necessarily identical numerical hill heights or identical total added bias.

## Run

```bash
sbatch run_wtmetaA_restart_50_75ps_methionine.sbatch
```

The batch verifies `irest=1`, `ntx=5`, exactly 332 starting hills, and the exact METAD block settings before starting. It writes a separate `COLVAR_NH3_CH3Br_50_75PS`, appends new hills to the copied accumulated `HILLS_NH3_CH3Br`, and reconstructs `FES_NH3_CH3Br_0_75PS.dat` from the full mixed-height history.

The NetCDF trajectory is included in the results tarball by default because the next analysis targets TS-region sampling. Submit with `--export=ALL,INCLUDE_TRAJ=0` only if you deliberately want a smaller results archive.

## Provenance

Restart coordinates/velocities and accumulated HILLS were taken directly from:

`qm_emma_NH3_CH3Br_WTMETA_A_25_50PS_results_801561.tar.gz`

The supplied 25-50 ps run completed normally (`sander_rc=0`) and contains 332 accumulated hills (166 original + 166 added in block 2).
