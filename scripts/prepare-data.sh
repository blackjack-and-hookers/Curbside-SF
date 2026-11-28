#!/usr/bin/env bash
# Prepare the database consumed by Flask, pytest and the offline pack exporter.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data
case "${1:-snapshot}" in
  snapshot)
    if [[ -e data/parking.duckdb ]]; then
      echo 'Keeping existing data/parking.duckdb.'
    else
      git lfs pull --include='snapshots/parking.duckdb.zst'
      temp=$(mktemp data/parking.duckdb.XXXXXX)
      trap 'rm -f "$temp"' EXIT
      zstd -qd -c snapshots/parking.duckdb.zst > "$temp"
      # Never overwrite another import that finished during decompression.
      ln "$temp" data/parking.duckdb || test -s data/parking.duckdb
    fi
    if [[ ! -e data/holidays.json ]]; then cp snapshots/holidays.json data/holidays.json; fi
    ;;
  recent) uv run --locked python recent.py ;;
  full) uv run --locked python sync.py ;;
  *) echo 'Usage: scripts/prepare-data.sh [snapshot|recent|full]' >&2; exit 2 ;;
esac
