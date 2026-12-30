"""The shipped examples, unchanged, against the same strategies written in Python.

Examples 1 to 4 and 6 run in backtesting.py, and the two sweeps in vectorbt. Nothing comes from bt but
its result: the bars are grouped with pandas from the data files, and indicators come from TA-Lib or pandas.
"""

import json
import warnings

import numpy as np
import pandas as pd
import pytest
import talib
from backtesting import Backtest, Strategy

from common import ROOT, read_bars, run_bt

warnings.filterwarnings("ignore", module="backtesting")
CASH = 100_000


def example(number):
    path = next((ROOT / "examples").glob(f"{number:02}-*.json"))
    return path, json.loads(path.read_text())


def grouped(ticker, minutes):
    """Regular-session bars. `end` is when each one closed, in market minutes after midnight."""
    if minutes == 1440:
        b = read_bars(ticker, "daily")
        return b.assign(end=b.session_close)
    b = read_bars(ticker, "intraday")
    b = b[(b.minute >= 570) & (b.minute < b.session_close)]
    g = b.groupby(["day", (b.minute - 570) // minutes], as_index=False)
    out = g.agg(ts=("ts", "first"), open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"),
                volume=("volume", "sum"), day=("day", "first"), minute=("minute", "first"), session_close=("session_close", "first"))
    slot = (out.minute - 570) // minutes
    return out.assign(end=np.minimum(570 + (slot + 1) * minutes, out.session_close)).reset_index(drop=True)


def run_reference(b, sig, *, stop, target_r=None, risk=None, leverage=1.0, slip=0.0001, per_share=0.0, max_bars=0, flat_at_close=False):
    """Run columns of signals in backtesting.py.

    `sig` holds long, exit and short, one row per bar. `stop(i, fill, side)` gives the stop price.
    backtesting.py can't trade at a close, so a flat bar at the closing price follows each bar where bt
    does: the last of the data and, with flat_at_close, the last of each day.
    """
    last = np.r_[b.day.to_numpy()[1:] != b.day.to_numpy()[:-1], True]
    pause = last if flat_at_close else np.r_[np.zeros(len(b) - 1, bool), True]
    order = np.sort(np.r_[np.arange(len(b)), np.flatnonzero(pause)])
    extra = np.r_[False, order[1:] == order[:-1]]
    p = b.iloc[order]
    prices = pd.DataFrame({
        "Open": np.where(extra, p.close, p.open), "High": np.where(extra, p.close, p.high),
        "Low": np.where(extra, p.close, p.low), "Close": p.close, "Volume": p.volume,
    })
    prices.index = pd.RangeIndex(len(prices)).map(lambda i: pd.Timestamp("2000-01-01") + pd.Timedelta(minutes=i))
    opens, targets = prices.Open.to_numpy(), {}

    def cost(size, price):
        # Slippage is charged as a commission, which comes to the same money. Targets have none.
        side, level = targets.get("now", (0, np.nan))
        at_target = side * (price - level) >= 0  # an entry is never at its own target
        return abs(size) * (per_share + (0 if at_target else slip * price))

    class Reference(Strategy):
        def init(self):
            self.began = 0

        def next(self):
            k = len(self.data) - 1
            i = order[k]
            if extra[k]:
                return
            side = np.sign(self.position.size)
            if side:
                if pause[i]:
                    self.position.close()
                    return
                reverse = sig.short[i] if side > 0 else sig.long[i]
                timed = max_bars and i + 1 - order[self.trades[0].entry_bar] >= max_bars
                if not (reverse or (side > 0 and sig.exit[i]) or timed):
                    return
                self.position.close()
                if not reverse:
                    return
            if pause[i] or sig.long[i] == sig.short[i] or not sig.allowed[i]:
                return
            go = 1 if sig.long[i] else -1
            fill = opens[k + 1] * (1 + go * slip)
            sl = stop(i, fill, go) if stop else None
            gap = go * (fill - sl) if stop else np.nan
            if stop and not gap > 0:
                return
            equity = self.equity
            if side:  # what the position being reversed is worth at the next open
                size = self.position.size
                equity += size * (opens[k + 1] - self.data.Close[-1]) - cost(-size, opens[k + 1])
            most = equity * leverage / (fill + per_share)
            shares = np.floor(min(most, equity * risk / 100 / gap) if risk else most)
            if shares < 1:
                return
            tp = fill + go * target_r * gap if target_r else None
            targets["now"] = (go, tp if tp else np.nan)
            placed = (self.buy if go > 0 else self.sell)(size=int(shares))
            # Set afterwards, because buy() refuses a stop above the last close even if the next open is higher.
            placed._replace(sl_price=sl, tp_price=tp)

    stats = Backtest(prices, Reference, cash=CASH, commission=cost, margin=1 / (leverage * 1.01), finalize_trades=False).run()
    t = stats._trades
    assert (~extra[t.EntryBar]).all()
    return pd.DataFrame({
        "side": np.where(t.Size > 0, "long", "short"), "entry": order[t.EntryBar], "exit": order[t.ExitBar], "shares": t.Size.abs(),
        "entry_price": t.EntryPrice, "exit_price": t.ExitPrice, "pnl": t.PnL, "at_close": extra[t.ExitBar],
    }), stats["Equity Final [$]"]


def compare(ticker_result, b, theirs, equity, slip=0.0001):
    ours = pd.DataFrame(ticker_result["trades"])
    assert len(ours) == len(theirs) > 0
    stamp = lambda rows, minute: [f"{d // 10000}-{d // 100 % 100:02}-{d % 100:02}T{m // 60:02}:{m % 60:02}" for d, m in zip(b.day[rows], minute)]
    assert list(ours.side) == list(theirs.side)
    assert list(ours.entry_time) == stamp(theirs.entry, b.minute[theirs.entry])
    assert list(ours.exit_time) == stamp(theirs.exit, np.where(theirs.at_close, b.end[theirs.exit], b.minute[theirs.exit]))
    np.testing.assert_array_equal(ours.shares, theirs.shares)
    side = np.where(theirs.side == "long", 1, -1)
    np.testing.assert_allclose(ours.entry_price, theirs.entry_price * (1 + side * slip), rtol=1e-9)
    at_target = ours.exit_reason == "target"
    np.testing.assert_allclose(ours.exit_price, theirs.exit_price * (1 - side * np.where(at_target, 0, slip)), rtol=1e-9)
    np.testing.assert_allclose(ours.pnl, theirs.pnl, rtol=1e-6, atol=1e-4)
    assert ticker_result["metrics"]["end_equity"] == pytest.approx(equity, rel=1e-9)


def ours(path, *args):
    return json.loads(run_bt("run", str(path), "--json", *args))["results"]


def signals(n, long, exit=None, short=None, allowed=None):
    no = np.zeros(n, bool)
    return pd.DataFrame({"long": long, "exit": no if exit is None else exit, "short": no if short is None else short,
                         "allowed": ~no if allowed is None else allowed}).astype(bool)


def over(a, b):
    """True where a rises above b, having been at or below it one bar before."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    return (a > b) & np.r_[False, a[:-1] <= b[:-1]]


def test_1_ema_cross_daily():
    path, _ = example(1)
    b = grouped("SPY", 1440)
    f, s = talib.EMA(b.close.to_numpy(), 20), talib.EMA(b.close.to_numpy(), 50)
    compare(ours(path)[0], b, *run_reference(b, signals(len(b), over(f, s), over(-f, -s)), stop=None))


def test_2_vwap_trend_5m():
    path, _ = example(2)
    b, h = grouped("NVDA", 5), grouped("NVDA", 60)
    typical = (b.high + b.low + b.close) / 3 * b.volume
    vwap = typical.groupby(b.day).cumsum() / b.volume.groupby(b.day).cumsum()
    up = h.close.to_numpy() > talib.EMA(h.close.to_numpy(), 20)
    done = np.searchsorted((h.ts + (h.end - h.minute) * 60000).to_numpy(), (b.ts + (b.end - b.minute) * 60000).to_numpy(), side="right") - 1
    atr = talib.ATR(b.high.to_numpy(), b.low.to_numpy(), b.close.to_numpy(), 14)
    sig = signals(len(b), over(b.close, vwap) & (done >= 0) & up[done], over(-b.close, -vwap), allowed=b.end.between(585, 930))
    keep = b.day >= 20261105
    first = int(np.argmax(keep))
    b2, sig2 = b[keep].reset_index(drop=True), sig[keep.to_numpy()].reset_index(drop=True)
    compare(ours(path)[0], b2, *run_reference(b2, sig2, stop=lambda i, fill, side: fill - side * 2 * atr[first + i], risk=0.5, flat_at_close=True))


def test_3_rsi_pullback_daily():
    path, _ = example(3)
    results = ours(path, "--ticker", "SPY", "--ticker", "NVDA", "--ticker", "TSLA")
    for r in results:
        b = grouped(r["ticker"], 1440)
        c = b.close.to_numpy()
        rsi = talib.RSI(c, 2)
        adr = ((b.high / b.low - 1) * 100).rolling(20).mean()
        sig = signals(len(b), (rsi < 10) & (c > talib.SMA(c, 200)) & (adr >= 2), rsi > 70)
        compare(r, b, *run_reference(b, sig, stop=lambda i, fill, side: fill * 0.92, max_bars=10))


def test_4_opening_range_5m():
    path, _ = example(4)
    b = grouped("TSLA", 5)
    first = b[b.minute < 600].groupby("day")
    known = b.end >= 600
    top, bottom = b.day.map(first.high.max()).where(known), b.day.map(first.low.min()).where(known)
    busy = b.volume / b.volume.rolling(20).mean().shift(1) > 1.2
    sig = signals(len(b), over(b.close, top) & busy, short=over(-b.close, -bottom) & busy, allowed=b.end.between(600, 840))
    theirs = run_reference(b, sig, stop=lambda i, fill, side: bottom[i] if side > 0 else top[i], target_r=2, risk=1, leverage=2,
                           slip=0.0002, per_share=0.005, flat_at_close=True)
    compare(ours(path)[0], b, *theirs, slip=0.0002)


def test_6_custom_streak():
    path, _ = example(6)
    b = grouped("SPY", 1440)
    c = b.close.to_numpy()
    down = pd.Series(np.r_[False, c[1:] < c[:-1]])
    three = down & down.shift(1, fill_value=False) & down.shift(2, fill_value=False)
    sig = signals(len(b), three & (c > talib.SMA(c, 100)), np.r_[False, c[1:] > c[:-1]])
    compare(ours(path)[0], b, *run_reference(b, sig, stop=lambda i, fill, side: fill * 0.95))


def vectorbt_sweep(b, pairs, rows):
    """Final equity and trade count per pair, trading only the given rows. bt also pays to sell what is left at the end."""
    import vectorbt as vbt

    c = b.close.to_numpy()
    ema = {p: talib.EMA(c, p) for p in {x for pair in pairs for x in pair}}
    late = lambda x: np.vstack([np.zeros((1, x.shape[1]), bool), x[:-1]])
    enter = late(np.column_stack([over(ema[f], ema[s]) for f, s in pairs])[rows])
    leave = late(np.column_stack([over(-ema[f], -ema[s]) for f, s in pairs])[rows])
    pf = vbt.Portfolio.from_signals(pd.Series(c[rows]), enter, leave, price=pd.Series(b.open.to_numpy()[rows]), size=np.inf,
                                    size_granularity=1, slippage=0.0001, init_cash=CASH, freq="1D")
    left = pf.assets().iloc[-1].to_numpy() * c[rows][-1] * (1 - 0.0001)
    return pf.cash().iloc[-1].to_numpy() + left, pf.trades.count().to_numpy()


def sweep_rows(number):
    """The rows as shipped, and every combination with the cut-offs lifted. The first must be the best of the second."""
    path, s = example(number)
    shown = json.loads(run_bt("sweep", str(path), "--json"))["rows"]
    least = s["sweep"].get("min_trades", 1)
    s["sweep"] |= {"top": 1_000_000, "min_trades": 0}
    every = json.loads(run_bt("sweep", "-", "--json", stdin=json.dumps(s)))["rows"]
    assert shown == [r for r in every if r["metrics"]["trades"] >= least][: len(shown)]
    return every, [(int(r["params"]["fast"]), int(r["params"]["slow"])) for r in every]


def test_5_ema_sweep_daily():
    rows, pairs = sweep_rows(5)
    assert len(pairs) == 90
    for key, early in (("metrics", True), ("test_metrics", False)):
        equity, trades = 0, 0
        for ticker in ("SPY", "NVDA", "TSLA"):
            b = grouped(ticker, 1440)
            e, t = vectorbt_sweep(b, pairs, ((b.day < 20260101) == early).to_numpy())
            equity, trades = equity + e, trades + t
        np.testing.assert_allclose([r[key]["end_equity"] for r in rows], equity, rtol=1e-9)
        np.testing.assert_array_equal([r[key]["trades"] for r in rows], trades)


def test_7_ema_sweep_1m():
    rows, pairs = sweep_rows(7)
    assert len(pairs) == 1000
    b = grouped("SPY", 1)
    equity, trades = vectorbt_sweep(b, pairs, np.ones(len(b), bool))
    np.testing.assert_allclose([r["metrics"]["end_equity"] for r in rows], equity, rtol=1e-9)
    np.testing.assert_array_equal([r["metrics"]["trades"] for r in rows], trades)
