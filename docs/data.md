# Your own data

`scripts/import.sh` reads your prices and writes them to `data/` in the format Crimson uses. The [guide](guide.md#why-there-is-an-import-step)
says why this step exists. Your files are only read, never changed. The script needs Python 3.12 or newer, and sets up its packages the
first time.

```bash
scripts/import.sh prices/                                   # every CSV or Parquet file in a folder
scripts/import.sh NVDA.csv TSLA.csv                         # some files
scripts/import.sh prices.db                                 # a DuckDB database
scripts/import.sh prices/ --tickers NVDA,TSLA --from 2024-01-01 --to 2026-12-31
```

## What it works out for you

- **Tickers** come from a `ticker` or `symbol` column. Without one, the file name is the ticker: `NVDA.csv` holds NVDA.
- **Daily or intraday** comes from the usual time between bars. A folder may hold both.
- **Tables in a database:** it uses the daily table and the one with the shortest intraday bars, and says which.
- **Daily bars** are built from intraday bars when you have no daily ones.

Importing adds to what is in `data/`. Importing the same ticker and kind of bar again replaces it, so include all the dates
you want each time. Daily bars you imported are never replaced by ones built from intraday bars.

## What the source needs

One row per bar. Column names can be in any case.

| Column | Recognized names |
|---|---|
| time | `time`, `datetime`, `timestamp`, `date`, `ts`, `window_start`, `t`, or `date` and `time` in two columns |
| open, high, low, close | the word, or its first letter |
| volume | `volume`, `vol`, `v` |
| ticker | `ticker`, `symbol`, or the file name |

- **Times** can be a timestamp with a zone, or a number of seconds, milliseconds, microseconds or nanoseconds since 1970.
  A timestamp without a zone is taken as market time.
- **Bar length** can be 1 to 390 minutes, or daily. A strategy can use any multiple of the intraday length.
- **Prices** should be adjusted for splits. Crimson has no split or dividend data of its own.
- **Tickers** may use letters, digits, `-` and `_`. `BRK.B` is stored as `BRK-B`, and `BTC/USD` as `BTC-USD`.

## When the automatic choice is wrong

| Problem | Add |
|---|---|
| A column has another name | `--columns time=when,close=last` |
| Neither a column nor the file name gives the ticker | `--ticker NVDA` |
| The time is when the bar **closed**, not opened | `--stamped-at close` |
| Times without a zone are not market time | `--data-time-zone UTC` |
| The wrong tables were used | `--tables minute_bars,daily_bars` |

Check whether your source stamps the open or the close of a bar. Crimson can't tell, and a wrong setting shifts every signal by one
bar.

## Market hours

The default is US stocks: 09:30 to 16:00 in New York, with the early closes in `importer/us_early_closes.csv`. Use
`--market crypto` for markets that never close, which sets UTC days of 24 hours. For any other market, set `--time-zone` and `--session`, and list its short days with `--early-closes` in a CSV with the columns
`date,close`. The session must open and close on the same day.

A strategy's `"session": "extended"` means 04:00 to 20:00, which suits US stocks. For other markets, use `"regular"` or
`"all"`. For markets open every day, set `"trading_days_per_year": 365` in the strategy.

## Problem bars

The importer checks every bar and lists each problem in `manifest.json`.

- Bars with a missing, zero, negative or infinite price are always left out.
- Bars whose open or close lies outside their high and low are left out too, unless you add `--bad-bars keep`.
- Two bars with the same ticker and time stop the import, since Crimson can't know which is right.

## File layout

You can also write the files yourself. `<TICKER>.intraday.bars` and `<TICKER>.daily.bars` share one layout, with every
number little-endian. The header is 32 bytes:

| Bytes | Type | Meaning |
|---|---|---|
| 0-7 | text | `BTBARS01` |
| 8-11 | u32 | Format version, 1 |
| 12-15 | u32 | Seconds per bar: a multiple of 60 up to 23400, or 86400 for daily |
| 16-23 | u64 | Number of bars, *n* |
| 24-31 | 8 bytes | First 8 bytes of the SHA-256 of everything after the header |

Then one block per column, each with *n* values, oldest bar first:

| Column | Type | Meaning |
|---|---|---|
| ts | i64 | When the bar opened, in UTC milliseconds. Must increase |
| open, high, low, close, volume | f64 | Five blocks, in this order |
| day | i32 | Market date as yyyymmdd |
| minute | i32 | Market time the bar opened, in minutes after midnight |
| session_open | i32 | Minute the regular session opened that day |
| session_close | i32 | Minute it closed that day |

For a daily bar, `ts` and `minute` are the session's open. Crimson refuses files that are cut short or out of order. It shows
the hash in results so you can tell which data was used, but doesn't check it against the contents.
