#!/usr/bin/env bash
# Run a strategy, show the result, and save it to results/ as JSON and as an HTML report. No Python needed.
#   scripts/backtest.sh examples/01-ema-cross-daily.json
#   scripts/backtest.sh my-strategy.json --ticker NVDA --from 2026-01-01
# Running the same command again replaces its files. Other options make other files.
# Takes the --ticker, --from, --to, --timeframe, --param and --data options of `bin/bt run`. Uses data/, or testdata/ if you have imported nothing.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
[ $# -gt 0 ] && [ -f "$1" ] || { echo "usage: scripts/backtest.sh <strategy.json> [--ticker T] [--from date] [--to date] [--timeframe 5m] [--param name=value]" >&2; exit 2; }
for a in "$@"; do
  case "$a" in --json | --summary | --out) echo "error: this script saves the files itself; use bin/bt run for $a" >&2; exit 2 ;; esac
done
[ -x "$root/bin/bt" ] || "$root/scripts/setup.sh"
if [ -z "${BT_DATA:-}" ]; then
  BT_DATA=$root/data
  if ! ls "$BT_DATA"/*.bars >/dev/null 2>&1; then
    BT_DATA=$root/testdata
    case " $* " in *" --data "*) ;; *) echo "Nothing imported yet, so this uses the sample in testdata/." >&2 ;; esac
  fi
  export BT_DATA
fi
# Name the files after the strategy and the options, so that variations sit side by side.
name=$(basename "$1" .json)
for a in "${@:2}"; do
  case "$a" in
    --*) name="$name-${a#--}" ;;
    '*') name="$name-all" ;;
    */*) name="$name-$(basename "$a")" ;;
    *) name="$name-$a" ;;
  esac
done
name=$(printf %s "$name" | LC_ALL=C tr -c 'A-Za-z0-9._=-' _)
# File names have a length limit, so a long one ends in a checksum instead.
[ ${#name} -le 150 ] || name="${name:0:130}-$(printf %s "$name" | cksum | cut -d ' ' -f 1)"
mkdir -p "$root/results"
save=$root/results/$name
if [ -e "$save.result.json" ] && [ "$(head -c 10 "$save.result.json")" != '{"engine":' ]; then
  echo "error: $save.result.json is not a saved result, so it was left alone; move or rename it" >&2
  exit 2
fi

"$root/bin/bt" run "$@"
"$root/bin/bt" run "$@" --json --out "$save.result.json"
"$root/bin/bt" report "$save.result.json" --out "$save.html"
echo
echo "Saved $save.result.json"
echo "Open  $save.html in a browser for charts and every trade"
