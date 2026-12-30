#!/usr/bin/env bash
# Import price data from CSV, Parquet or DuckDB files into data/, where Crimson reads it. Needs Python 3.12 or newer.
#   scripts/import.sh prices/ --tickers SPY,NVDA --from 2024-01-01
#   scripts/import.sh --help
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
. "$root/scripts/python.sh"
need_python requirements.txt
# --out given later wins, so this is only the default.
exec "$root/.venv/bin/python" "$root/importer/import_bars.py" --out "$root/data" "$@"
