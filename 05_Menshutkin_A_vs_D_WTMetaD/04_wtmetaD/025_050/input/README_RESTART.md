# NH3 + CH3Br | QM_eMMa D | WT-MetaD restart: 25 -> 50 ps

This folder continues the completed **configuration D** WT-MetaD run by another
25 ps, preserving the exact final AMBER restart and the full accumulated HILLS
history from the first 25-ps block.

## Electronic structure / dynamics
- QM region: residues `:1-2` = CH3Br + NH3 (9 atoms)
- charge 0, singlet
- PBE0/def2-SVPD
- density fitting ON
- previous-density reuse ON
- `conv_tol = 1e-9 Eh`
- DFT grid level 2
- 300 K NVT, Langevin `gamma_ln=5 ps^-1`
- `dt = 1 fs`, no SHAKE
- additional sampling: 25,000 steps = 25 ps

## WT-MetaD restart
The exact required multiline PLUMED syntax is already present:

```text
mtd: METAD ...
  ARG=xi
  SIGMA=0.10
  HEIGHT=0.50
  PACE=150
  BIASFACTOR=25
  TEMP=300
  FILE=HILLS_NH3_CH3Br
  RESTART=YES
... mtd:
```

`RESTART=YES` is **inside** the `mtd:` METAD block and the block terminates with
exactly `... mtd:`. The sbatch validates both conditions before launching AMBER.

The CV remains

`xi = d(C-Br) - d(C-N)`

with atom indices C=1, Br=2, N=6 and the same C-N / C-Br upper walls.

The restart folder contains the 166 hills deposited in block 1. Another 25 ps
at `PACE=150` should deposit 166 new hills, giving 332 in total.

## Files carried from the completed run
- `NH3_CH3Br_WTMETA_D_25PS_START.rst7`: exact final AMBER restart from block 1
- `HILLS_NH3_CH3Br`: full accumulated WT-MetaD bias (166 hills)
- `COLVAR_NH3_CH3Br_0_25PS`: block-1 COLVAR retained for provenance/analysis
- `source_run_metadata_0_25PS.json`
- `source_input_sha256_0_25PS.txt`

The new block writes its COLVAR to `COLVAR_NH3_CH3Br_25_50PS`, so the old one
cannot be overwritten.

## Files resolved automatically from the existing reaction project
The result archive did not contain the topology or the qm_emma bridge files.
The sbatch therefore locates the already validated copies from the existing
project, including:

- `NH3_CH3Br_tip3p_14A.prmtop`
- `direct_extern_daemon_pbe0_svpd.py`
- the local `terachem` compatibility shim

The known existing project path `/home/santi/tests_QMMM/qm_emma/reaction/wtmetaD`
is included among the search locations.

## Run
Unzip the folder, enter it, then submit:

```bash
sbatch run_wtmetaD_restart_25_50ps_methionine.sbatch
```

The script targets the `methionine` GPU node, matching the completed block.

## Time labels
The completed WT-MetaD block contains 25 ps of metadynamics sampling, but its
AMBER restart carried an absolute clock from 225 to 250 ps. Therefore this new
25-ps block is **WT-MetaD 25 -> 50 ps**, while the AMBER output clock is expected
to continue **250 -> 275 ps**. This is normal and does not mean the first block
was 250 ps long.

## Outputs
The job creates a private work directory
`QM_EMMA_NH3_CH3Br_WTMETA_D_25_50PS_<JOBID>/`, including:

- final `NH3_CH3Br_WTMETA_D_50PS.rst7`
- accumulated `HILLS_NH3_CH3Br`
- `COLVAR_NH3_CH3Br_25_50PS`
- NetCDF trajectory
- qm_emma metrics and daemon log
- reconstructed `FES_NH3_CH3Br_0_50PS.dat` when `plumed sum_hills` succeeds

A compact results tarball is also written in the submission directory. Set
`INCLUDE_TRAJ=1` when submitting if you also want the NetCDF included in that
tarball.
