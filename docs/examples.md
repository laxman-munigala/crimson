# Examples

Every example runs on the sample data: add `--data testdata`. They show how to use Crimson. They are not advice, and most of them
do worse than buying and holding.

| File | Shows |
|---|---|
| [01-ema-cross-daily](../examples/01-ema-cross-daily.json) | The smallest useful strategy: hold SPY while its 20-day average is above its 50-day average |
| [02-vwap-trend-5m](../examples/02-vwap-trend-5m.json) | Two timeframes: 5-minute VWAP crosses, only when the last completed hour is above its average. ATR stop, risk sizing, flat overnight |
| [03-rsi-pullback-daily](../examples/03-rsi-pullback-daily.json) | Every ticker at once: buy dips in uptrends where the average daily range is at least 2% |
| [04-opening-range-5m](../examples/04-opening-range-5m.json) | Long and short: trade the break of the first 30 minutes, with a target of twice the risk |
| [05-ema-sweep-daily](../examples/05-ema-sweep-daily.json) | A sweep over three tickers, ranked before 2026 and tested on 2026 |
| [06-custom-streak](../examples/06-custom-streak.json) | A strategy written in Blood |
| [07-ema-sweep-1m](../examples/07-ema-sweep-1m.json) | 1,000 combinations on 1-minute bars |

```bash
bin/bt run examples/04-opening-range-5m.json --data testdata
bin/bt sweep examples/05-ema-sweep-daily.json --data testdata
```

Results on the sample data:

| Example | Tickers | Return % | Hold % | Sharpe | Max drawdown % | Trades | Win rate % |
|---|---|---|---|---|---|---|---|
| 01 | SPY | 45.83 | 65.83 | 1.08 | 8.39 | 4 | 100.0 |
| 02 | NVDA | -1.78 | -22.25 | -5.16 | 1.80 | 12 | 8.3 |
| 03 | NVDA, SPY, TSLA | 27.91 | 112.61 | 0.73 | 13.24 | 52 | 69.2 |
| 04 | TSLA | -0.12 | 2.18 | -0.41 | 1.91 | 6 | 33.3 |
| 06 | SPY | -0.05 | 65.83 | 0.02 | 7.28 | 32 | 56.2 |

The hold column is what buying at the start would have made. The 5-minute examples only cover November 2026 here, which is
far too short to judge them. On 17 months of data, the opening-range example lost 5.0% over 213 trades.

The daily bars in the sample come from a source where 61 bars closed below their own low, one of them SPY's. The importer
left those bars out.
