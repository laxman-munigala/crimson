# Benchmarks

Crimson, [vectorbt](https://github.com/polakowo/vectorbt) and [backtesting.py](https://github.com/kernc/backtesting.py) did the same
work on the same prices: an EMA cross strategy on 142,407 one-minute bars of QQQ, first once and then with 1,000 pairs of averages.

![Time, memory and size of Crimson, vectorbt and backtesting.py](images/benchmark.svg)

**1,000 pairs of averages**

| Tool | Whole command | Only the backtests | Most memory | Best pair ends with |
|---|---|---|---|---|
| Crimson | 0.17 s | 0.17 s | 186 MB | $119,310.69 |
| Crimson on one core | 1.05 s | 1.05 s | 161 MB | $119,310.69 |
| vectorbt | 38.8 s | 34.2 s | 1,426 MB | $119,310.69 |
| backtesting.py | 79.8 s | 79.2 s | 2,641 MB | $119,251.20 |

**One backtest, EMA 10 and 60**

| Tool | Whole command | Only the backtest | Most memory | Ends with |
|---|---|---|---|---|
| Crimson | 0.04 s | 0.04 s | 67 MB | $71,690.74 |
| vectorbt | 4.4 s | 0.19 s | 464 MB | $71,690.74 |
| backtesting.py | 1.1 s | 0.53 s | 167 MB | $71,690.74 |

**Size on disk, to run**

| Tool | Size | Made of |
|---|---|---|
| Crimson | 1.2 MB | One program, which needs only the system's C library |
| vectorbt | 628 MB | 68 Python packages, and Python itself |
| backtesting.py | 155 MB | 14 Python packages, and Python itself |

Building Crimson takes more: `clang`, and the Blood compiler that `scripts/setup.sh` installs.

## Where and how

- **Machine:** a laptop with an Intel Core Ultra 9 185H (16 cores, 22 threads) and 30 GB of memory, plugged in and idle, with Ubuntu 26.04.
- **Versions:** Crimson 0.1.0 built with Blood 0.0.26, vectorbt 1.2.3, backtesting.py 0.6.6, Python 3.14.4. Measured on 30 December 2026.
- **Whole command** is from start to finish, with starting up, loading the prices and printing. The README and the chart use it.
- **Only the backtests** leaves out imports, the first compile and loading for the Python tools. For Crimson it is still everything.
- **Runs:** the best of three, each in a new process. The two Python sweeps ran once.
- **Memory** is the most in use at once by all of a tool's processes. A MB is 1,048,576 bytes there, and 1,000,000 bytes for sizes.
- **Sizes** count each tool and the packages it depends on. They leave out Python, compiled `.pyc` files and TA-Lib.

## What to keep in mind

- **It is one strategy.** Only an EMA cross was timed. Other strategies will give other ratios.
- **Cores matter.** Crimson uses all of them, and so does backtesting.py in the sweep. vectorbt uses one. On one core, Crimson was 37 times as
  fast as vectorbt.
- **vectorbt trades memory for time.** It ran 50 pairs at a time to limit its memory. Other batch sizes change both figures.
- **vectorbt's single backtest is mostly starting up**, so that row says little about its engine.
- **The Python tools do more.** They have plotting, notebooks and many features Crimson lacks.
- **backtesting.py ends with a different amount when a trade is still open at the end of the data.** Crimson sells it at the last close, and
  backtesting.py at the last bar's open. That made its best pair above $59 lower. On the sample prices it ends about $101 higher in the
  single backtest and $109 higher in the best pair. All the other trades match. [Other differences](validation.md#where-the-tools-differ) are listed too.

## Run it yourself

```bash
scripts/validate.sh                                                  # once, for the packages
.venv/bin/python validation/benchmark.py                             # the sample prices
.venv/bin/python validation/benchmark.py --data data --ticker QQQ    # yours
```

It takes a few minutes on a year and a half of 1-minute bars. The figures above are saved in [benchmark.json](benchmark.json), and
`docs/images/make.py` draws the chart from that file.
