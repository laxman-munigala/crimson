# Metrics

`E` is equity at each day's last close, starting from the capital. `r` is the day's change in `E`, such as 0.01. `Y` is
`trading_days_per_year`. Dollar figures include costs. A figure that can't be worked out, such as a win rate without
trades, is `null` in JSON and `-` in tables.

| Name | Meaning |
|---|---|
| `start_equity`, `end_equity` | Capital at the start and at the last close |
| `net_profit` | End minus start |
| `total_return_percent` | End / start - 1 |
| `cagr_percent` | Growth per year: (end / start) ^ (1 / years) - 1, with years of 365.25 days. Misleading over a few weeks |
| `buy_hold_return_percent` | Last close / first open - 1, without costs |
| `max_drawdown_percent` | Largest fall from a peak in equity, measured at every bar's close |
| `max_drawdown_days` | Most calendar days spent below an earlier peak, using each day's last close |
| `volatility_percent` | Standard deviation of `r` (n - 1) x √Y |
| `time_in_market_percent` | Share of bars with an open position |
| `sharpe` | Mean of `r` / standard deviation of `r` (n - 1) x √Y. The risk-free rate is taken as 0 |
| `sortino` | Mean of `r` / √(mean of min(`r`, 0)²) x √Y |
| `calmar` | `cagr_percent` / `max_drawdown_percent` |
| `trades` | Closed trades |
| `win_rate_percent` | Trades with a profit / all trades |
| `win_loss_ratio` | `average_win` / `average_loss` |
| `profit_factor` | Total won / total lost |
| `expectancy` | Average profit per trade, in dollars |
| `average_win`, `average_loss` | Average dollars per winning and losing trade, both positive |
| `best_trade`, `worst_trade` | Largest and smallest profit |
| `longest_losing_streak` | Most losing trades in a row |
| `average_bars_held` | Bars per trade. A bar whose open closed the trade on a signal or on `max_bars` isn't counted |
| `total_fees` | Commissions paid. Slippage is in the prices instead |
| `skipped_entries` | Entries not taken because the size came to zero shares, or the stop or target was missing or on the wrong side |

Other tools use other formulas, so their ratios can differ on the same trades. backtesting.py works out Sharpe from a
geometric mean, and vectorbt uses 365 days a year unless told otherwise.

## Several tickers

The combined figures add up the separate accounts day by day. A ticker that hasn't started, or has ended, counts at its
current equity. The combined drawdown is measured at each day's last close, buy and hold puts the same money in every
ticker, and the losing streak is `null` because trades overlap.
