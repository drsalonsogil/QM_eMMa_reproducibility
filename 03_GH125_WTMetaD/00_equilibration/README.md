# qm_emma — GH125 10-ps unrestrained equilibration on tryptophane

Purpose: equilibrate the GH125 system for 10 ps before the planned puckering metadynamics, following the prior ML/MM 10-ps equilibration protocol as closely as practical while using the validated qm_emma configuration D.

## Source/protocol carried from the ML/MM 10-ps run
- Exact starting coordinates: `eq8_unrestrained_optional.rst` from the attached ML/MM archive.
- Exact topology: `GH125_alpha_mannose_tip3p_oct.prmtop`.
- 10 ps = 20,000 steps x 0.5 fs.
- 300 K, 1 bar.
- Langevin thermostat, friction/collision frequency 20 ps^-1.
- Monte Carlo barostat attempt interval 25 steps.
- Seed 12345; velocities are regenerated at 300 K, as the ML/MM script did.
- No positional restraints.
- PLUMED puckering + three reactive distances are observational only and printed every MD step.
- The original ML/MM PLUMED file is included as `plumed_mlmm_10ps_REFERENCE.dat` for provenance.

## qm_emma settings
- QM region: `:426-427` (ROH + 0MA; same chemical region used as ML region in the ML/MM protocol).
- PBE/def2-SVP, density fitting.
- Configuration D: `conv_tol=1e-9`, PySCF grid level 2, `max_cycle=100`.
- Previous-density reuse when the MM charge set changes, with cold fallback.
- Persistent daemon/FIFO architecture.
- `qmcut=10 Å`, `qm_ewald=0`, `qmmm_int=1`, `qmshake=0`.

### One unavoidable protocol detail
The OpenMM ML/MM system used `constraints=None, rigidWater=True`. Amber does not offer that exact water-only constraint pattern without also changing other X-H constraints through standard SHAKE modes. This qm_emma run therefore uses **no SHAKE at all** (`ntc=1`, `ntf=1`, `qmshake=0`). The 0.5-fs timestep is deliberately retained, so this is conservative and fully unrestrained in the Amber sense.

## GPU/node request
The batch pins the allocation to:

```bash
#SBATCH --partition=gpu
#SBATCH --nodelist=tryptophane
#SBATCH --gres=gpu:1
```

The historical ML/MM job in the supplied archive also ran on `tryptophane` and reported an NVIDIA H200 NVL. The batch records the actual allocated device with both `nvidia-smi` and CuPy so the qm_emma performance result can be attributed to the exact GPU allocated by SLURM.

There is intentionally **no `#SBATCH --time` directive**.

## Run
```bash
chmod +x preflight.sh terachem monitor_qm_emma_eq10ps.sh
./preflight.sh
JOBID=$(sbatch --parsable run_qm_emma_GH125_EQ10PS_D_TRYPTOPHANE.sbatch)
echo $JOBID
```

Monitor:
```bash
./monitor_qm_emma_eq10ps.sh $JOBID
```

## Main outputs
Directory: `QM_EMMA_EQ10PS_JOBID/`
- `GH125_QM_EMMA_D_EQ10PS.out`
- `GH125_QM_EMMA_D_EQ10PS.rst7` — restart for the subsequent metadynamics
- `GH125_QM_EMMA_D_EQ10PS.nc`
- `PUCK_QM_EMMA_EQ10PS`
- `REACTION_QM_EMMA_EQ10PS`
- `engine_metrics.csv/json`
- `gpu_info.txt`, `cupy_gpu_info.txt`
- `EQ10PS_summary.json`, `EQ10PS_report.txt`

Upload-friendly result bundle (trajectory excluded by default):
`qm_emma_GH125_EQ10PS_D_TRYPTOPHANE_v1_results_JOBID.tar.gz`

To include the NetCDF trajectory in the result bundle:
```bash
INCLUDE_TRAJ=1 sbatch run_qm_emma_GH125_EQ10PS_D_TRYPTOPHANE.sbatch
```

## v2 corrections for tryptophane

- The physical protocol is 10,000 steps x 1 fs = 10 ps (the v1 batch banner/metadata still displayed the older 20,000 x 0.5 fs plan even though the edited mdin used 10,000 x 1 fs).
- The batch now checks `ldd` on the PLUMED kernel and automatically searches for the OpenMPI `libmpi.so.40` runtime required by the installed PLUMED 2.8.0 build.
- `PLUMED_MPI_LIBDIR=/path/to/openmpi/lib` can be supplied at submission if the library lives in a non-standard location.
- The job explicitly warns when Slurm assigns an H200 MIG slice rather than a full H200 GPU. Job 770061 received `H200 NVL MIG 3g.71gb`, so it was not a full-H200 allocation.
