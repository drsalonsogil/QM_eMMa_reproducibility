# Revised manuscript: replace XccOpgD with GH125 scaling (before new results)

## Sections to update

- Remove the XccOpgD-specific row in Table 1, Section 3.5, Section 4.5 large-system retrospective comparison and the XccOpgD model Figure 2. Confirm in the current DOCX whether a figure number has been reallocated in the prior editorial pass.
- Replace the large-QM-region methods section with the proposed **GH125 nested-region scaling benchmark** (see draft below), subject to actual mask/charge/geometry validation.
- Replace the XccOpgD timing figure with plots of `n electronic centers` against mean ± SD of each measured QM_eMMa stage, and plot complete SANDER ps/day separately on both GPU configurations.
- Keep GH125 A–E fixed-frame replay and independent A/D dynamics and the validated aqueous Menshutkin free-energy comparison. Introduce the alanine-dipeptide FES as the converged enhanced sampling result only after independent convergence checks are complete.
- Remove references to the 18% TeraChem superiority and unsupported direct performance parity. The primary claim is **QM_eMMa access to open GPU-accelerated DFT/MM with well-characterized practical costs**.
- Explain that v1 includes the historic XccOpgD reproducibility data, while v2 aligns with the revised paper and leaves those archived records accessible.

## Proposed methods text (adapt exact numbers AFTER `regions/model_summary.csv` exists)

"To characterize the dependence of QM_eMMa performance on QM-region size without comparing different biochemical systems, we constructed a nested series of QM regions in the same GH125 D220N α-mannosidase model. The smallest region included the complete carbohydrate residues ROH426 and 0MA427, without covalent QM/MM cuts. Successively larger QM regions were defined by adding chemically intact side-chain fragments of residues contacting the carbohydrate (first interaction sphere) and interacting side chains of neighboring residues (second interaction sphere). Residue selection was based on a predeclared heavy-atom contact rule applied to a single reference structure, and each mask and QM/MM boundary was recorded explicitly. For every model, the number of real QM atoms, link atoms and total electronic centers was recorded, together with the charge assigned to the QM subsystem. All calculations used the same AMBER topology, starting coordinates and velocities, embedding cutoff, DFT method, basis set and numerical settings. Independent unbiased 1 ps QM/MM NVT trajectories were run for each QM-region model at 300 K using a 1 fs timestep, PBE/def2-SVP with density fitting, an SCF threshold of 10^−9 Eh, and PySCF grid level 2. Each model was benchmarked separately on an NVIDIA RTX 3090 and on the allocated H200 NVL device, with GPU partition/MIG status and CPU resources recorded. Time-resolved QM_eMMa diagnostics were analyzed after a fixed warm-up interval. Component-level electronic timings and full SANDER trajectory throughputs were reported separately, using mean and standard deviation of QM/MM requests and actual walltime, respectively."

**Do not insert this text unaltered until the actual model masks, charges, bridge settings and hardware are confirmed.** It is a protocol draft, not a completed Results section.

## Figure outline

- Fig. N(A): GH125 enzyme and nested QM regions, with side chains color coded by first/second contact sphere and drawn QM/MM cuts (author-generated structural rendering).
- Fig. N(B): SCF and gradients vs actual number of electronic centers; one curve per measured timing metric (± SD over late evaluations) on RTX3090.
- Fig. N(C): identical measurements on the H200 NVL allocation (explicitly label MIG when used).
- Fig. N(D): complete MD throughput (ps/day) for both GPUs. Do not confuse time per GPU4PySCF request with time per full AMBER MD step.

Add per-size methods/metrics tables to SI with region residue masks, signed net charges, n link atoms, warm-start/fallback statistics and hardware info. This directly responds to Reviewer 1 (timing definitions) and Reviewer 2 (size dependence of interface overhead).
