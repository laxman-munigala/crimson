# Guide: from your prices to a tested strategy

## Set up

First install what Crimson needs. The build uses `clang` 16 or newer, and importing your own data uses Python 3.12 or newer.

| System | Command |
|---|---|
| Ubuntu 24.04 or newer, or Windows with WSL | `sudo apt install clang curl python3-venv` |
| Apple silicon Mac, macOS 15 or newer | `xcode-select --install`, and Python from [python.org](https://www.python.org/downloads/) |

So far, setup has only been run on 64-bit Intel and AMD Linux. Then:

```bash
scripts/setup.sh
scripts/backtest.sh examples/01-ema-cross-daily.json
```

The first line installs the Blood compiler inside this folder and builds Crimson's command, `bin/bt`. The second runs an example on the sample data
that comes with the project, so you can try everything below before importing. The sample has SPY, NVDA and TSLA: daily bars
from July 2023 to December 2026, and 1-minute bars for November 2026.

## 1. Get your data

Crimson doesn't download prices. Get them from your broker or a data provider as CSV or Parquet, or use a DuckDB database you
already have. One row is one bar:

```
Date,Open,High,Low,Close,Volume
2026-01-05,151.20,153.10,150.80,152.75,48210000
```

Put the files in a folder, one per ticker (`NVDA.csv`) or together with a `ticker` column. Then point the import at it:

```bash
scripts/import.sh prices/              # a folder
scripts/import.sh prices.db            # or a DuckDB database
```

It works out the columns, tickers and bar length, and tells you what it chose. This step needs Python 3.12 or newer, with
`python3-venv` on Ubuntu.

**Choose tickers and dates** if you don't want everything:

```bash
scripts/import.sh prices/ --tickers NVDA,TSLA --from 2024-01-01 --to 2026-12-31
scripts/import.sh btc.csv --market crypto       # open all day, every day
bin/bt data                                     # list what you have
```

**Which bars to import:** 1-minute bars are the most flexible, because Crimson builds every longer timeframe from them. Daily bars
are enough for daily and weekly strategies. If you use long averages, start early: a 200-day average needs 200 days before its
first value.

If something isn't recognized, the message says what to add. [data.md](data.md) covers the rest.

### Why there is an import step

Every price source is different: other column names, time zones, bar lengths and file types.
Importing settles all of that once, so each backtest can start in milliseconds:

- It converts times to market time, so "the first 30 minutes" and "yesterday's high" mean the right bars.
- It finds missing prices, duplicates and impossible bars before they can distort a result.
- It stores the bars in a compact format that loads much faster than CSV.

You import once, then run as many backtests as you like. Import again only when you have new prices.

## 2. Build a strategy

A strategy is a JSON file that answers a few questions:

| Question | Field |
|---|---|
| What do I trade, and on which bars? | `tickers`, `timeframe` |
| What do I look at? | `indicators` |
| When do I buy and sell? | `entry`, `exit` |
| When do I give up, or take profit? | `stop`, `target` |
| How much do I trade, and what does it cost? | `size`, `costs` |

This one buys NVDA when a short dip ends during an uptrend. It shows the format and
is not a good strategy: it loses money on the sample data. Save it as `my-strategy.json`:

```json
{
  "name": "Dip in an uptrend",
  "tickers": ["NVDA"],
  "timeframe": "1d",
  "params": {"dip": 40},
  "indicators": {
    "rsi": {"type": "rsi", "period": 5},
    "trend": {"type": "sma", "period": 50},
    "atr": {"type": "atr", "period": 14}
  },
  "entry": {"all": ["close > trend", "rsi crosses_above $dip"]},
  "exit": "rsi > 75",
  "stop": {"distance": "2 * atr"},
  "size": {"percent_equity": 50}
}
```

- You name the indicators yourself and use those names in the rules. [indicators.md](indicators.md) lists all 18.
- `all` means every rule must be true. `any` means one is enough.
- `params` holds numbers you want to change from the command line.
- For a longer timeframe, add `"timeframe": "1w"` to an indicator.
- To trade both ways, use `long` and `short`. See [strategy.md](strategy.md).

The files in `examples/` are good starting points. They cover daily, intraday, long and short strategies.

## 3. Test it

```bash
scripts/backtest.sh my-strategy.json
```

This prints the result and saves it in `results/` as JSON and as an HTML report with charts and every trade. A mistake in the
file is reported with the field to fix. You can change the ticker, dates, timeframe and params without editing the file:

```bash
scripts/backtest.sh my-strategy.json --ticker TSLA
scripts/backtest.sh my-strategy.json --from 2026-01-01 --to 2026-06-30
scripts/backtest.sh my-strategy.json --timeframe 5m
scripts/backtest.sh my-strategy.json --param dip=30
```

Indicator lengths count bars, so on a longer timeframe the same numbers cover more time: an EMA of 10 is 10 minutes on `1m` and
50 minutes on `5m`. `bin/bt sweep` takes the same options.

`--timeframe 5m` needs 1-minute or 5-minute bars. If you only imported daily prices, use `1d` or `1w`.

Each variation gets its own files, such as `results/my-strategy-ticker-TSLA.html`, so you can compare them. Running the same
command again replaces its files.

**One backtest or a sweep?** They are two commands:

| Command | What it does |
|---|---|
| `scripts/backtest.sh file.json` | Runs **one** backtest per ticker, with the values in `params`. Shows every figure and saves a report |
| `bin/bt sweep file.json --data data` | Runs **many** backtests, one for each combination in the file's `sweep` section, and ranks the best |

`examples/07-ema-sweep-1m.json` works with both. A backtest uses its `params`, 10 and 60. A sweep tries 1,000 pairs. To get a
report for a pair the sweep found, pass it back:

```bash
bin/bt sweep examples/07-ema-sweep-1m.json --data testdata
scripts/backtest.sh examples/07-ema-sweep-1m.json --data testdata --param fast=45 --param slow=420
```

Start with these figures: `Total return %` against `Buy hold return %`, `Max drawdown %` for the worst fall, and `Trades`. A
result from a handful of trades says little.

## 4. Check that it holds up

A strategy that looks good on the prices you built it with may only fit those prices. Before you believe a result:

1. **Test it on days you haven't looked at.** Build with the earlier years, then run the rest once.

   ```bash
   scripts/backtest.sh my-strategy.json --to 2025-12-31       # build and adjust with these
   scripts/backtest.sh my-strategy.json --from 2026-01-01     # then check with these
   ```

2. **Try it on other tickers.** `--ticker '*'` runs every ticker you imported.
3. **Try nearby settings.** If 40 works and 38 doesn't, it was probably luck. A sweep tries many settings at once, ranks them
   on the earlier days, and shows how each one did afterwards:

   ```bash
   bin/bt sweep examples/05-ema-sweep-daily.json --data testdata
   ```

4. **Raise the costs.** Set `"costs": {"slippage_percent": 0.05}` and see if the profit survives.
5. **Read some trades** in the report, and check that they are the ones you meant.

## Limits

- Each ticker has its own capital. There is no shared cash or portfolio-level sizing yet.
- One position per ticker at a time, without adding to it or closing part of it.
- Dividends, borrowing costs for shorts and interest on cash are not modelled.
- Good results in a backtest do not mean a strategy will make money.
