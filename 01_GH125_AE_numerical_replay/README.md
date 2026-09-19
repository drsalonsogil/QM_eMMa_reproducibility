# GH125 A-E SCF / DFT-grid study — single-batch pipeline

This package tests whether the current validated GPU4PySCF GH125 settings are more restrictive than needed for a QM/MM MD protocol, while preserving the same molecular system and electronic method.

## Scientific design

All configurations use:

- GH125 starting structure/topology supplied in the validated benchmark
- 300 K NVT, 1 fs timestep
- QM region `:426-427`
- PBE/def2-SVP
- density fitting ON
- electrostatic embedding from Amber EXTERN
- `qmcut=10 Å`, `qmmm_int=1`, `qm_ewald=0`
- previous converged density as `dm0`
- default DIIS settings
- `max_cycle=100`
- analytical QM and MM point-charge gradients

Only the SCF convergence tolerance and PySCF numerical-integration grid are varied:

| Config | `conv_tol` | PySCF grid level | Purpose |
|---|---:|---:|---|
| A | 1e-10 | 3 | Current validated reference |
| B | 1e-9 | 3 | Isolate looser SCF convergence |
| C | 1e-10 | 2 | Isolate grid reduction at strict SCF |
| D | 1e-9 | 2 | Combined candidate |
| E | 1e-9 | 1 | Aggressive grid candidate |

`conv_tol=1e-9` gives PySCF's usual implied orbital-gradient target near `sqrt(1e-9) ≈ 3.2e-5`, numerically close to the historical TeraChem `convthre=3e-5`; the definitions are not mathematically identical. Likewise, PySCF grid levels and TeraChem `dftgrid` integers are **not** one-to-one mappings. This pipeline therefore tests equivalence empirically on identical real QM/MM frames.

## Why one batch is sufficient

`run_GH125_AE_STUDY.sbatch` performs three stages sequentially on one GPU allocation:

1. **Capture**: run a 70-step real GH125 NVT prefix using the current validated A settings and the optimized persistent daemon/FIFO architecture. Every Amber-generated QM/MM request is saved.
2. **Replay**: evaluate every captured frame with A–E. Five persistent engine histories are maintained independently, so every configuration uses its own previous-frame density exactly as it would in a production trajectory. The execution order rotates (`A B C D E`, then `B C D E A`, etc.) to reduce GPU warm-up/thermal/order bias.
3. **Statistics**: exclude the first 10 replay frames from conclusions (they still build the correct density history), then perform paired analysis on the remaining ~60 frames.

## Statistics produced

For every configuration:

- convergence and cold-fallback rates
- SCF-cycle mean/median/IQR/percentiles
- SCF, QM-gradient, MM-gradient and total electronic timings
- paired speedup vs A
- 95% bootstrap CI of speedup and seconds saved
- paired sign-flip permutation p-value
- paired effect size (`Cohen dz` for seconds saved)
- fraction of frames faster than A
- signed and absolute energy differences vs A
- **centered energy RMS error** (constant offsets removed)
- QM-gradient RMS and maximum-component differences
- MM-gradient RMS and maximum-component differences
- force errors also converted to kcal mol^-1 Å^-1
- speedup stratified by `nMM changed` / `nMM unchanged`

Factor effects are reported separately:

- **B-A**: loosen SCF tolerance at grid 3
- **C-A**: grid 3 -> 2 at `1e-10`
- **D-C**: loosen SCF tolerance at grid 2
- **D-B**: grid 3 -> 2 at `1e-9`
- **E-D**: grid 2 -> 1 at `1e-9`

Two explicitly documented accuracy gates are reported (`ultra_strict` and `md_tight`). They are decision aids, not universal physical laws. The report also gives the fastest configuration passing each gate.

## Run — one submission

```bash
cd $HOME/tests_QMMM
unzip gpu4pyscf_GH125_AE_SCF_GRID_STUDY_v1.zip
cd gpu4pyscf_GH125_AE_SCF_GRID_STUDY_v1
chmod +x preflight.sh terachem run_GH125_AE_STUDY.sbatch
./preflight.sh
sbatch run_GH125_AE_STUDY.sbatch
```

The calculation does not require any earlier `server_QMMM...` directory.

To follow progress:

```bash
tail -f GH125_AE_STUDY.<JOBID>.out
```

The replay prints one line per configuration/frame, e.g. cycles, SCF time and total time.

## Main outputs

At completion:

```text
AE_STUDY_<JOBID>/AE_analysis/AE_report.txt
AE_STUDY_<JOBID>/AE_analysis/AE_summary.json
AE_STUDY_<JOBID>/AE_analysis/AE_config_summary.csv
AE_STUDY_<JOBID>/AE_analysis/AE_factor_effects.csv
AE_STUDY_<JOBID>/AE_analysis/AE_total_time_boxplot.png
AE_STUDY_<JOBID>/AE_analysis/AE_cycles_boxplot.png
AE_STUDY_<JOBID>/AE_analysis/AE_accuracy_speedup.png
```

and a complete bundle:

```text
GH125_AE_SCF_GRID_STUDY_v1_results_<JOBID>.tar.gz
```

Send that `.tar.gz` back for interpretation.

## Default accuracy gates

The automatic report uses two deliberately conservative tiers.

### Ultra-strict

- centered energy RMS <= `1e-6 Eh`
- median QM gradient RMS difference <= `1e-6 Eh/Bohr`
- QM gradient max-component p95 <= `1e-5 Eh/Bohr`
- median MM gradient RMS difference <= `1e-7 Eh/Bohr`
- MM gradient max-component p95 <= `1e-6 Eh/Bohr`

### MD-tight

- centered energy RMS <= `1e-5 Eh`
- median QM gradient RMS difference <= `1e-5 Eh/Bohr`
- QM gradient max-component p95 <= `1e-4 Eh/Bohr`
- median MM gradient RMS difference <= `1e-6 Eh/Bohr`
- MM gradient max-component p95 <= `1e-5 Eh/Bohr`

The force distributions and frame-to-frame relative-energy error should be inspected alongside these binary gates before changing production settings.

## Scope of the conclusion

This is a **paired local numerical/performance study**: B-E are replayed on the same real frames generated by A, which is exactly what is needed to measure SCF/grid cost and instantaneous energy/force sensitivity without trajectory divergence confounding the comparison. It does not by itself prove that the winning looser configuration will produce an indistinguishable long-time trajectory. After selecting the fastest configuration that meets the desired force/relative-energy criterion, the appropriate next validation is a short independent MD run with that setting.
