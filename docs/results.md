# Results in JSON

## bt run --json

```
{
  "engine": {"name": "bt", "version": "0.1.0"},
  "strategy": { the strategy file, unchanged },
  "timeframe": "1d",
  "params": {"fast": 20, "slow": 50},
  "results": [
    {
      "ticker": "SPY",
      "data": {"hash": "b27d6b22f0ce1afa", "bars": 868, "first_day": "2023-07-12", "last_day": "2026-12-24"},
      "warnings": [],
      "metrics": {"net_profit": 45825.84, "sharpe": 1.08, ...},
      "trades": [
        {"side": "long", "entry_time": "2023-11-16T09:30", "entry_price": 449.26, "exit_time": "2024-08-09T09:30",
         "exit_price": 529.76, "shares": 222, "fees": 0, "pnl": 17869.25, "return_percent": 17.92, "bars": 182,
         "exit_reason": "signal"}
      ],
      "daily_equity": [["2023-07-12", 100000], ...]
    }
  ],
  "combined": {"metrics": {...}, "daily_equity": [...]}
}
```

- `engine.name` is the command, `bt`.
- `params` holds the values used, after any `--param`. `--ticker`, `--from` and `--to` change `results`, not `strategy`.
- `timeframe` is the one used, after any `--timeframe`. `strategy` is the file as written.
- `data.hash` names the exact data. The same strategy, data and version always give the same output, byte for byte.
- `warnings` points at likely mistakes, such as an indicator that never had enough bars.
- Times are market time. A trade closed at the end of a bar has the time that bar closed.
- `exit_reason` is `signal`, `stop`, `target`, `session_end`, `max_bars` or `end_of_data`.
- `combined` is only there with two or more tickers. See [metrics.md](metrics.md) for every metric.
- `--summary` leaves out `trades` and `daily_equity`.

## bt sweep --json

```
{
  "engine": {...}, "strategy": {...}, "timeframe": "1d", "tickers": ["SPY"], "rank_by": "sharpe",
  "combinations": 100, "filtered_out": 10, "too_few_trades": 38,
  "rows": [{"params": {"fast": 25, "slow": 60}, "metrics": {...}, "test_metrics": {...}}, ...]
}
```

Rows are best first. `from` and `to` are there when the dates were limited. `filtered_out` were removed by `where`, and `too_few_trades` by `min_trades`. `test_metrics` covers
the days from `test_from` on, and is only there when it is set.

## bt data --json

`{"files": [{"ticker", "interval", "bars", "first_day", "last_day", "problem_bars", "hash"}]}`

## Errors

With `--json`, a mistake is one object on standard output, and the exit code is 1 or 2:

```
{"error": {"field": "entry", "message": "unknown name `trnd`; available: open, high, low, close, volume, minute, weekday, trend"}}
```
