#!/usr/bin/env bash
# Check that Crimson itself gives correct numbers, by comparing it with TA-Lib, DuckDB, backtesting.py and vectorbt.
# This tests the engine. It says nothing about whether a strategy is good. Needs Python 3.12 or newer.
#   scripts/validate.sh                      on the sample data
#   BT_TEST_DATA=data scripts/validate.sh    on your import, if it has the sample's tickers and dates
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
. "$root/scripts/python.sh"
data=$(cd "${BT_TEST_DATA:-$root/testdata}" && pwd)
[ -x "$root/.blood/blood" ] || "$root/scripts/setup.sh"
need_python validation/requirements.txt
cd "$root"
echo "1 of 2: the engine's own tests"
(cd engine && ../.blood/blood check && ../.blood/blood test && ../.blood/blood build -o ../bin/bt)
echo "2 of 2: comparisons with other tools"
BT_TEST_DATA=$data .venv/bin/python -m pytest -q validation "$@"
