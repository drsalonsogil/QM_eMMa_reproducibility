# GH125 NVT1000 exhaustive end-to-end profiling package

This directory is ready to copy to the HPC and submit. **No code editing is required.**
It is derived directly from `gpu4pyscf_GH125_QMMM_NVT1000_DMREUSE_SAFE_v1`.

## 1. What remains physically identical

The production input is unchanged:

- topology: `GH125_alpha_mannose_tip3p_oct.prmtop`
- initial restart: `GH125_M2_frame0.rst7`
- QM region: `:426-427` (24 QM atoms)
- charge 0, multiplicity 1
- PBE/def2-SVP
- `qmmm_int=1`
- `qmcut=10.0 A`
- `qm_ewald=0`
- NVT 300 K, Langevin `gamma_ln=2 ps^-1`
- 1000 steps, `dt=0.001 ps` = 1 ps
- `ig=71277`
- no SHAKE (`ntc=1`, `ntf=1`, `qmshake=0`)
- PLUMED remains observational only, stride 1, no bias
- SAFE previous-density reuse remains enabled
- cold fallback occurs only if the warm SCF fails to converge

There is **no warm+cold A/B calculation inside the trajectory** and no duplicated gradient.

## 2. Important finding from inspection of the current code

The current `GPU4PySCFEngine` is persistent only with respect to `previous_dm`.
It does **not** keep a persistent PySCF/GPU4PySCF `mol/mf/DF/QMMM` object.
Every QM evaluation currently performs, again:

1. `gto.M(...)`
2. `RKS/UKS(...)`
3. `.density_fit()`
4. `.to_gpu()`
5. `gpu_qmmm.mm_charge(...)`
6. SCF
7. QM gradient
8. MM point-charge gradient

Therefore the previously discussed stale-`auxmol` risk from reusing/resetting one
DF object is **not active in this code path**. Conversely, complete object rebuild
on every 1-fs step is now a major candidate performance cost and is measured here.

The original server also writes `request_XXX.npz`, `request_XXX.json`, and
`result_XXX.json` every evaluation. Those I/O costs were outside
`compute_total_s`; this package measures them separately.

Finally, Amber invokes `terachem` as a new executable for every EXTERN call.
The profiling package now measures the complete process lifetime including
Python interpreter startup/imports, file parsing, TCP connection, HELLO/SUBMIT,
polling, result transfer, and output formatting.

## 3. Files changed/added

- `persistent_engine.py`: synchronized fine-grained engine timings; physics unchanged.
- `extern_qm_server.py`: server orchestration, per-request I/O and socket timing.
- `terachem`: very thin shell launcher measuring complete process lifetime.
- `terachem_client.py`: the former Python EXTERN wrapper with client-side timings.
- `analyze_exhaustive_profile.py`: automatic end-to-end accounting and nMM analysis.
- `monitor_profile.sh`: optional live monitor.
- `run_GH125_QMMM_NVT1000_EXHAUSTIVE_PROFILE.sbatch`: ready-to-submit job.
- `terachem_original_DMREUSE_SAFE.py`: untouched previous wrapper, retained for audit.
- `README_DMREUSE_SAFE_ORIGINAL.md`: previous package README retained for audit.

All topology/restart/MD/PLUMED files are carried over from the supplied package.

# EXACT RUN PROCEDURE

Assume the ZIP was copied to a directory such as `$HOME/tests_QMMM`.

```bash
cd $HOME/tests_QMMM
unzip gpu4pyscf_GH125_QMMM_NVT1000_EXHAUSTIVE_PROFILE_v1.zip
cd gpu4pyscf_GH125_QMMM_NVT1000_EXHAUSTIVE_PROFILE_v1
```

Verify the package:

```bash
sha256sum -c MANIFEST.sha256
```

Make launchers executable (normally already preserved by unzip):

```bash
chmod +x terachem terachem_client.py analyze_exhaustive_profile.py monitor_profile.sh
```

Submit exactly:

```bash
JOBID=$(sbatch --parsable run_GH125_QMMM_NVT1000_EXHAUSTIVE_PROFILE.sbatch)
echo $JOBID
```

Optional live monitoring from the same directory:

```bash
./monitor_profile.sh $JOBID
```

Normal Slurm status:

```bash
squeue -j $JOBID
```

Follow the main log if desired:

```bash
tail -f GH125_PROFILE.${JOBID}.out
```

Do **not** run a second NVT1000 in this directory at the same time, because Amber
uses fixed temporary EXTERN filenames (`tc_job.inp`, `tc_job.dat`, etc.).

# 4. What the job creates

The main compact file to return for analysis is:

```text
GH125_QMMM_NVT1000_EXHAUSTIVE_PROFILE_results_JOBID.tar.gz
```

The tarball intentionally includes the timing data and `result_*.json`, but not
all `request_*.npz` files. The request files remain in the job directory in case
we later want an offline DF/direct or fresh/reuse benchmark.

The most useful automatically generated files are:

```text
GH125_QMMM_NVT1000_PROFILE_JOBID_report.txt
GH125_QMMM_NVT1000_PROFILE_JOBID_summary.json
GH125_QMMM_NVT1000_PROFILE_JOBID_merged.csv
client_profile_JOBID.jsonl
wrapper_profile_JOBID.tsv
server_QMMM_NVT1000_PROFILE_JOBID/server_profile.jsonl
gpu_profile_JOBID.csv
```

# 5. Questions this run answers quantitatively

The analyzer separates:

```text
sander total wall time
└── complete EXTERN wrapper lifetime
    ├── Python startup/import + shell
    ├── input parsing
    ├── TCP connect / HELLO / SUBMIT / polling / RESULT
    └── active server worker
        ├── request NPZ/JSON I/O
        ├── engine init/update
        └── GPU4PySCF compute
            ├── molecule build
            ├── RKS/UKS setup
            ├── density_fit wrapper
            ├── to_gpu
            ├── MM-charge embedding setup
            ├── SCF
            ├── make_rdm1
            ├── gradient-object setup
            ├── QM gradient
            ├── MM gradient
            └── GPU -> CPU transfer
```

It also compares requests with `nMM` changed versus unchanged, records SCF cycles,
and tracks GPU free memory/CuPy-pool growth.

This lets us choose the next optimization based on evidence:

- large `qm_grad_s + mm_grad_s` -> optimize gradient path;
- large wrapper-minus-server time -> eliminate per-step Python process/TCP setup;
- large server I/O -> stop per-step request/result dumps in production;
- large Amber-outside-wrapper time -> investigate Amber MM/EXTERN/PLUMED side;
- large object-build/to-GPU/MM-charge setup -> make the QM/MM object genuinely persistent;
- strong nMM-change penalty -> fixed-size MM embedding / persistent MM buffers become high priority;
- large D2H -> reduce synchronization/host transfers;
- growing CuPy pool -> investigate allocation/rebuild behavior.

# 6. Return the results

After completion, upload only:

```text
GH125_QMMM_NVT1000_EXHAUSTIVE_PROFILE_results_JOBID.tar.gz
```

That is sufficient for the next optimization decision. Keep the full job directory
on the HPC until we decide whether to use selected `request_*.npz` frames for the
DF-vs-direct and genuinely-persistent-object microbenchmarks.


## Amber22 + Bash nounset compatibility

The Slurm script deliberately uses `set +u` while sourcing `/software/amber22/amber.sh` and the Python virtual environment, then restores `set -u`. Amber22's environment script may reference `PERL5LIB` before it has been defined; sourcing it under Bash `nounset` aborts with `PERL5LIB: unbound variable`. This does not change the simulation.
