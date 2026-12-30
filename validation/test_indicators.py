"""Every indicator against TA-Lib, or against a plain pandas version when TA-Lib has none."""

import numpy as np
import pandas as pd
import pytest
import talib

from common import columns, read_bars, same

CASES = [("SPY", "1d"), ("NVDA", "1d"), ("TSLA", "5m")]


def make(ticker, tf, indicators):
    df = columns({"tickers": [ticker], "timeframe": tf, "indicators": indicators, "entry": "close > 0"})
    return df, *(df[c].to_numpy(float) for c in ("open", "high", "low", "close", "volume"))


@pytest.mark.parametrize("ticker,tf", CASES)
def test_against_talib(ticker, tf):
    df, o, h, l, c, v = make(ticker, tf, {
        "sma": {"type": "sma", "period": 20}, "ema": {"type": "ema", "period": 50},
        "macd": {"type": "macd"}, "rsi": {"type": "rsi", "period": 14}, "rsi2": {"type": "rsi", "period": 2},
        "stoch": {"type": "stochastic", "period": 14, "smooth": 3, "d": 3}, "roc": {"type": "roc", "period": 10},
        "atr": {"type": "atr", "period": 14}, "natr": {"type": "atr_percent", "period": 14},
        "bands": {"type": "bbands", "period": 20, "width": 2.5}, "avg_vol": {"type": "average_volume", "period": 20},
        "top": {"type": "highest", "period": 20}, "bottom": {"type": "lowest", "period": 55},
        "typical": {"type": "sma", "period": 5, "source": "hlc3"},
    })
    same(df.sma, talib.SMA(c, 20))
    same(df.ema, talib.EMA(c, 50))
    for name, x in zip(("line", "signal", "histogram"), talib.MACD(c, 12, 26, 9)):
        same(df[f"macd.{name}"], x)
    same(df.rsi, talib.RSI(c, 14))
    same(df.rsi2, talib.RSI(c, 2))
    for name, x in zip("kd", talib.STOCH(h, l, c, 14, 3, 0, 3, 0)):
        same(df[f"stoch.{name}"], x)
    same(df.roc, talib.ROC(c, 10))
    same(df.atr, talib.ATR(h, l, c, 14))
    same(df.natr, talib.NATR(h, l, c, 14))
    for name, x in zip(("upper", "middle", "lower"), talib.BBANDS(c, 20, 2.5, 2.5, 0)):
        same(df[f"bands.{name}"], x)
    same(df.avg_vol, talib.SMA(v, 20))
    same(df.top, talib.MAX(h, 20))
    same(df.bottom, talib.MIN(l, 55))
    same(df.typical, talib.SMA(talib.TYPPRICE(h, l, c), 5))


@pytest.mark.parametrize("ticker", ["SPY", "NVDA", "TSLA"])
def test_average_daily_range(ticker):
    df, o, h, l, c, v = make(ticker, "1d", {"adr": {"type": "adr"}, "pct": {"type": "adr_percent"}})
    same(df.adr, pd.Series(h - l).rolling(20).mean())
    same(df.pct, pd.Series((h / l - 1) * 100).rolling(20).mean())


def test_daily_values_on_intraday_bars_come_from_earlier_days():
    df, *_ = make("TSLA", "5m", {"adr": {"type": "adr"}, "prev": {"type": "previous_day"}})
    daily = read_bars("TSLA", "daily").set_index("day")
    adr = (daily.high - daily.low).rolling(20).mean()
    day = df.time.str[:10].str.replace("-", "").astype(int)
    # The day's own daily bar closes with its last 5-minute bar, so only that bar may use it.
    closing = (day != day.shift(-1)).to_numpy()
    want = np.where(closing, day.map(adr), day.map(adr.shift(1)))
    same(df.adr, want)
    for col in ("open", "high", "low", "close"):
        same(df[f"prev.{col}"], day.map(daily[col].shift(1)))


def test_vwap_volume_ratio_and_opening_range():
    df, o, h, l, c, v = make("NVDA", "5m", {
        "vwap": {"type": "vwap"}, "ratio": {"type": "relative_volume", "period": 20},
        "range": {"type": "opening_range", "minutes": 30},
    })
    day = df.time.str[:10]
    typical = pd.Series((h + l + c) / 3 * v)
    same(df.vwap, typical.groupby(day).cumsum() / df.volume.groupby(day).cumsum())
    same(df.ratio, df.volume / df.volume.rolling(20).mean().shift(1))
    first = df[df.time.str[11:] < "10:00"].groupby(day)
    known = df.time.str[11:] >= "09:55"
    same(df["range.high"], day.map(first.high.max()).where(known))
    same(df["range.low"], day.map(first.low.min()).where(known))


def test_shift_uses_the_indicators_own_bars():
    df, *_ = make("SPY", "5m", {
        "now": {"type": "sma", "period": 1, "timeframe": "1h"},
        "before": {"type": "sma", "period": 1, "timeframe": "1h", "shift": 1},
    })
    hours = df.now[df.now != df.now.shift()].dropna().reset_index(drop=True)
    earlier = df.before[df.now != df.now.shift()].dropna().reset_index(drop=True)
    same(earlier, hours[:-1])
