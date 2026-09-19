# GH125 NVT1000 — OPTIMIZED_SAFE_v3

This package runs the **same GH125 NVT1000 physical/electronic protocol** as `DMREUSE_SAFE_v1`, while removing infrastructure overhead identified by the exhaustive profile.

## What is exactly unchanged

The following four files are byte-for-byte identical to the supplied `DMREUSE_SAFE_v1` package:

- `GH125_M2_frame0.rst7`
- `GH125_QMMM_NVT1000_DMREUSE_SAFE.in`
- `GH125_alpha_mannose_tip3p_oct.prmtop`
- `plumed.dat`

Therefore the main production remains:

- 1000 steps × 1 fs = 1 ps
- NVT 300 K, Langevin `gamma_ln=2 ps^-1`
- no SHAKE (`ntc=1`, `ntf=1`, `qmshake=0`)
- same random seed `ig=71277`
- QM mask `:426-427`
- PBE/def2-SVP
- **density fitting retained**
- `conv_tol=1e-10`, `max_cycle=100`, grid level 3
- `qmmm_int=1`, `qmcut=10.0`, `qm_ewald=0`
- PLUMED remains observational with the same `STRIDE=1`
- previous converged density is the SCF guess; cold fallback on failure

## Production optimizations actually enabled

### 1. Persistent direct EXTERN bridge

Old path, every femtosecond:

`Amber -> new Python -> NumPy import -> TCP -> HELLO -> SUBMIT -> STATUS polling -> RESULT -> exit`

New path:

`Amber -> tiny Bash shim -> FIFO -> already-running Python/GPU4PySCF daemon -> FIFO -> Amber`

This removes a Python interpreter/import, TCP setup, HELLO and repeated 50-ms polling for every QM/MM evaluation.

### 2. No per-request compressed diagnostic files

The production path no longer writes `request_XXX.npz`, `request_XXX.json` and `result_XXX.json` every step. Metrics are accumulated in memory and checkpointed only every 100 requests. A tiny live file is updated every 10 requests for monitoring.

### 3. No profiling-only CUDA barriers

`G4P_SYNC_TIMING=0` removes the explicit synchronization calls that were useful for attribution in job 731214 but should not be required in production. Final host gradients still force the necessary device completion before Amber receives forces.

### 4. Cache the CPU Mole/basis definition

The QM atom list and basis are constant. PySCF's `Mole.set_geom_()` updates the coordinates directly, so basis parsing does not need to be repeated at every MD step.

**Important safety choice:** MF/DF/QMMM objects are still rebuilt fresh at every geometry. We intentionally do not reuse/reset a live GPU density-fitting object because current GPU4PySCF versions have a known stale-auxiliary-geometry failure mode after in-place geometry changes.

## Exact HPC commands

Copy the ZIP to the same parent location used for the earlier GH125 tests, then:

```bash
cd $HOME/tests_QMMM
unzip gpu4pyscf_GH125_QMMM_NVT1000_OPTIMIZED_SAFE_v3.zip
cd gpu4pyscf_GH125_QMMM_NVT1000_OPTIMIZED_SAFE_v3
sha256sum -c MANIFEST.sha256
chmod +x terachem monitor_optimized.sh
```

Launch the optimized NVT1000:

```bash
JOBID=$(sbatch --parsable run_GH125_QMMM_NVT1000_OPTIMIZED_SAFE.sbatch)
echo $JOBID
```

Check Slurm/output:

```bash
squeue -j $JOBID
tail -f GH125_OPT_SAFE.${JOBID}.out
```

Monitor the optimized engine (updates every 10 QM requests):

```bash
./monitor_optimized.sh $JOBID
```

When complete, upload back:

```text
GH125_QMMM_NVT1000_OPTIMIZED_SAFE_v3_results_JOBID.tar.gz
```

That tarball contains the MD outputs, restart/trajectory, PLUMED observables, daemon metrics and the final timing summary.

## Optional: verify numerical equivalence on frames from profiling job 731214

The exhaustive profiler stores `request_XXX.npz`. If its directory is, for example,

```text
/path/to/server_QMMM_NVT1000_PROFILE_731214
```

run:

```bash
sbatch validate_engine_equivalence.sbatch \
  /path/to/server_QMMM_NVT1000_PROFILE_731214 100 101
```

This runs the original fresh-build `DMREUSE_SAFE` engine and the new optimized engine on the same consecutive pair and checks energy and both QM/MM gradients.

## Optional: explore further SCF optimizations OFFLINE

Do not change the main NVT1000 settings yet. Use captured requests instead:

```bash
sbatch benchmark_profile_frames.sbatch \
  /path/to/server_QMMM_NVT1000_PROFILE_731214 \
  "20:21,50:51,100:101"
```

It compares:

- `df_previous` — current production semantics
- `df_linear` — two-density linear predictor
- `df_previous_diis12` — larger DIIS space
- `direct_previous` — no density fitting

`direct_previous` is intentionally **not** the production default because removing density fitting changes the numerical approximation. It is included only to determine whether a later validated protocol should consider it.

## Expected interpretation

The exhaustive job 731214 had approximately 3.09 s median server-worker time, 2.96 s compute time, 2.12 s SCF, 0.77 s QM gradient, and ~3.65 s complete wrapper time after ~127 requests. The primary expected gain of v3 is therefore outside the SCF: eliminating the ~0.5–0.6 s wrapper/protocol layer. CPU-Mole caching and removal of redundant synchronization may provide additional smaller gains. The SCF itself remains the next major optimization target and is addressed by the optional offline tuner rather than by changing the production physics blindly.
