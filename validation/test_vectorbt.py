"""Equity and sweeps against vectorbt, with costs, fractional shares and all cash in each trade."""

import subprocess
import sys

import numpy as np
import pandas as pd
import pytest
import talib
import vectorbt as vbt

from common import DATA, ROOT, backtest, columns, run_bt


def crosses(fast, slow):
    above = fast > slow
    known = ~np.isnan(np.r_[np.nan, slow[:-1]]) & ~np.isnan(slow)
    was_below = np.r_[False, fast[:-1] <= slow[:-1]]
    was_above = np.r_[False, fast[:-1] >= slow[:-1]]
    return above & was_below & known, (fast < slow) & was_above & known


def reference(df, entries, exits):
    late = lambda x: np.vstack([np.zeros((1, x.shape[1]), bool), x[:-1]])  # signals fill one bar later
    c, o = df.close.to_numpy()[:, None], df.open.to_numpy()[:, None]
    return vbt.Portfolio.from_signals(
        pd.DataFrame(np.repeat(c, entries.shape[1], 1)), late(entries), late(exits), price=np.repeat(o, entries.shape[1], 1),
        size=np.inf, fees=0.0005, slippage=0.0002, init_cash=100_000, freq="1D",
    )


STRATEGY = {
    "timeframe": "1d", "capital": 100000, "params": {"f": 5, "s": 20},
    "size": {"percent_equity": 100, "whole_shares": False},
    "costs": {"slippage_percent": 0.02, "commission_percent": 0.05},
    "indicators": {"f": {"type": "ema", "period": "$f"}, "s": {"type": "ema", "period": "$s"}},
    "entry": "f crosses_above s", "exit": "f crosses_below s",
    "sweep": {"params": {"f": {"from": 3, "to": 15}, "s": {"from": 20, "to": 60, "step": 5}}, "top": 1000, "min_trades": 0},
}


@pytest.mark.parametrize("ticker,tf", [("SPY", "1d"), ("NVDA", "1d"), ("TSLA", "5m")])
def test_sweep_and_daily_equity(ticker, tf):
    strategy = {**STRATEGY, "tickers": [ticker], "timeframe": tf}
    df = columns(strategy)
    close = df.close.to_numpy(float)
    rows = backtest(strategy, "sweep")["rows"]
    assert len(rows) == 13 * 9
    signals = [crosses(talib.EMA(close, int(r["params"]["f"])), talib.EMA(close, int(r["params"]["s"]))) for r in rows]
    entries = np.column_stack([s[0] for s in signals])
    pf = reference(df, entries, np.column_stack([s[1] for s in signals]))
    ours = np.array([r["metrics"]["end_equity"] for r in rows])
    # bt sells whatever is left at the last close and pays costs, so take vectorbt's open trades out the same way.
    left = pf.assets().iloc[-1].to_numpy()
    theirs = pf.cash().iloc[-1].to_numpy() + left * close[-1] * (1 - 0.0002) * (1 - 0.0005)
    np.testing.assert_allclose(ours, theirs, rtol=1e-6)
    assert np.array_equal([r["metrics"]["trades"] for r in rows], pf.trades.count().to_numpy())

    if tf == "1d":
        one = backtest({**strategy, "params": {k: int(v) for k, v in rows[0]["params"].items()}})["results"][0]
        equity = np.array([x[1] for x in one["daily_equity"]])
        np.testing.assert_allclose(equity[:-1], pf.value().iloc[:-1, 0], rtol=1e-6)
        # vectorbt's own ratios on the same daily equity, with a 252-day year.
        returns = pd.Series(np.diff(np.r_[100_000, equity]) / np.r_[100_000, equity[:-1]])
        acc = returns.vbt.returns(freq="1D", year_freq="252D")
        m = one["metrics"]
        assert m["sharpe"] == pytest.approx(acc.sharpe_ratio(), rel=1e-6)
        assert m["sortino"] == pytest.approx(acc.sortino_ratio(), rel=1e-6)
        assert m["volatility_percent"] == pytest.approx(acc.annualized_volatility() * 100, rel=1e-6)
        assert m["max_drawdown_percent"] == pytest.approx(-pd.Series(np.r_[100_000, equity]).vbt.to_returns().vbt.returns().max_drawdown() * 100, rel=1e-6)


@pytest.mark.parametrize("example,args", [
    ("07-ema-sweep-1m.json", ["--ticker", "SPY"]),
    ("07-ema-sweep-1m.json", ["--ticker", "NVDA", "--timeframe", "5m", "--from", "2026-11-05"]),
    ("05-ema-sweep-daily.json", ["--ticker", "TSLA"]),
])
def test_vectorbt_sweep_prints_the_same_table(example, args):
    path = str(ROOT / "examples" / example)
    done = subprocess.run([sys.executable, str(ROOT / "validation" / "vectorbt_sweep.py"), path, "--data", str(DATA), *args],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert done.stdout == run_bt("sweep", path, *args)


@pytest.mark.parametrize("example,reason", [
    ("01-ema-cross-daily.json", 'no "sweep" section'), ("02-vwap-trend-5m.json", "only handles sweeps of two EMAs"),
    ("05-ema-sweep-daily.json", "one ticker at a time"),
])
def test_vectorbt_sweep_refuses_what_it_cannot_do(example, reason):
    done = subprocess.run([sys.executable, str(ROOT / "validation" / "vectorbt_sweep.py"), str(ROOT / "examples" / example),
                           "--data", str(DATA)], capture_output=True, text=True)
    assert done.returncode == 1 and reason in done.stderr and "Traceback" not in done.stderr
