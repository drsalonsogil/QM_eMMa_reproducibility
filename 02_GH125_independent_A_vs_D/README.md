# GH125 A vs D paired NVT1000 default gate

This package performs the follow-up requested after the GH125 A-E SCF/grid study.
It runs two complete 1000-step QM/MM NVT trajectories in ONE Slurm submission,
starting independently from the exact same GH125 restart and using the same
Langevin seed.

Only the electronic convergence/grid settings differ:

- A (current validated reference): `conv_tol=1e-10`, PySCF grid level 3
- D (candidate default): `conv_tol=1e-9`, PySCF grid level 2

Everything else is identical: PBE/def2-SVP, density fitting, previous-density
reuse with cold fallback, persistent Python/GPU4PySCF daemon + FIFO transport,
1000 x 1 fs NVT at 300 K, qmcut=10 A, qmmm_int=1, qm_ewald=0, no QM SHAKE,
and observational PLUMED CVs.

The prior same-frame A-E result is bundled in `AE_D_REFERENCE.json`: D gave a
1.2799x median electronic speedup, centered relative-energy RMS 0.002663
kcal/mol, QM-force RMS 0.005513 kcal/mol/A, and passed the study's MD-tight gate.
This A-vs-D run adds the missing dynamic test.

## Why identical trajectories are NOT required

The two branches use slightly different numerical forces. Even when both sample
the same physical distribution, chaotic MD will eventually separate the
coordinates. Therefore the analysis deliberately evaluates two things:

1. **Early paired behavior** (first 100 fs) where direct CV correlation/RMSE is
   still informative.
2. **Full 1-ps statistical behavior**: temperature/energy distributions,
   puckering and reactive-distance distributions, RMSD-to-start distributions,
   stability, SCF fallback rate, and performance.

Late-time coordinate identity is not used as a pass criterion.

## Run

```bash
cd $HOME/tests_QMMM
unzip gpu4pyscf_GH125_QMMM_AD_DEFAULT_GATE_v1.zip
cd gpu4pyscf_GH125_QMMM_AD_DEFAULT_GATE_v1
chmod +x preflight.sh terachem run_cpptraj_ad.sh monitor_ad.sh
./preflight.sh
```

The expected final line is:

```text
PREFLIGHT: PASS
```

Submit the entire study with one command:

```bash
JOBID=$(sbatch --parsable run_GH125_AD_DEFAULT_GATE.sbatch)
echo $JOBID
```

Monitor:

```bash
./monitor_ad.sh $JOBID
```

or:

```bash
tail -f GH125_AD_GATE.${JOBID}.out
```

The batch runs A first and D second on the same allocated GPU/node. Both use
`GH125_M2_frame0.rst7` directly; D does **not** start from A's final restart.

## Outputs

Working directory:

```text
AD_COMPARE_JOBID/
  A/
  D/
  structural/
  AD_analysis/
```

Main report:

```text
AD_COMPARE_JOBID/AD_analysis/AD_report.txt
```

Machine-readable outputs:

```text
AD_summary.json
AD_performance.csv
AD_thermo_summary.csv
AD_CV_summary.csv
AD_stepwise_thermodynamics.csv
```

Structural analysis uses Amber `cpptraj` and reports:

- protein C-alpha RMSD to the common starting restart;
- QM-region (`:426-427`) RMSD to the common starting restart;
- final A-vs-D C-alpha RMSD;
- final A-vs-D QM-region RMSD.

PLUMED analysis uses every MD step and compares:

- mannose puckering phi (circular statistics), theta and amplitude;
- ASN219:OD1--ROH426:HO1 distance;
- 0MA427:C1--WAT482:O distance;
- GLU392:OE1--WAT482:H1 distance.

Thermodynamic analysis uses Amber's ntpr=10 records and compares TEMP, Etot,
EKtot, EPtot and EXTERNESCF. Block-bootstrap confidence intervals are used for
mean differences to reduce the impact of time correlation. For large energies,
the report also gives the Wasserstein distance between centered fluctuations.

Performance analysis compares wall time, ps/day, SCF cycles, SCF time, QM and MM
gradient time, compute time, daemon request time and fallback frequency.

Figures are generated separately for timing, SCF cycles, temperature, each
PLUMED CV, C-alpha RMSD and QM-region RMSD.

## Automatic decision

`AD_report.txt` contains two levels of checks.

**Hard gate**: prior same-frame force gate passed; both trajectories reach step
1000; no NaN/SANDER BOMB; D is at least 5% faster in wall-clock throughput; D
fallback rate <=1%; both mean temperatures remain 285-315 K; A/D mean
temperatures differ by <=5 K.

**Supportive similarity screen**: generous short-trajectory screening thresholds
for CV distribution distances and RMSD-to-start means. These are diagnostics,
not universal physical laws. Failure of a supportive item means "run a longer or
replicated validation", not "D is physically wrong".

Possible recommendations:

```text
PROMOTE_D_AS_GH125_DEFAULT_WITH_A_RETAINED_AS_REFERENCE_FALLBACK
D_PASSES_HARD_GATE_BUT_EXTEND_DYNAMIC_VALIDATION_BEFORE_DEFAULT
DO_NOT_PROMOTE_D_YET
```

## Result bundle

At completion the batch writes:

```text
GH125_QMMM_AD_DEFAULT_GATE_v1_results_JOBID.tar.gz
```

This archive intentionally excludes the two large NetCDF trajectories, because
all trajectory-dependent analyses are already run on the HPC. The raw `.nc`
files remain in `AD_COMPARE_JOBID/A` and `AD_COMPARE_JOBID/D`.

If you explicitly want the NetCDF files in the tarball, submit with:

```bash
INCLUDE_TRAJ=1 sbatch run_GH125_AD_DEFAULT_GATE.sbatch
```

For review, send back the result tarball; it contains all reports, metrics,
PLUMED series, mdout files, final restarts and cpptraj-derived structural data.
