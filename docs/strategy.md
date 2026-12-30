# Strategy files

A strategy is one JSON object. Unknown fields are errors, so a typo can't be ignored silently. The same rules are in
[strategy.schema.json](strategy.schema.json), except the ones that depend on your data or on other fields.

## Fields

| Field | Default | Meaning |
|---|---|---|
| `tickers` | required | Tickers to trade, such as `["SPY"]`. `["*"]` means every ticker that has volume |
| `timeframe` | required | Bar length: `1m` to `390m`, `1h` to `6h`, `1d` or `1w` |
| `entry`, `exit` | | Rules for buying and selling. `entry` is required unless you use `long`, `short` or `custom` |
| `long`, `short` | | One object per direction with `entry`, `exit`, `stop` and `target`. Use instead of the top-level `entry` and `exit` |
| `custom` | | A strategy written in Blood. See [custom-strategies.md](custom-strategies.md) |
| `indicators` | none | Indicators by the name your rules will use. See [indicators.md](indicators.md) |
| `params` | none | Named numbers. Use one as `"$name"` for any number, or `$name` inside a rule |
| `stop`, `target` | none | Where to take a loss or a profit. See below |
| `trailing_stop` | `false` | Move the stop along with the best price since entry, keeping its first distance |
| `max_bars` | 0 | Close after this many bars. 0 means no limit |
| `size` | 100% of equity | How much to trade. See below |
| `costs` | 0.01% slippage | Slippage and commissions. See below |
| `capital` | 100000 | Starting cash for each ticker |
| `session` | `regular` | Intraday bars to use: `regular`, `extended` (04:00-20:00) or `all` |
| `from`, `to` | all data | First and last day to trade, such as `"2026-01-31"`. Earlier bars still warm up indicators |
| `entry_window` | whole day | `{"from": "09:45", "to": "15:30"}`: only enter on bars that close in this window. Intraday only |
| `close_at_session_end` | `false` | Close every position at the last bar of the day. Intraday only |
| `trading_days_per_year` | 252 | Used for Sharpe, Sortino and volatility. Use 365 for crypto |
| `sweep` | none | Settings for `bt sweep`. `bt run` ignores it |
| `name`, `description`, `$schema` | | Text for people and editors |

## Rules

A rule compares two values: `"close > trend"`. Use `>`, `<`, `>=`, `<=`, `==`, `!=`, `crosses_above` or `crosses_below`.
Each side can use `+ - * /` and parentheses.

- **Names:** `open`, `high`, `low`, `close`, `volume`, `minute` (minutes after midnight when the bar opened), `weekday`
  (1 is Monday), and your indicators. An indicator with several outputs needs a dot: `bands.upper`.
- **Earlier bars:** `close[1]` is the close one bar back.
- **Crossing:** `a crosses_above b` is true on the bar where `a` is above `b` after being at or below it on the bar before.
- **Unknown values:** a comparison with a value that isn't known yet, such as a 200-day average on day 10, is false.
- **Combining:** use `{"all": [...]}` or `{"any": [...]}`, nested as you like.

```json
{
  "tickers": ["NVDA"],
  "timeframe": "15m",
  "params": {"dip": 30},
  "indicators": {
    "rsi": {"type": "rsi", "period": 14},
    "day_trend": {"type": "sma", "period": 50, "timeframe": "1d"},
    "atr": {"type": "atr"}
  },
  "entry": {"all": ["rsi crosses_above $dip", {"any": ["close > day_trend", "weekday == 1"]}]},
  "exit": "rsi > 70",
  "stop": {"distance": "2 * atr"},
  "target": {"r": 3}
}
```

## When orders fill

1. Rules are read when a bar closes. The order fills at the **open of the next bar**, moved against you by the slippage.
2. From the bar of the fill on, the stop and target are checked against each bar's high and low.
3. A stop fills at its price, or at the open if the bar opened beyond it. Slippage applies.
4. A target is a limit order. It fills at its price, or at the open if that is better. No slippage applies.
5. If one bar reaches both the stop and the target, the **stop** is taken, unless the bar already opened beyond the target.
6. A signal in the other direction closes the position and opens the opposite one at the same open.
7. Anything still open on the last bar is closed at its close.

`entry_window` only limits entries. Exits, and closing on an opposite signal, work at any time.

## Stop and target

Give exactly one of these. Prices come from the fill, and expressions are read on the signal bar.

| | Meaning | Example |
|---|---|---|
| `percent` | Percent from the fill price | `{"percent": 5}` |
| `distance` | Dollars from the fill price | `{"distance": "2 * atr"}` |
| `price` | An exact price | `{"price": "range.low"}` |
| `r` | Target only: a multiple of the distance to the stop | `{"r": 2}` |

If the price opens beyond the stop or target, or the level isn't known yet, the entry is skipped and counted in
`skipped_entries`.

## Size

Give one of the first four.

| Field | Default | Meaning |
|---|---|---|
| `percent_equity` | 100 | Percent of current equity, costs included |
| `dollars` | | A fixed amount |
| `shares` | | A fixed number of shares |
| `risk_percent` | | Lose this percent of equity if the stop is hit at its price. Needs a stop |
| `max_leverage` | 1 | The largest position, as a multiple of equity. Every kind of size is cut to this |
| `whole_shares` | `true` | Round down to whole shares |

## Costs

| Field | Default | Meaning |
|---|---|---|
| `slippage_percent` | 0.01 | Price moved against you on each fill, in percent |
| `commission_per_fill` | 0 | Dollars per order |
| `commission_per_share` | 0 | Dollars per share |
| `commission_percent` | 0 | Percent of the amount traded |

## Sweep

```json
{
  "params": {"fast": {"from": 5, "to": 50, "step": 5}, "slow": [100, 150, 200]},
  "where": ["$fast < $slow"],
  "rank_by": "sharpe",
  "top": 10,
  "min_trades": 20,
  "test_from": "2026-01-01"
}
```

| Field | Default | Meaning |
|---|---|---|
| `params` | required | Values to try: a list, or `from`, `to` and `step`. Each name must also be in the file's `params` |
| `where` | none | Skip combinations that break any of these |
| `rank_by` | `sharpe` | `net_profit`, `total_return_percent`, `cagr_percent`, `sharpe`, `sortino`, `calmar`, `profit_factor`, `win_rate_percent`, `expectancy` or `max_drawdown_percent` (lowest first) |
| `top` | 20 | How many results to return |
| `min_trades` | 1 | Leave out results with fewer trades |
| `test_from` | none | Rank on days before this date, and report each result from this date on separately |

With several tickers, each combination is ranked on the accounts added together. A sweep can try up to 1,000,000
combinations.
