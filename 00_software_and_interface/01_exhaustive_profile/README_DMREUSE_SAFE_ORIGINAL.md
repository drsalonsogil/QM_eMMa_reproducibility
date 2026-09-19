# GH125 NVT1000 — safe previous-density reuse benchmark

This package is an A/B performance benchmark against the completed GH125 job
**705879**.  The physical MD/QM/MM protocol is intentionally unchanged.

## What is identical to job 705879

- Same topology: `GH125_alpha_mannose_tip3p_oct.prmtop`
- Same initial coordinates: `GH125_M2_frame0.rst7`
- Same QM region: `:426-427` (24 QM atoms, no QM/MM covalent boundary)
- QM charge 0, multiplicity 1
- PBE/def2-SVP
- `qmmm_int=1`, `qmcut=10.0 A`, `qm_ewald=0`
- NVT, 300 K, Langevin `gamma_ln=2 ps^-1`
- `dt=1 fs`, 1000 steps = 1 ps
- `ig=71277`
- no SHAKE: `ntc=1`, `ntf=1`, `qmshake=0`
- same observational PLUMED CVs at stride 1
- same SCF tolerance, grid level and maximum cycles

The PLUMED output file names are changed only to avoid collisions.

## The only algorithmic change

Job 705879 included `n_mm` in the persistent-engine signature.  Therefore any
change in the number of MM point charges discarded the previous converged QM
density and forced a fresh SCF guess.

This benchmark removes `n_mm` from the electronic signature.  As long as the
QM electronic space is unchanged (QM atoms/order, method, basis, charge,
multiplicity and numerical SCF settings), every new request first tries:

```python
mf.kernel(dm0=previous_converged_dm)
```

The CURRENT MM coordinates and charges are always used to rebuild the current
QM/MM Hamiltonian.  Only the initial QM density comes from the previous step.

### Safe fallback

If a previous-density SCF fails to converge, the engine automatically rebuilds
the same current request and retries from a cold PySCF guess.  Only if that cold
SCF also fails does the job stop.

## Baseline: completed job 705879

```text
1001 / 1001 QM evaluations converged
NEW_CONDITION = 737
CONTINUE      = 264
nMM           = 869 ... 909
median SCF cycles       = 13
median QM evaluation    = 3.633 s
p95 QM evaluation       = 3.718 s
throughput               = 17.437 ps/day
seconds/ps               = 4954.94
```

These values are also stored in `baseline_705879.json`.

## Run

```bash
sbatch run_GH125_QMMM_NVT1000_DMREUSE_SAFE.sbatch
```

No Slurm wall-time limit is specified in this benchmark script.

At completion the job automatically prints a comparison with job 705879 and
creates:

```text
GH125_QMMM_NVT1000_DMREUSE_SAFE_results_JOBID.tar.gz
```

## New diagnostics

Every `result_*.json` records:

- `previous_n_mm`
- `delta_n_mm`
- `n_mm_changed`
- `reuse_density_requested`
- `density_guess`
- `fallback_used`
- warm/cold attempt times and cycles
- final SCF cycles and timing
- GPU free memory and CuPy pool size

The summary reports, among other values:

- number of MM-membership changes
- number of times the previous density was reused across an `nMM` change
- cold-fallback count
- median cycles/time for requests with changed vs unchanged `nMM`
- overall ps/day

You can rerun the comparison manually with:

```bash
python compare_to_705879.py GH125_QMMM_NVT1000_DMREUSE_JOBID_summary.json
```
