"""Trades against backtesting.py, which gets its indicators from TA-Lib, not from bt."""

import warnings

import numpy as np
import pandas as pd
import pytest
import talib
from backtesting import Backtest, Strategy

from common import backtest, columns

warnings.filterwarnings("ignore", module="backtesting")
FREE = {"slippage_percent": 0}
CASH = 10_000_000


def prices(ticker, tf):
    """bt's bars, which test_resampling.py checks separately."""
    df = columns({"tickers": [ticker], "timeframe": tf, "entry": "close > 0"})
    df.index = pd.to_datetime(df.time)
    return df[["open", "high", "low", "close", "volume"]].rename(columns=str.capitalize)


def reference(df, strategy):
    return Backtest(df, strategy, cash=CASH, commission=0, trade_on_close=False, finalize_trades=True).run()


def compare(result, stats, df, least):
    ours, theirs = pd.DataFrame(result["results"][0]["trades"]), stats._trades.astype({"SL": float, "TP": float})
    # When price opens beyond the stop or target, bt skips the entry. backtesting.py enters and exits in
    # that same bar, at the open or, if the bar also reaches it, at the stop. Leave those trades out.
    long = theirs.Size > 0
    beyond = np.where(long, (theirs.EntryPrice <= theirs.SL) | (theirs.EntryPrice >= theirs.TP),
                      (theirs.EntryPrice >= theirs.SL) | (theirs.EntryPrice <= theirs.TP))
    odd = theirs[beyond]
    assert (odd.EntryTime == odd.ExitTime).all()
    assert (np.isclose(odd.ExitPrice, odd.EntryPrice) | (odd.ExitPrice == odd.SL)).all()
    assert len(odd) == result["results"][0]["metrics"]["skipped_entries"]
    theirs = theirs[~beyond].reset_index(drop=True)
    # A trade still open at the end closes at the last close in bt and the last open in backtesting.py.
    if ours.exit_reason.iloc[-1] == "end_of_data":
        last = theirs.index[-1]
        assert theirs.ExitPrice[last] == df.Open.iloc[-1] and theirs.ExitTime[last] == df.index[-1]
        theirs.loc[last, "ExitPrice"] = df.Close.iloc[-1]
        theirs.loc[last, "PnL"] = (theirs.ExitPrice[last] - theirs.EntryPrice[last]) * theirs.Size[last]
        ours.loc[last, "exit_time"] = str(df.index[-1])

    assert len(ours) == len(theirs) >= least
    # When a bar opens beyond the target and later reaches the stop, bt exits at the open, which came
    # first. backtesting.py takes the stop.
    opens = df.Open[theirs.ExitTime].to_numpy()
    first = (ours.exit_reason == "target") & (ours.exit_price == opens) & (theirs.ExitPrice == theirs.SL)
    assert (np.where(theirs.Size > 0, opens >= theirs.TP, opens <= theirs.TP) | ~first).all()
    assert first.sum() <= len(ours) / 100
    if first.any():
        theirs.loc[first, "ExitPrice"] = opens[first]
        theirs["PnL"] = (theirs.ExitPrice - theirs.EntryPrice) * theirs.Size
    assert (pd.to_datetime(ours.entry_time, format="ISO8601").to_numpy() == theirs.EntryTime.to_numpy()).all()
    assert (pd.to_datetime(ours.exit_time, format="ISO8601").to_numpy() == theirs.ExitTime.to_numpy()).all()
    assert (np.where(ours.side == "long", ours.shares, -ours.shares) == theirs.Size).all()
    np.testing.assert_allclose(ours.entry_price, theirs.EntryPrice, rtol=1e-9)
    np.testing.assert_allclose(ours.exit_price, theirs.ExitPrice, rtol=1e-9)
    np.testing.assert_allclose(ours.pnl, theirs.PnL, rtol=1e-7, atol=1e-6)

    m, pnl = result["results"][0]["metrics"], theirs.PnL
    equity = stats._equity_curve.Equity.to_numpy(float).copy()
    equity[-1] = CASH + pnl.sum()
    assert m["end_equity"] == pytest.approx(equity[-1], rel=1e-12)
    if not first.any() and (odd.PnL.abs() < 1e-6).all():
        assert m["max_drawdown_percent"] == pytest.approx((1 - equity / np.maximum.accumulate(equity)).max() * 100, rel=1e-6)
    assert m["win_rate_percent"] == pytest.approx((pnl > 0).mean() * 100)
    assert m["profit_factor"] == pytest.approx(pnl[pnl > 0].sum() / -pnl[pnl < 0].sum(), rel=1e-9)
    assert m["expectancy"] == pytest.approx(pnl.mean(), rel=1e-6)


@pytest.mark.parametrize("ticker", ["SPY", "NVDA", "TSLA"])
def test_average_cross(ticker):
    df = prices(ticker, "1d")

    class Cross(Strategy):
        def init(self):
            self.f = self.I(talib.EMA, self.data.Close.astype(float), 5)
            self.s = self.I(talib.EMA, self.data.Close.astype(float), 15)

        def next(self):
            if np.isnan(self.s[-2]) or len(self.data) == len(df):
                return
            if self.position:
                if self.f[-1] < self.s[-1] and self.f[-2] >= self.s[-2]:
                    self.position.close()
            elif self.f[-1] > self.s[-1] and self.f[-2] <= self.s[-2]:
                self.buy(size=100)

    ours = backtest({
        "tickers": [ticker], "timeframe": "1d", "capital": CASH, "costs": FREE, "size": {"shares": 100},
        "indicators": {"f": {"type": "ema", "period": 5}, "s": {"type": "ema", "period": 15}},
        "entry": "f crosses_above s", "exit": "f crosses_below s",
    })
    compare(ours, reference(df, Cross), df, 10)


@pytest.mark.parametrize("ticker,tf", [("TSLA", "5m"), ("NVDA", "5m"), ("SPY", "1m"), ("NVDA", "1d"), ("TSLA", "1d")])
def test_long_and_short_with_stop_and_target(ticker, tf):
    df = prices(ticker, tf)

    class Levels(Strategy):
        def init(self):
            c = self.data.Close.astype(float)
            self.rsi = self.I(talib.RSI, c, 5)
            self.atr = self.I(talib.ATR, self.data.High, self.data.Low, c, 14)

        def next(self):
            # An order from the last bar would be filled in that same bar when finalize_trades is on.
            if np.isnan(self.atr[-1]) or len(self.data) == len(df):
                return
            c, a = self.data.Close[-1], self.atr[-1]
            if self.rsi[-1] < 25 and not self.position.is_long:
                self.position.close()  # an opposite signal reverses the position
                self.buy(size=50, sl=c - 1.5 * a, tp=c + 2 * a)
            elif self.rsi[-1] > 75 and not self.position.is_short:
                self.position.close()
                self.sell(size=50, sl=c + 1.5 * a, tp=c - 2 * a)

    # atr[1] is known one bar after atr is, which is where backtesting.py starts.
    ours = backtest({
        "tickers": [ticker], "timeframe": tf, "capital": CASH, "costs": FREE, "size": {"shares": 50, "max_leverage": 5},
        "indicators": {"rsi": {"type": "rsi", "period": 5}, "atr": {"type": "atr", "period": 14}},
        "long": {"entry": {"all": ["rsi < 25", "atr[1] > 0"]}, "stop": {"price": "close - 1.5 * atr"}, "target": {"price": "close + 2 * atr"}},
        "short": {"entry": {"all": ["rsi > 75", "atr[1] > 0"]}, "stop": {"price": "close + 1.5 * atr"}, "target": {"price": "close - 2 * atr"}},
    })
    compare(ours, reference(df, Levels), df, 40)
