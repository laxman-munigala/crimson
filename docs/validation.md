# Checking the engine

You only need this if you change the engine or its indicators. It checks that Crimson's own numbers are right, by working them out again with other tools. It says nothing about
whether a strategy is good. It needs Python 3.12 or newer and takes about a minute.

```bash
scripts/validate.sh
```

This runs the engine's own tests, then compares Crimson with other libraries on the sample data. `BT_TEST_DATA=data
scripts/validate.sh` does the same on your own import, which needs SPY, NVDA and TSLA for the same dates.

| What | Compared with | Agreement |
|---|---|---|
| Moving averages, MACD, RSI, stochastic, ROC, ATR, Bollinger Bands, highest, lowest | TA-Lib 0.8.4 | 1 part in 10⁸ |
| ADR, VWAP, relative volume, opening range, previous day | The same formula in pandas | 1 part in 10⁸ |
| 1-minute to weekly bars, half days, sessions | DuckDB and pandas grouping | Prices exact |
| Every trade: times, prices, shares, profit | backtesting.py 0.6.6, using TA-Lib indicators | 1 part in 10⁷ |
| Final equity of 117 combinations with costs | vectorbt 1.2.3 | 1 part in 10⁶ |
| Daily equity, Sharpe, Sortino, volatility, drawdown | vectorbt 1.2.3 | 1 part in 10⁶ |
| Every metric | Formulas in Python, from the trades and equity | 1 part in 10⁹ |
| Importing CSV, Parquet, DuckDB, other time zones and 24-hour markets | The bars that went in | Exact |

The trade tests cover long, short, reversals, stops and targets. On the full data they matched over 12,000 trades on
1-minute SPY bars.

## The examples

`validation/test_examples.py` writes each strategy in `examples/` again in Python and compares it with the shipped file,
unchanged. The Python side builds its own bars and indicators from the data files. Every trade must have the same time, side
and number of shares, and final equity must agree to 1 part in 10⁹.

| Example | Tool | Sample data | Full data |
|---|---|---|---|
| 01 EMA cross | backtesting.py | SPY, 4 trades | the same |
| 02 VWAP and hourly trend | backtesting.py | NVDA, 12 trades | NVDA, 28 trades |
| 03 RSI pullback | backtesting.py | SPY, NVDA and TSLA, 52 trades | the same |
| 04 Opening range | backtesting.py | TSLA, 6 trades | TSLA, 213 trades |
| 05 EMA sweep | vectorbt | 90 combinations, before and after the test date | the same |
| 06 Blood strategy | backtesting.py | SPY, 32 trades | the same |
| 07 EMA sweep, 1-minute | vectorbt | SPY, 1,000 combinations | SPY, 1,000 combinations |

For the two sweeps, final equity and the number of trades are compared for every combination, not each trade. backtesting.py
has no slippage setting for exits, so slippage is charged there as a commission of the same amount.

## Compare a sweep yourself

`validation/vectorbt_sweep.py` runs the sweep of an EMA cross strategy in vectorbt and prints the same table as `bin/bt sweep`. It
never runs Crimson: it groups the imported prices with pandas and gets the averages from TA-Lib. It is much slower, about a minute for
the 1,000 pairs of example 07 on a year and a half of 1-minute bars.

```bash
scripts/validate.sh               # once, to install the Python packages
bin/bt sweep examples/07-ema-sweep-1m.json --data data --ticker AMD
.venv/bin/python validation/vectorbt_sweep.py examples/07-ema-sweep-1m.json --data data --ticker AMD
```

With all 1,000 pairs shown, both tables were identical on the full 1-minute bars of AMD, QQQ and TSLA, and on 5-minute TSLA bars.

It takes `--data`, `--ticker`, `--timeframe`, `--from` and `--to`, tests one ticker at a time, and refuses strategies that are not a
plain cross of two EMAs. It sets vectorbt up to follow Crimson's rules, which are not vectorbt's defaults:

- Signals fill at the next bar's open, with the file's costs and whole shares.
- A trade still open at the end is sold at the last close. vectorbt would leave it open.
- Sharpe uses daily returns and 252 days a year. vectorbt's own default uses the return of every bar and 365 days, so
  `pf.sharpe_ratio()` gives another number.

## Less tested

- Trailing stops only have the engine's own tests. No other tool was compared.
- `max_bars` is set in example 03, but none of its trades there lasted long enough to use it.
- The full-data comparisons used SPY, NVDA and TSLA, plus one sweep on QQQ.

## Where the tools differ

The tests account for these differences instead of hiding them:

- **A bar opens beyond the target, then reaches the stop.** Crimson exits at the open, because that came first. backtesting.py
  takes the stop. This was 1 trade in 2,344 on 5-minute NVDA bars.
- **The price opens beyond the stop or target of a new trade.** Crimson skips the entry and counts it. backtesting.py enters and
  exits in the same bar.
- **A trade is open when the data ends.** Crimson closes it at the last close and charges costs. backtesting.py uses the last
  open, and vectorbt leaves it open.

## No looking ahead

- Values from a longer timeframe go through one function, which only uses bars that have closed. It is tested directly.
- One test changes all prices after a point and checks that no earlier indicator value moves.

## Speed, memory and size

[benchmarks.md](benchmarks.md) has the figures and how they are measured.
