"""Higher timeframes against the same grouping written in SQL and run by DuckDB."""

import duckdb
import numpy as np
import pandas as pd
import pytest

from common import DATA, columns, read_bars


def ours(ticker, tf, session="regular"):
    return columns({"tickers": [ticker], "timeframe": tf, "session": session, "entry": "close > 0"})


@pytest.mark.parametrize("ticker", ["SPY", "NVDA", "TSLA"])
@pytest.mark.parametrize("minutes", [1, 5, 15, 60, 390])
def test_regular_session(ticker, minutes):
    bars = read_bars(ticker, "intraday")
    want = duckdb.connect().execute(
        f"""
        SELECT min(ts) AS ts, arg_min(open, ts) AS open, max(high) AS high, min(low) AS low,
               arg_max(close, ts) AS close, sum(volume) AS volume
        FROM bars WHERE minute >= 570 AND minute < session_close
        GROUP BY day, (minute - 570) // {minutes} ORDER BY 1
        """
    ).df()
    got = ours(ticker, f"{minutes}m")
    assert len(got) == len(want) > 15
    assert (got.open_ms == want.ts).all()
    for c in ("open", "high", "low", "close"):
        assert (got[c] == want[c]).all(), c
    np.testing.assert_allclose(got.volume, want.volume, rtol=1e-12)


def test_half_day_ends_at_one():
    got = ours("SPY", "5m")
    assert got.time[got.time.str.startswith("2026-11-27")].max() == "2026-11-27T12:55"
    assert got.time[got.time.str.startswith("2026-11-25")].max() == "2026-11-25T15:55"


def test_extended_session_and_all():
    bars = read_bars("SPY", "intraday")
    assert len(ours("SPY", "1m", "all")) == len(bars)
    assert len(ours("SPY", "1m", "extended")) == ((bars.minute >= 240) & (bars.minute < 1200)).sum()


def test_weekly():
    daily = read_bars("SPY", "daily")
    dates = pd.to_datetime(daily.day.astype(str))
    want = daily.groupby((dates - pd.to_timedelta(dates.dt.day_of_week, "D")).values).agg(
        open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), volume=("volume", "sum")
    )
    got = ours("SPY", "1w")
    if dates.iloc[-1].weekday() < 4:
        want = want[:-1]  # the last week isn't over
    assert len(got) == len(want)
    for c in ("open", "high", "low", "close"):
        assert (got[c].to_numpy() == want[c].to_numpy()).all(), c


def test_hourly_value_never_comes_from_an_open_hour():
    df = columns({"tickers": ["TSLA"], "timeframe": "5m", "entry": "close > 0",
                  "indicators": {"hour": {"type": "sma", "period": 1, "timeframe": "1h"}}})
    hours = ours("TSLA", "1h")
    at = np.searchsorted(hours.close_ms, df.close_ms, side="right") - 1
    want = np.where(at < 0, np.nan, hours.close.to_numpy()[np.maximum(at, 0)])
    np.testing.assert_array_equal(df.hour, want)
