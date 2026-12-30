"""Importing other people's data: file types, time zones, markets, and refusing bad input."""

import json
import subprocess
import sys

import duckdb
import numpy as np
import pandas as pd
import pytest

from common import ROOT, backtest, columns, read_bars


def importer(*args, code=0):
    done = subprocess.run([sys.executable, str(ROOT / "importer" / "import_bars.py"), *map(str, args)],
                          capture_output=True, text=True)
    assert done.returncode == code, done.stderr
    return done.stdout + done.stderr


def sample(kind="intraday", ticker="SPY"):
    """Sample bars with a proper UTC time, as a source file would have them."""
    b = read_bars(ticker, kind)
    b.insert(0, "time", pd.to_datetime(b.ts, unit="ms", utc=True))
    return b[["time", "open", "high", "low", "close", "volume"]]


def assert_same_bars(a, b, cols=("ts", "open", "high", "low", "close", "volume", "day", "minute", "session_open", "session_close")):
    for c in cols:
        np.testing.assert_array_equal(a[c].to_numpy(), b[c].to_numpy(), err_msg=c)


def test_parquet_csv_and_duckdb_give_the_same_bars(tmp_path):
    want = read_bars("SPY", "intraday")
    df = sample().assign(symbol="SPY")
    duckdb.connect().execute(f"COPY df TO '{tmp_path}/a.parquet'")
    importer(tmp_path / "a.parquet", "--out", tmp_path / "p")
    assert_same_bars(read_bars("SPY", "intraday", tmp_path / "p"), want)

    local = df.assign(time=df.time.dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d %H:%M:%S"))
    local = local.rename(columns={"time": "when", "open": "o"}).drop(columns="symbol")
    (tmp_path / "csv").mkdir()
    local.to_csv(tmp_path / "csv" / "SPY.csv", index=False)
    importer(tmp_path / "csv", "--columns", "time=when,open=o", "--out", tmp_path / "c")
    assert_same_bars(read_bars("SPY", "intraday", tmp_path / "c"), want)

    con = duckdb.connect(str(tmp_path / "x.db"))
    con.execute("CREATE TABLE bars AS SELECT * REPLACE (epoch_ms(time) AS time) FROM df")
    con.close()
    importer(tmp_path / "x.db", "--out", tmp_path / "d")
    assert_same_bars(read_bars("SPY", "intraday", tmp_path / "d"), want)


@pytest.mark.parametrize("unit", ["s", "ms", "us", "ns"])
def test_epoch_units(tmp_path, unit):
    df = sample().head(500)
    df["time"] = df.time.dt.tz_localize(None).astype(f"datetime64[{unit}]").astype("int64")
    df.to_csv(tmp_path / "a.csv", index=False)
    importer(tmp_path / "a.csv", "--ticker", "SPY", "--out", tmp_path / "o")
    assert_same_bars(read_bars("SPY", "intraday", tmp_path / "o"), read_bars("SPY", "intraday").head(500))


def test_daily_bars_are_built_when_only_intraday_is_given(tmp_path):
    sample().to_csv(tmp_path / "a.csv", index=False)
    importer(tmp_path / "a.csv", "--ticker", "SPY", "--out", tmp_path / "o")
    got = read_bars("SPY", "daily", tmp_path / "o")
    b = read_bars("SPY", "intraday")
    b = b[(b.minute >= 570) & (b.minute < b.session_close)]
    want = b.groupby("day").agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), volume=("volume", "sum"))
    assert list(got.day) == list(want.index)
    for c in want:
        np.testing.assert_allclose(got[c], want[c], rtol=1e-12)


@pytest.mark.parametrize("stamp", ["date", "utc_midnight"])
def test_daily_dates_stay_on_their_day(tmp_path, stamp):
    b = read_bars("SPY", "daily").tail(300)
    day = pd.to_datetime(b.day.astype(str))
    b["date"] = day.dt.strftime("%Y-%m-%d") if stamp == "date" else day.astype("datetime64[ms]").astype("int64")
    b[["date", "open", "high", "low", "close", "volume"]].to_csv(tmp_path / "a.csv", index=False)
    importer(tmp_path / "a.csv", "--ticker", "SPY", "--out", tmp_path / "o")
    assert_same_bars(read_bars("SPY", "daily", tmp_path / "o"), b)


def test_five_minute_source_stamped_at_the_close(tmp_path):
    five = columns({"tickers": ["TSLA"], "timeframe": "5m", "entry": "close > 0"})
    src = five[["open", "high", "low", "close", "volume"]].assign(time=pd.to_datetime(five.close_ms, unit="ms", utc=True))
    src.to_csv(tmp_path / "a.csv", index=False)
    importer(tmp_path / "a.csv", "--ticker", "TSLA", "--stamped-at", "close", "--out", tmp_path / "o")
    s = {"tickers": ["TSLA"], "timeframe": "15m", "entry": "close > 0"}
    pd.testing.assert_frame_equal(columns(s, tmp_path / "o"), columns(s))
    out = subprocess.run([str(ROOT / "bin" / "bt"), "run", "-", "--data", str(tmp_path / "o")], text=True, capture_output=True,
                         input=json.dumps({**s, "timeframe": "3m"}))
    assert out.returncode == 2 and "5-minute bars" in out.stderr


def test_market_open_around_the_clock(tmp_path):
    rng = np.random.default_rng(1)
    t = pd.date_range("2026-03-01", periods=1440 * 14, freq="min", tz="UTC")  # Sunday
    p = 100 * np.exp(np.cumsum(rng.normal(0, 1e-3, len(t))))
    o = np.r_[100, p[:-1]]
    df = pd.DataFrame({"time": t, "open": o, "high": np.maximum(o, p), "low": np.minimum(o, p), "close": p, "volume": 1.5})
    duckdb.connect().execute(f"COPY df TO '{tmp_path}/a.parquet'")
    importer(tmp_path / "a.parquet", "--ticker", "BTC", "--market", "crypto", "--out", tmp_path / "o")
    base = {"tickers": ["BTC"], "entry": "close > 0", "trading_days_per_year": 365}
    hours = columns({**base, "timeframe": "1h"}, tmp_path / "o")
    want = df.set_index("time").resample("1h").agg({"open": "first", "high": "max", "low": "min", "close": "last"})
    assert len(hours) == 24 * 14
    np.testing.assert_array_equal(hours[["open", "high", "low", "close"]], want)
    days = columns({**base, "timeframe": "1d"}, tmp_path / "o")
    np.testing.assert_array_equal(days.close, df.close[1439::1440])
    assert (days.close_ms - days.open_ms == 86400000).all()
    weeks = columns({**base, "timeframe": "1w"}, tmp_path / "o")
    assert list(weeks.time.str[:10]) == ["2026-03-01", "2026-03-02"]  # the week of 9 March isn't over
    r = backtest({**base, "timeframe": "1h", "size": {"percent_equity": 100, "whole_shares": False}}, data=tmp_path / "o")
    assert r["results"][0]["trades"][-1]["exit_time"] == "2026-03-14T24:00"


def test_bad_bars_are_listed_and_dropped_or_kept(tmp_path):
    b = sample().head(20).reset_index(drop=True)
    b.loc[3, "close"] = b.low[3] - 1
    b.loc[5, "open"] = np.nan
    b.to_csv(tmp_path / "a.csv", index=False)
    importer(tmp_path / "a.csv", "--ticker", "SPY", "--out", tmp_path / "o")
    assert len(read_bars("SPY", "intraday", tmp_path / "o")) == 18
    found = json.loads((tmp_path / "o" / "manifest.json").read_text())["problems"]["intraday"]
    assert [p["problem"] for p in found] == ["price_outside_high_low", "missing_or_invalid_value"]
    importer(tmp_path / "a.csv", "--ticker", "SPY", "--bad-bars", "keep", "--out", tmp_path / "k")
    assert len(read_bars("SPY", "intraday", tmp_path / "k")) == 19


def test_mistakes_are_explained(tmp_path):
    b = sample().head(20)
    pd.concat([b, b.head(1)]).to_csv(tmp_path / "twice.csv", index=False)
    assert "more than one bar" in importer(tmp_path / "twice.csv", "--ticker", "SPY", "--out", tmp_path, code=1)
    b.drop(columns="volume").to_csv(tmp_path / "short.csv", index=False)
    assert "no volume column" in importer(tmp_path / "short.csv", "--ticker", "SPY", "--out", tmp_path, code=1)
    b.to_csv(tmp_path / "ok.csv", index=False)
    assert "letters, digits" in importer(tmp_path / "ok.csv", "--ticker", "a b", "--out", tmp_path, code=1)
    assert "It has: ok" in importer(tmp_path / "ok.csv", "--tickers", "SPY", "--out", tmp_path, code=1)
    assert "no such file" in importer(tmp_path / "gone.csv", code=1)
    assert "no bars were imported" in importer(tmp_path / "ok.csv", "--from", "2030-01-01", "--out", tmp_path, code=1)


def test_a_folder_with_daily_and_intraday_files(tmp_path):
    src = tmp_path / "prices"
    for kind in ("daily", "intraday"):
        (src / kind).mkdir(parents=True)
        for ticker in ("SPY", "NVDA", "TSLA"):
            sample(kind, ticker).to_csv(src / kind / f"{ticker}.csv", index=False)
    text = importer(src, "--tickers", "SPY,TSLA", "--from", "2026-11-09", "--to", "2026-11-20", "--out", tmp_path / "o")
    assert "imported 2 tickers" in text and "2026-11-09 to 2026-11-20" in text
    assert {p.name for p in (tmp_path / "o").glob("*.bars")} == {f"{t}.{k}.bars" for t in ("SPY", "TSLA") for k in ("daily", "intraday")}
    for ticker in ("SPY", "TSLA"):
        for kind in ("daily", "intraday"):
            want = read_bars(ticker, kind)
            want = want[want.day.between(20261109, 20261120)]
            assert_same_bars(read_bars(ticker, kind, tmp_path / "o"), want)


def test_a_database_with_several_tables(tmp_path):
    minute, daily = sample().assign(ticker="SPY"), sample("daily").assign(ticker="SPY")
    five = minute.set_index("time").resample("5min").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum", "ticker": "first"}).dropna().reset_index()
    con = duckdb.connect(str(tmp_path / "x.db"))
    for name, df in (("a_five", five), ("one", minute), ("days", daily)):
        con.execute(f"CREATE TABLE {name} AS SELECT * FROM df")
    con.execute("CREATE TABLE notes (text VARCHAR)")
    con.close()
    text = importer(tmp_path / "x.db", "--out", tmp_path / "o")
    assert "table one for 1-minute" in text and "table days for daily" in text
    for kind in ("intraday", "daily"):
        assert_same_bars(read_bars("SPY", kind, tmp_path / "o"), read_bars("SPY", kind))
    assert "table a_five for 5-minute" in importer(tmp_path / "x.db", "--tables", "a_five", "--out", tmp_path / "p")


def test_importing_adds_to_what_is_there(tmp_path):
    out = tmp_path / "o"
    for ticker, kind in (("SPY", "daily"), ("NVDA", "daily"), ("SPY", "intraday")):
        folder = tmp_path / f"{ticker}-{kind}"
        folder.mkdir()
        sample(kind, ticker).to_csv(folder / f"{ticker}.csv", index=False)
        text = importer(folder, "--out", out)
    # The minute bars cover one month, so they must not replace the longer daily history.
    assert "kept the daily bars" in text
    assert_same_bars(read_bars("SPY", "daily", out), read_bars("SPY", "daily"))
    files = json.loads((out / "manifest.json").read_text())["files"]
    assert [(f["ticker"], f["kind"]) for f in files] == [("NVDA", "daily"), ("SPY", "daily"), ("SPY", "intraday")]


def test_common_download_layouts(tmp_path):
    b = sample("daily").tail(50)
    day = b.time.dt.strftime("%Y-%m-%d")
    yahoo = pd.DataFrame({"Date": day, "Open": b.open, "High": b.high, "Low": b.low, "Close": b.close, "Adj Close": b.close, "Volume": b.volume})
    yahoo.to_csv(tmp_path / "BRK.B.csv", index=False)
    importer(tmp_path / "BRK.B.csv", "--out", tmp_path / "o")
    np.testing.assert_array_equal(read_bars("BRK-B", "daily", tmp_path / "o").close, b.close)
    m = sample().head(400)
    local = m.time.dt.tz_convert("America/New_York")
    pd.DataFrame({"Date": local.dt.strftime("%Y-%m-%d"), "Time": local.dt.strftime("%H:%M:%S"), "Open": m.open, "High": m.high,
                  "Low": m.low, "Close": m.close, "Vol": m.volume, "Symbol": "SPY"}).to_csv(tmp_path / "split.csv", index=False)
    importer(tmp_path / "split.csv", "--out", tmp_path / "o")
    assert_same_bars(read_bars("SPY", "intraday", tmp_path / "o"), read_bars("SPY", "intraday").head(400))
