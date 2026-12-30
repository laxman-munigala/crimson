<p><img src="docs/images/header.svg" alt="Crimson: backtest trading strategies on your own data, in milliseconds. Written in Blood." width="100%"></p>

**Crimson** is a backtesting framework written in **[Blood](https://github.com/anomalyco/blood)**. Its command is `bt`. Bring your own
prices and rules. It has one goal: show that Blood can beat the proven Python frameworks on speed, memory and size, with the same results.

**[See it at crimson.laxmanhub.com](https://crimson.laxmanhub.com/)**

> [!WARNING]
> **Experimental, and not financial advice.** Crimson is built with a pre-alpha language and may contain errors. Simulated results do
> not predict future ones. Check results yourself and use it at your own risk. Read the full [disclaimer](docs/disclaimer.md).

## Fast and small

<p><img src="docs/images/benchmark.svg" alt="Testing 1,000 settings: Crimson took 0.17 seconds and 186 MB, and is 1.2 MB on disk. vectorbt took 39 seconds and 1,426 MB, and is 628 MB. backtesting.py took 80 seconds and 2,641 MB, and is 155 MB." width="100%"></p>

- 🩸 **225 times as fast as vectorbt** and **463 times as fast as backtesting.py** at testing 1,000 settings.
- 🩸 **An eighth of vectorbt's memory**, and one **1.2 MB** program instead of 68 Python packages.
- 🩸 **Same answers.** Trades and returns are [checked against both](docs/validation.md).

Crimson uses every core and vectorbt uses one. On one core, Crimson is still 37 times as fast as vectorbt. This is one strategy on one
laptop: see [how it was measured](docs/benchmarks.md), or run it yourself.

## How it works

<p><img src="docs/images/flow.png" alt="Your prices are imported once and your rules are a JSON file. Crimson, written in Blood, turns them into one backtest, a sweep of many settings, or JSON for scripts and AI agents. Then you adjust and test again." width="100%"></p>

## Try it

On Ubuntu 24.04 or newer, install what it needs first. For a Mac, see the [guide](docs/guide.md#set-up). Sample prices are included.

```bash
sudo apt install clang curl python3-venv

scripts/setup.sh                                                  # install Blood here and build bin/bt
scripts/backtest.sh examples/01-ema-cross-daily.json              # one backtest, with an HTML report
bin/bt sweep examples/07-ema-sweep-1m.json --data testdata        # 1,000 backtests, ranked
```

## Use your own

A strategy is a small JSON file. Save this as `my-strategy.json`:

```json
{
  "tickers": ["NVDA"],
  "timeframe": "1d",
  "indicators": {
    "fast": {"type": "ema", "period": 20},
    "slow": {"type": "ema", "period": 50}
  },
  "entry": "fast crosses_above slow",
  "exit": "fast crosses_below slow",
  "stop": {"percent": 8}
}
```

```bash
scripts/import.sh prices/    # your CSV, Parquet or DuckDB prices (needs Python 3.12+)
scripts/backtest.sh my-strategy.json
```

The [guide](docs/guide.md) takes you through each step, and how to tell a good result from luck.

## Docs

| Start here | Reference | Under the hood |
|---|---|---|
| [Guide](docs/guide.md) | [Commands and options](docs/how-to.md) | [Benchmarks](docs/benchmarks.md) |
| [Examples](docs/examples.md) | [Strategy files](docs/strategy.md) | [How results are checked](docs/validation.md) |
| [Your own data](docs/data.md) | [Indicators](docs/indicators.md) | [Design](docs/design.md) |
| [For AI agents](AGENTS.md) | [Metrics](docs/metrics.md) and [results JSON](docs/results.md) | [Strategies in Blood](docs/custom-strategies.md) |

## License

[MIT](LICENSE): use, change and share Crimson as you like, and keep the copyright notice in copies.

The license doesn't cover the sample prices in `testdata/`. vectorbt, backtesting.py and the other Python tools are not part of
Crimson. The scripts install them separately, under their own licenses.
