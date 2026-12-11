#!/usr/bin/env bash
# Usage: bash scripts/import_gh125.sh /abs/path/validated.prmtop /abs/path/validated_velocities.rst7
set -euo pipefail
[[ $# -eq 2 ]] || { echo 'Usage: import_gh125.sh TOPOLOGY.prmtop RESTART.rst7' >&2;exit 2;}
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
[[ -s "$1" && -s "$2" ]] || { echo 'Input missing or empty' >&2;exit 2;}
[[ ! -e "$ROOT/inputs/gh125.prmtop" && ! -e "$ROOT/inputs/gh125_start.rst7" ]] || { echo 'Inputs already imported; refusing overwrite' >&2;exit 3;}
SRC_TOP="$(realpath "$1")"; SRC_RST="$(realpath "$2")"
cp "$SRC_TOP" "$ROOT/inputs/gh125.prmtop"
cp "$SRC_RST" "$ROOT/inputs/gh125_start.rst7"
(
  cd "$ROOT/inputs"
  sha256sum gh125.prmtop gh125_start.rst7 > SHA256SUMS.txt
  printf 'Original topology: %s\nOriginal restart: %s\nImported UTC: %s\n' "$SRC_TOP" "$SRC_RST" "$(date -u +%FT%TZ)" > source_provenance.txt
)
echo 'Original source files copied; inspect SHA256SUMS.txt and source_provenance.txt.'
