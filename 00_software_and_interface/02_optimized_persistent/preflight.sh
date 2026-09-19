#!/bin/bash
set -e
cd "$(dirname "$0")"
echo '=== checksum ==='
sha256sum -c MANIFEST.sha256
echo '=== Python syntax ==='
python -m py_compile ./*.py
echo '=== shell syntax ==='
for f in ./*.sh ./*.sbatch terachem; do bash -n "$f"; done
echo '=== physical input hashes ==='
sha256sum GH125_M2_frame0.rst7 GH125_QMMM_NVT1000_DMREUSE_SAFE.in GH125_alpha_mannose_tip3p_oct.prmtop plumed.dat
echo 'PREFLIGHT: PASS'
