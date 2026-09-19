# XccOpgD QM/MM NPT1000 — DEFAULT_D_v1

This is the same XccOpgD 1-ps NPT QM/MM calculation used in the previous tests, now with the **GH125-selected D numerical configuration**:

- `conv_tol = 1e-9`
- PySCF `grid_level = 2`
- `max_cycle = 100`
- density fitting ON
- previous converged AO density reused as `dm0`, with cold fallback
- persistent Python/GPU4PySCF daemon + local FIFO bridge

The physical XccOpgD inputs are byte-for-byte unchanged from the supplied `XccOpgD.zip`.

## System/protocol retained

- NPT, 300 K, 1 bar
- 1000 steps × 1 fs = 1 ps
- no SHAKE (`ntc=1`, `ntf=1`, `qmshake=0`)
- PBE/def2-SVP, charge -1, singlet, no D3
- `qmcut=12.0 A`, `qm_ewald=0`, `qm_pme=1`
- `lnk_method=1`, `adjust_q=2`, `qxd=.true.`
- original qmmask unchanged
- 107 real QM atoms + 8 QM/MM boundary bonds -> 115 expected QM centers after link insertion
- PLUMED observational only

`tc_job.tpl` is intentionally kept byte-identical to the original TeraChem setup. In this GPU4PySCF route it supplies the EXTERN method/basis information expected by Amber; the GPU4PySCF SCF/grid settings are explicitly overridden by the batch environment as configuration D.

## Important Slurm change

There is **no `#SBATCH --time` directive** in the production batch. The job therefore uses the partition/site default time policy rather than the old explicit 12-hour limit.

## Run

```bash
cd $HOME/tests_QMMM
unzip gpu4pyscf_XccOpgD_QMMM_NPT1000_DEFAULT_D_v1.zip
cd gpu4pyscf_XccOpgD_QMMM_NPT1000_DEFAULT_D_v1
chmod +x preflight.sh terachem monitor_default_D.sh
./preflight.sh
```

The preflight must end with:

```text
PREFLIGHT: PASS
```

Submit the calculation:

```bash
JOBID=$(sbatch --parsable run_XccOpgD_QMMM_NPT1000_DEFAULT_D.sbatch)
echo $JOBID
```

Monitor it:

```bash
./monitor_default_D.sh $JOBID
```

or:

```bash
tail -f XccOpgD_D.${JOBID}.out
```

Amber output:

```bash
tail -f XccOpgD_QMMM_NPT1000_D_${JOBID}.out
```

## What to expect/inspect

The monitor reports actual `nQM`, `nMM`, SCF cycles and the timing decomposition. The first runtime request should confirm ~115 QM centers (107 real atoms + 8 Amber link atoms).

The run automatically creates:

```text
XccOpgD_QMMM_NPT1000_DEFAULT_D_v1_results_JOBID.tar.gz
```

Please return that tarball for the A-vs-D/XccOpgD analysis.

## Fixed analysis issue

The summary parser in this package no longer counts Amber's final `A V E R A G E S` and `R M S  F L U C T U A T I O N S` synthetic `NSTEP` blocks as trajectory samples. Temperature, pressure, density, volume and energy statistics are computed only from real instantaneous MD step records.
