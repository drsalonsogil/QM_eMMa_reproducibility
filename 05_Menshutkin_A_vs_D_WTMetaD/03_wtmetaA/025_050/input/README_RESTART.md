# NH3 + CH3Br | QM_eMMa A | WT-MetaD restart: 25 -> 50 ps

This folder continues the completed **configuration A** WT-MetaD run by another
25 ps, preserving the exact final AMBER restart and the full accumulated HILLS
history from the first 25-ps block.

## Electronic structure / dynamics
- QM region: residues `:1-2` = CH3Br + NH3 (9 atoms)
- charge 0, singlet
- PBE0/def2-SVPD
- density fitting ON
- previous-density reuse ON
- **configuration A:** `conv_tol = 1e-10 Eh`, DFT grid level 3
- DIIS defaults, `max_cycle = 100`
- 300 K NVT, Langevin `gamma_ln=5 ps^-1`
- `dt = 1 fs`, no SHAKE
- additional sampling: 25,000 steps = 25 ps

Everything except the A/D numerical settings is kept identical to the paired
configuration-D simulation.

## WT-MetaD restart
The required multiline PLUMED syntax is already present exactly as:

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

The CV remains `xi = d(C-Br) - d(C-N)` with C=1, Br=2, N=6 and the same C-N /
C-Br soft upper walls.

The restart folder contains the **166 hills** deposited in block 1. Another 25
ps at `PACE=150` should deposit 166 new hills, giving 332 in total.

## Files carried from the completed A run
- `NH3_CH3Br_WTMETA_A_25PS_START.rst7`: exact final AMBER restart from block 1
- `HILLS_NH3_CH3Br`: full accumulated WT-MetaD bias (166 hills)
- `COLVAR_NH3_CH3Br_0_25PS`: block-1 COLVAR retained for provenance/analysis
- `source_run_metadata_0_25PS.json`
- `source_input_sha256_0_25PS.txt`

The new block writes its COLVAR to `COLVAR_NH3_CH3Br_25_50PS`, so the old one
cannot be overwritten.

## Files resolved automatically from the existing reaction project
The compact result archive did not contain the topology or bridge executables.
The sbatch locates the validated existing copies, including:

- `NH3_CH3Br_tip3p_14A.prmtop`
- `direct_extern_daemon_pbe0_svpd.py` from the `wtmetaA` branch
- the local `terachem` compatibility shim from the `wtmetaA` branch

The absolute project path `/home/santi/tests_QMMM/qm_emma/reaction/wtmetaA` is
included among the search locations.

## Run
Unzip the folder, enter it, then submit:

```bash
sbatch run_wtmetaA_restart_25_50ps_methionine.sbatch
```

The script targets the `methionine` GPU node, matching the completed A block.

## Time labels
The completed WT-MetaD block contains 25 ps of metadynamics sampling, while the
AMBER absolute clock ran from 225 to 250 ps. Therefore the continuation is
**WT-MetaD 25 -> 50 ps**, while the AMBER output clock is expected to continue
**250 -> 275 ps**.

## Outputs
The job creates a private work directory
`QM_EMMA_NH3_CH3Br_WTMETA_A_25_50PS_<JOBID>/`, including:

- final `NH3_CH3Br_WTMETA_A_50PS.rst7`
- accumulated `HILLS_NH3_CH3Br`
- `COLVAR_NH3_CH3Br_25_50PS`
- NetCDF trajectory
- qm_emma metrics and daemon log
- reconstructed `FES_NH3_CH3Br_0_50PS.dat` when `plumed sum_hills` succeeds

A compact results tarball is also written in the submission directory. Set
`INCLUDE_TRAJ=1` when submitting if you also want the NetCDF included in that
tarball.
