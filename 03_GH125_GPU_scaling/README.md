# QM_eMMa GH125 scaling — SLURM-only v2 (20 November 2026)

This package replaces the paper's XccOpgD performance study with a GH125 model-size series. It keeps the original v1 software/reaction data unchanged for reproducibility v2. **No calculations have been executed on the HPC in this package.** All MD, daemon and timing runs **require Slurm**; shell utilities only prepare inputs, review residue selections, submit jobs or stage datasets.

## Exact HPC integration, inherited from working PeOpgD run.sbatch

- Amber22 setup `/software/amber22/amber.sh`.
- `/home/santi/venvs/gpu4pyscf-cu12/bin/python` and existing QM_eMMa source `/home/santi/PeOpgD/qmmm/QM_eMMa-main` (no pip installation).
- Local `bin/qm_emma` symlinked to the `terachem` EXTERN command; resident `python -u -m qm_emma.daemon` with named FIFO channels and ready-file handshake.
- PLUMED 2.8 kernel and its `libmpi.so.40` dependency resolved inside the Slurm allocation, consistent with the known working run (even for unbiased runs).
- Numerical setting D: PBE/def2-SVP, density fitting, SCF `1e-9`, grid 2 and previous-density reuse. `max_cycle=200` consistent with the *recent working PeOpgD script*; this differs from the historical GH125 A–E study's 100 and must be stated in the revised manuscript.
- Default Slurm `gpu` partition, `methionine`, `--gres=gpu:1` (RTX 3090), four CPU cores; 64 GB for GH125 scaling.
- `tryptophane` requires **explicit** `--gres=gpu:nvidia_h200_nvl:1` and `ALLOW_H200=YES`; no default job uses H200 while it is fully booked.

Adjust site paths in `config/site.env` if needed.

## 1 — Installation and input import (NO simulations on login shell)

```bash
cd /home/santi/tests_QMMM
unzip QM_eMMa_GH125_Scaling_v2_SLURM.zip
cd QM_eMMa_GH125_Scaling_v2_SLURM

bash scripts/import_gh125.sh /absolute/path/to/validated_GH125.prmtop /absolute/path/to/GH125_M2_frame0.rst7
python3 scripts/build_regions.py
cat regions/model_summary.csv
```

These shell commands only copy files and generate candidate QM masks; they do not run molecular dynamics. Use the original matching topology and 1 fs A-versus-D starting restart with coordinates, velocities and box. `:426-427` is the expected carbohydrate-only core. The builder selects side-chain fragments according to 4 Å first/second-sphere distances and *proposes* ~70/95/120/150-center models. Link atoms are counted separately; actual sizes will depend on topology and chemistry. Do not call second-sphere selections confirmed until the selection table demonstrates they are present.

## 2 — Chemical approval (before any run)

For **each** model in `regions/model_summary.csv`:

```bash
python3 scripts/approve_region.py QM0_core
# Repeat with real generated model names, after review of charge, mask, cuts, residues.
```

The script requires deliberate manual confirmation and records the data hashes. The shell does not run any simulation. If a region cannot be chemically validated, do not approve or benchmark it. An edited manifest invalidates previous approvals.

## 3 — Smoke tests ONLY on methionine first

```bash
sbatch --export=ALL,MODEL=QM0_core,MODE=smoke submit_scaling.slurm
# Or submit all chemically approved models (20 steps per model):
bash scripts/submit_matrix.sh smoke methionine
```

Inspect each `runs/methionine/<model>/smoke` result for SCF convergence, QM/MM link atoms, gradients and correct QM charges before proceeding. Every job creates its own `.qm_emma` directory, `run_metadata.json`, `walltime.json`, raw diagnostics and end restart. Jobs cannot execute outside Slurm and refuse to overwrite existing run directories.

## 4 — One-ps production on methionine (after smoke checks)

```bash
bash scripts/submit_matrix.sh benchmark_1ps methionine
```

Each model uses an independent 1,000-step NVT (1 fs) trajectory from the **same original GH125 microstate** on one RTX 3090, with fixed electronic settings and retained previous-step density. `--time=2-00:00:00` is an initial limit; do not claim completion if any run is stopped by the scheduler. Use the real number of completed force evaluations when analyzing timings.

**Later, when tryptophane is available, for the controlled GPU comparison only:**

```bash
bash scripts/submit_matrix.sh smoke tryptophane
# After verifying the H200 smoke tests:
bash scripts/submit_matrix.sh benchmark_1ps tryptophane
```

These commands explicitly select `--nodelist=tryptophane --gres=gpu:nvidia_h200_nvl:1`, and export `ALLOW_H200=YES`. The exact allocation (full H200 NVL or MIG) is recorded via Slurm and `nvidia-smi`; do not describe a MIG allocation as a full H200.

## 5 — Analysis through Slurm

```bash
sbatch submit_analysis.slurm
```

`analyze_scaling.py` reads the successful per-run `.qm_emma/metrics.csv` files and writes `analysis/` summaries and figures (sample mean ± SD for per-request timing after 100 warm-up evaluations). SCF, QM gradient, MM gradient, parse/setup/transfer, compute total and daemon-request total must be kept correctly nested: **do not sum inclusive timing fields as if independent**. Full SANDER walltime per timestep/ps-day is separate from daemon timing. 1,000 steps in one trajectory give *within-trajectory SD*, not replicate uncertainty of mean or GPU-to-GPU variability.

## 6 — Reproducibility v2 staging

Copy the original repository and repackage its completed GH125 A–E and Menshutkin reactive benchmark unchanged. Keep XccOpgD in the original v1 history, but remove it from the revised manuscript; mark the old GH125 metadynamics surface exploratory only. Then include new scaling data, and subsequently Ace–Ala–Nme metadynamics and force/NVE validation:

```bash
cd /home/santi/tests_QMMM
git clone https://github.com/drsalonsogil/QM_eMMa_reproducibility.git QM_eMMa_reproducibility_v1_clone
cd QM_eMMa_GH125_Scaling_v2_SLURM
bash scripts/stage_v2_release.sh /home/santi/tests_QMMM/QM_eMMa_reproducibility_v1_clone
```

Data staging is a local file-copying operation, not a simulation or GitHub publication. Verify dataset completeness and SHA-256 hashes before any release.

## Constraints and unfinished validation

Region formal charges from residue names are *assumptions* requiring chemical review. No new simulations have yet succeeded. PBE/def2-SVP performance may be dominated by SCF convergence changes with QM-region composition; report SCF-cycle counts/fallback rate, not only elapsed time. No unverified TeraChem superiority claim should appear in the paper.
