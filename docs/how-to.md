# How to use Crimson

Run `scripts/setup.sh` once. It builds `bin/bt`, the command of Crimson. For a single backtest with a saved report, `scripts/backtest.sh
my-strategy.json` is the shortest way. This page is about `bin/bt` itself. These commands look for data in the folder `data`; add
`--data testdata` to use the sample, or set the environment variable `BT_DATA`.

## Commands

| Command | What it does |
|---|---|
| `bt run <strategy.json>` | Run a strategy and show its results |
| `bt sweep <strategy.json>` | Try many parameter values and rank them |
| `bt check <strategy.json>` | Check a strategy file without running it or reading data |
| `bt report <result.json>` | Turn a saved `run --json` result into an HTML page |
| `bt columns <strategy.json>` | Print bars, indicators and signals as CSV |
| `bt data` | List the imported tickers, their dates and problem bars |
| `bt schema` | Print the JSON Schema for strategy files |

| Option | What it does |
|---|---|
| `--data <folder>` | Folder of imported bars. Default: `$BT_DATA`, or `data` |
| `--ticker <T>` | Use this ticker instead of the file's. Repeat for more, or use `'*'` for all |
| `--from <date>`, `--to <date>` | First and last day to trade, instead of the file's |
| `--timeframe <tf>` | Bars of this size, such as `5m`, `1h` or `1d`, instead of the file's |
| `--param <name=value>` | Change one of the file's `params`. Repeat for more |
| `--json` | Print JSON instead of tables |
| `--summary` | Leave trades and daily equity out of the JSON |
| `--out <file>` | Write to a file instead of the screen |

Use `-` as the strategy file to read it from standard input. The exit code is 0 when it worked, 1 when a file could not
be read or written, and 2 for a mistake in the input.

## Test one idea on many tickers

```bash
bin/bt run examples/01-ema-cross-daily.json --ticker NVDA --ticker TSLA
bin/bt run examples/01-ema-cross-daily.json --ticker '*'
```

Each ticker starts with its own `capital`. The `ALL` row adds the accounts up.

## Try other settings without editing the file

Give a number a name under `params`, use it as `"$name"`, and change it from the command line:

```bash
bin/bt run examples/01-ema-cross-daily.json --param fast=10 --param slow=100
```

`--timeframe` does the same for the bar size, in a run or a sweep. Bigger bars are built from the intraday bars you imported, so
nothing needs importing again. Bars can't be smaller than the ones you imported.

```bash
bin/bt run examples/07-ema-sweep-1m.json --data testdata --timeframe 5m
bin/bt sweep examples/07-ema-sweep-1m.json --data testdata --timeframe 5m
```

Periods and `max_bars` count bars, so they keep their numbers and cover more time: an EMA of 10 is 10 minutes on `1m` and 50
minutes on `5m`. An indicator with its own `timeframe` keeps it.

## Find good settings with a sweep

Add a `sweep` section, as in `examples/05-ema-sweep-daily.json`:

```bash
bin/bt sweep examples/05-ema-sweep-daily.json --data testdata
```

A sweep picks the settings that fit the past best, and part of that is luck. Set `test_from` to rank on the days before
a date and see how each choice did afterwards. In that example the best pairs made about 110% before 2026 and lost money
in 2026.

## Make a report

```bash
bin/bt run examples/03-rsi-pullback-daily.json --data testdata --json --out result.json
bin/bt report result.json --out report.html
```

The page shows the metrics, equity, drawdown, monthly returns and trades. It is one file and needs no internet.

## See why a trade happened

`bt columns` prints what the strategy saw on every bar. The four signal columns hold 1 where a rule was true. An order
from a signal fills at the open of the next row.

```bash
bin/bt columns examples/02-vwap-trend-5m.json --data testdata > columns.csv
```

## Get help while writing a file

Start the file with `"$schema": "path/to/docs/strategy.schema.json"`. Editors such as VS Code then complete field names
and mark mistakes as you type.
