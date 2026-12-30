"""Every reported figure worked out again from the trades and daily equity in the same result."""

import datetime as dt

import numpy as np
import pandas as pd
import pytest

from common import backtest, columns

STRATEGY = {
    "timeframe": "1d", "costs": {"slippage_percent": 0.05, "commission_per_fill": 1},
    "indicators": {"rsi": {"type": "rsi", "period": 5}}, "entry": "rsi < 35", "exit": "rsi > 60",
}


def longest(flags):
    best = run = 0
    for f in flags:
        run = run + 1 if f else 0
        best = max(best, run)
    return best


@pytest.mark.parametrize("ticker,tf,year", [("SPY", "1d", 252), ("NVDA", "1d", 365), ("TSLA", "5m", 252)])
def test_every_metric(ticker, tf, year):
    s = {**STRATEGY, "tickers": [ticker], "timeframe": tf, "trading_days_per_year": year}
    r = backtest(s)["results"][0]
    bars = columns(s)
    t = pd.DataFrame(r["trades"])
    days = pd.to_datetime([d for d, _ in r["daily_equity"]])
    e = np.array([x for _, x in r["daily_equity"]])
    start = 100_000.0
    path = np.r_[start, e]
    ret = path[1:] / path[:-1] - 1
    years = (bars.close_ms.iloc[-1] - bars.open_ms.iloc[0]) / 86400e3 / 365.25
    cagr = ((e[-1] / start) ** (1 / years) - 1) * 100
    win, loss = t.pnl[t.pnl > 0], -t.pnl[t.pnl < 0]
    peak = np.maximum.accumulate(path)[1:]
    under, since = 0, days[0]
    for d, x, p in zip(days, e, peak):
        if x >= p:
            since = d
        under = max(under, (d - since).days)
    want = {
        "start_equity": start, "end_equity": start + t.pnl.sum(), "net_profit": t.pnl.sum(),
        "total_return_percent": (e[-1] / start - 1) * 100, "cagr_percent": cagr,
        "buy_hold_return_percent": (bars.close.iloc[-1] / bars.open.iloc[0] - 1) * 100,
        "max_drawdown_days": under, "volatility_percent": ret.std(ddof=1) * year**0.5 * 100,
        "time_in_market_percent": t.bars.sum() / len(bars) * 100,
        "sharpe": ret.mean() / ret.std(ddof=1) * year**0.5,
        "sortino": ret.mean() / np.sqrt((np.minimum(ret, 0) ** 2).mean()) * year**0.5,
        "calmar": cagr / r["metrics"]["max_drawdown_percent"],
        "trades": len(t), "win_rate_percent": len(win) / len(t) * 100, "win_loss_ratio": win.mean() / loss.mean(),
        "profit_factor": win.sum() / loss.sum(), "expectancy": t.pnl.mean(), "average_win": win.mean(),
        "average_loss": loss.mean(), "best_trade": t.pnl.max(), "worst_trade": t.pnl.min(),
        "longest_losing_streak": longest(t.pnl < 0), "average_bars_held": t.bars.mean(),
        "total_fees": 2 * len(t), "skipped_entries": 0,
    }
    if tf == "1d":  # on shorter bars the drawdown is also measured inside the day
        want["max_drawdown_percent"] = (1 - e / peak).max() * 100
    got = r["metrics"]
    assert set(got) - set(want) <= {"max_drawdown_percent"}
    for name, x in want.items():
        assert got[name] == pytest.approx(x, rel=1e-9, abs=1e-9), name


def test_combined_adds_up_the_tickers():
    r = backtest({**STRATEGY, "tickers": ["SPY", "NVDA", "TSLA"]})
    parts = [pd.Series(dict(x["daily_equity"])) for x in r["results"]]
    total = pd.concat(parts, axis=1).sort_index().ffill().fillna(100_000).sum(axis=1)
    np.testing.assert_allclose([x for _, x in r["combined"]["daily_equity"]], total, rtol=1e-12)
    c = r["combined"]["metrics"]
    assert c["net_profit"] == pytest.approx(sum(x["metrics"]["net_profit"] for x in r["results"]))
    assert c["trades"] == sum(x["metrics"]["trades"] for x in r["results"])
    assert c["longest_losing_streak"] is None


def test_a_strategy_without_trades_has_unknown_ratios():
    r = backtest({"tickers": ["SPY"], "timeframe": "1d", "entry": "close < 0"})["results"][0]
    m = r["metrics"]
    assert m["trades"] == 0 and m["net_profit"] == 0
    assert m["sharpe"] is None and m["win_rate_percent"] is None and m["profit_factor"] is None


def test_dates_limit_trading_but_not_warm_up():
    s = {"tickers": ["SPY"], "timeframe": "1d", "indicators": {"ma": {"type": "sma", "period": 200}},
         "entry": "close > ma", "exit": "close < ma", "from": "2026-01-02", "to": "2026-06-30"}
    r = backtest(s)["results"][0]
    assert r["data"]["first_day"] == "2026-01-02" and r["data"]["last_day"] == "2026-06-30"
    assert dt.date.fromisoformat(r["trades"][0]["entry_time"][:10]) < dt.date(2026, 1, 10)
