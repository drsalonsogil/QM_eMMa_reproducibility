#!/bin/bash
set -eo pipefail
HILLS="${1:-HILLS_QM_EMMA_PUCK}"
OUT="${2:-FES_QM_EMMA_PUCK.dat}"
PLUMED_BIN="${PLUMED_BIN:-/software/PLUMED_2.8.0/bin/plumed}"
[[ -s "$HILLS" ]] || { echo "ERROR: HILLS file not found: $HILLS"; exit 2; }
"$PLUMED_BIN" sum_hills \
  --hills "$HILLS" \
  --outfile "$OUT" \
  --min 0,0 \
  --max 6.283185307179586,3.141592653589793 \
  --bin 200,200 \
  --mintozero
printf 'Wrote %s\n' "$OUT"
