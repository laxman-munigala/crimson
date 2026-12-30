# Indicators

Declare each one under `indicators`, with a name of your choice:

```
"indicators": {
  "trend": {"type": "ema", "period": 50, "timeframe": "1h"},
  "bands": {"type": "bbands", "period": 20, "width": 2}
}
```

Rules then use `trend`, `bands.upper` and so on. Numbers below are the defaults.

| Type | Meaning | Settings | Source | Outputs |
|---|---|---|---|---|
| `sma` | Simple moving average | `period` 20 | `close` |  |
| `ema` | Exponential moving average | `period` 20 | `close` |  |
| `macd` | MACD line, signal line and histogram | `fast` 12, `slow` 26, `signal` 9 | `close` | `line`, `signal`, `histogram` |
| `rsi` | Relative strength index, 0 to 100, Wilder smoothing | `period` 14 | `close` |  |
| `stochastic` | Slow stochastic, 0 to 100 | `period` 14, `smooth` 3, `d` 3 |  | `k`, `d` |
| `roc` | Rate of change over the period, in percent | `period` 10 | `close` |  |
| `atr` | Average true range in dollars, counting gaps from the previous close, Wilder smoothing | `period` 14 |  |  |
| `atr_percent` | ATR as a percentage of the close | `period` 14 |  |  |
| `adr` | Average daily range in dollars: mean of high - low over completed days | `period` 20 |  |  |
| `adr_percent` | Average daily range in percent: mean of (high / low - 1) x 100 over completed days | `period` 20 |  |  |
| `bbands` | Bollinger Bands around a simple moving average | `period` 20, `width` 2 | `close` | `upper`, `middle`, `lower` |
| `vwap` | Volume-weighted average price since the first bar of the day. Intraday only | none |  |  |
| `average_volume` | Simple average of volume | `period` 20 |  |  |
| `relative_volume` | Volume divided by the average volume of the bars before it | `period` 20 |  |  |
| `highest` | Highest value of the last bars, this bar included. Add "shift": 1 to leave this bar out | `period` 20 | `high` |  |
| `lowest` | Lowest value of the last bars, this bar included. Add "shift": 1 to leave this bar out | `period` 20 | `low` |  |
| `previous_day` | Prices of the previous trading day | none |  | `open`, `high`, `low`, `close` |
| `opening_range` | High and low of the first minutes of the regular session, once they are complete. Intraday only | `minutes` 30 |  | `high`, `low` |

## Options every indicator shares

- `timeframe` reads another bar length, such as `"1h"` on 5-minute bars. The default is the strategy's own, except for `adr`
  and `adr_percent`, which use daily bars. `opening_range` and `previous_day` don't have it.
- `source` picks the price for the indicators that show one above: `open`, `high`, `low`, `close`, `volume`, `hl2` (the
  middle of the bar) or `hlc3` (the average of high, low and close).
- `ticker` reads another ticker, such as `"VIX"`, instead of the one being traded.
- `shift` uses the value from that many of the indicator's own bars ago.

## Only completed bars

A value from a longer timeframe appears once its bar has closed. At 10:25, an hourly value on 5-minute bars still comes from
the previous hour. During the day, daily values come from the day before. The day's own bar counts from the last bar of the
session, whose close is also the day's close. `previous_day` always means the day before.

An indicator has no value until it has enough bars, and rules that use it are false until then.

## Formulas

Starting values and smoothing follow TA-Lib, so results match it and most charts.

- **EMA** starts from the simple average of its first `period` bars, then moves by 2 / (period + 1).
- **RSI** and **ATR** use Wilder's smoothing, which moves by 1 / period.
- **ADR** is the mean of high - low. **ADR percent** is the mean of (high / low - 1) x 100.
- **ATR** averages the true range: the largest of high - low, high - previous close and previous close - low.
- **Bollinger Bands** use the population standard deviation.
- **VWAP** weights (high + low + close) / 3 by volume and restarts each day at the first bar of the session you chose.
- **Highest** and **lowest** include the current bar, so for a breakout use `"shift": 1` and compare with `close`.
