#!/usr/bin/env python3
"""Run the sweep of an EMA cross strategy in vectorbt, and print it as `bin/bt sweep` does.

  .venv/bin/python validation/vectorbt_sweep.py examples/07-ema-sweep-1m.json --data data --ticker AMD

It never runs bt. It reads the imported prices, groups them into bars with pandas, gets the averages from
TA-Lib, and lets vectorbt trade them. The table goes to standard output and the notes to standard error,
so the two tables can be compared with diff.
"""

import argparse
import gc
import itertools
import json
import operator
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import talib

from common import ROOT, read_bars

COMPARE = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}
RANKS = {"sharpe": 1, "total_return_percent": 1, "net_profit": 1, "profit_factor": 1, "max_drawdown_percent": -1}
CHUNK = 50  # all combinations at once would need tens of gigabytes


def stop(message):
    sys.exit(f"error: {message}")


def cannot(what):
    stop(f"{what}. This script only handles sweeps of two EMAs on closing prices that buy when one crosses above "
         "the other and sell when it crosses back, such as examples/07-ema-sweep-1m.json")


def only(value, allowed, where):
    for key in value:
        if key not in allowed:
            cannot(f'the strategy uses "{where}{key}"')


def read_strategy(path):
    """Check that this is a plain EMA cross, and return it with the names of the bought and sold averages."""
    try:
        s = json.loads(sys.stdin.read() if path == "-" else Path(path).read_text())
    except OSError as e:
        stop(f"can't read {path}: {e.strerror}")
    except ValueError:
        stop(f"{path} is not valid JSON")
    if not isinstance(s, dict):
        stop(f"{path} is not a strategy")
    only(s, ["$schema", "name", "description", "tickers", "timeframe", "from", "to", "capital", "trading_days_per_year",
             "params", "indicators", "entry", "exit", "size", "costs", "sweep"], "")
    if "sweep" not in s:
        stop(f'{path} has no "sweep" section')
    only(s["sweep"], ["params", "where", "rank_by", "top", "min_trades", "test_from"], "sweep.")
    only(s.get("costs", {}), ["slippage_percent", "commission_percent", "commission_per_fill"], "costs.")
    only(s.get("size", {}), ["percent_equity", "whole_shares"], "size.")
    if s.get("size", {}).get("percent_equity", 100) != 100:
        cannot('"size.percent_equity" is not 100')
    entry = re.fullmatch(r"\s*(\w+)\s+crosses_above\s+(\w+)\s*", str(s.get("entry")))
    leave = re.fullmatch(r"\s*(\w+)\s+crosses_below\s+(\w+)\s*", str(s.get("exit")))
    if not entry or not leave or entry.groups() != leave.groups():
        cannot("the entry and exit are not an EMA cross")
    for name in entry.groups():
        ind = s.get("indicators", {}).get(name, {})
        if ind.get("type") != "ema":
            cannot(f'"{name}" is not an EMA')
        only(ind, ["type", "period"], f"indicators.{name}.")
    if s["sweep"].get("rank_by", "sharpe") not in RANKS:
        stop(f"this script can only rank by {', '.join(RANKS)}")
    return s, entry.groups()


def value_of(x, params):
    """A number, or the parameter that "$name" stands for."""
    try:
        return params[x[1:]] if isinstance(x, str) and x.startswith("$") else float(x)
    except (KeyError, TypeError, ValueError):
        stop(f"can't read {x!r} as a number or a parameter")


def combinations(s):
    """Every combination in the order bt tries them, and how many "where" removed."""
    lists = {}
    for name, v in s["sweep"]["params"].items():
        if isinstance(v, dict):
            step = v.get("step", 1)
            v = [round(v["from"] + i * step, 9) for i in range(int((v["to"] - v["from"]) / step + 1e-9) + 1)]
        lists[name] = [float(x) for x in v]
    rules = []
    for text in s["sweep"].get("where", []):
        m = re.fullmatch(r"\s*(\$?[\w.]+)\s*(<=|>=|<|>)\s*(\$?[\w.]+)\s*", text)
        if not m:
            stop(f'this script can\'t read "{text}" in sweep.where; it only knows comparisons such as "$fast < $slow"')
        rules.append((m[1], COMPARE[m[2]], m[3]))
    every = [{**s.get("params", {}), **dict(zip(lists, x))} for x in itertools.product(*lists.values())]
    kept = [p for p in every if all(f(value_of(a, p), value_of(b, p)) for a, f, b in rules)]
    if not kept:
        stop('"sweep.where" leaves no combinations to test')
    return list(lists), kept, len(every) - len(kept)


def bars(ticker, tf, data):
    """Regular-session bars of the wanted size, counted from the open of the session."""
    kind = "daily" if tf == "1d" else "intraday"
    if not (data / f"{ticker}.{kind}.bars").is_file():
        have = ", ".join(sorted(p.name.split(".")[0] for p in data.glob(f"*.{kind}.bars"))) or "none"
        stop(f"there are no {kind} bars for {ticker} in {data}/. Tickers there: {have}. Import yours with scripts/import.sh")
    b = read_bars(ticker, kind, data)
    if not (b.volume > 0).any():
        stop(f"{ticker} has no volume, so it can't be traded")
    if tf == "1d":
        return b
    m = re.fullmatch(r"([1-9]\d*)([mh])", tf)
    minutes = int(m[1]) * (60 if m[2] == "h" else 1) if m else 0
    if not 1 <= minutes <= 390:
        stop(f'the timeframe must be 1d, or minutes or hours up to 390 minutes, such as 5m or 1h; got "{tf}"')
    step = int(b.ts.diff().iloc[1:].min() // 60000)
    if minutes % step:
        stop(f"{ticker} was imported as {step}-minute bars, which can't make {tf} bars")
    b = b[(b.minute >= b.session_open) & (b.minute < b.session_close)]
    return b.groupby(["day", (b.minute - b.session_open) // minutes], as_index=False).agg(
        ts=("ts", "first"), day=("day", "first"), open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"))


def trade(b, rows, buy, sell, s):
    """Trade the given rows, one column of signals per combination, and measure each with vectorbt."""
    import vectorbt as vbt

    n = buy.shape[1]
    costs = s.get("costs", {})
    # A signal at a close fills at the next open. One more row sells what is left at the last close, as bt does.
    late = lambda x, last: np.vstack([np.zeros((1, n), bool), x[rows][:-1], np.full((1, n), last)])
    close, day = b.close.to_numpy()[rows], b.day.to_numpy()[rows]
    whole = s.get("size", {}).get("whole_shares", True)
    capital = s.get("capital", 100_000)
    pf = vbt.Portfolio.from_signals(
        pd.Series(np.r_[close, close[-1]]), late(buy, False), late(sell, True), price=pd.Series(np.r_[b.open.to_numpy()[rows], close[-1]]),
        size=np.inf, size_granularity=1 if whole else np.nan, init_cash=capital, slippage=costs.get("slippage_percent", 0.01) / 100,
        fees=costs.get("commission_percent", 0) / 100, fixed_fees=costs.get("commission_per_fill", 0), freq="1min")
    value = pf.value()
    ends = np.r_[np.flatnonzero(day[1:] != day[:-1]), len(day)]
    daily = pd.DataFrame(np.vstack([np.full(n, float(capital)), value.to_numpy()[ends]])).pct_change().iloc[1:]
    final = value.iloc[-1].to_numpy()
    return pd.DataFrame({
        "net_profit": final - capital,
        "total_return_percent": (final / capital - 1) * 100,
        "sharpe": daily.vbt.returns(freq="1D", year_freq=f"{s.get('trading_days_per_year', 252)}D").sharpe_ratio().to_numpy(),
        "max_drawdown_percent": -pf.max_drawdown().to_numpy() * 100,
        "trades": pf.trades.count().to_numpy(),
        "profit_factor": pf.trades.profit_factor().to_numpy(),
    })


def sweep(s, names, params, b):
    """The figures of every combination, on the days to rank by and, with test_from, on the days after."""
    close = b.close.to_numpy(float)
    first, last = (int(str(s.get(k, d)).replace("-", "")) for k, d in (("from", "0"), ("to", "99999999")))
    cut = int(s["sweep"].get("test_from", "99999999").replace("-", ""))
    day = b.day.to_numpy()
    spans = [(day >= first) & (day <= last) & (day < cut)]
    if "test_from" in s["sweep"]:
        spans.append((day >= first) & (day <= last) & (day >= cut))
    if not all(x.any() for x in spans):
        stop("there are no bars between those dates")
    pairs = [[value_of(s["indicators"][x].get("period"), p) for x in names] for p in params]
    if any(x != int(x) or x < 1 for pair in pairs for x in pair):
        stop("EMA periods must be whole numbers from 1")
    ema = {x: close if x == 1 else talib.EMA(close, int(x)) for x in {x for pair in pairs for x in pair}}
    parts = [[] for _ in spans]
    for i in range(0, len(pairs), CHUNK):
        gc.collect()  # vectorbt's results refer to themselves, so they pile up otherwise
        gap = np.column_stack([ema[f] - ema[w] for f, w in pairs[i:i + CHUNK]])
        before = np.vstack([np.full((1, gap.shape[1]), np.nan), gap[:-1]])
        for part, rows in zip(parts, spans):
            part.append(trade(b, rows, (gap > 0) & (before <= 0), (gap < 0) & (before >= 0), s))
    return [pd.concat(p, ignore_index=True) for p in parts]


def show(x, decimals=2):
    if not np.isfinite(x):
        return "-"
    text = f"{x:,.{decimals}f}"
    return text.lstrip("-") if float(text.replace(",", "")) == 0 else text


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("strategy")
    ap.add_argument("--data", type=Path, default=ROOT / "data")
    ap.add_argument("--ticker", help="use this ticker instead of the file's")
    ap.add_argument("--timeframe", help="use bars of this size instead of the file's")
    ap.add_argument("--from", dest="start", help="first day to trade, instead of the file's")
    ap.add_argument("--to", dest="end", help="last day to trade, instead of the file's")
    args = ap.parse_args()
    s, names = read_strategy(args.strategy)
    for key, x in (("timeframe", args.timeframe), ("from", args.start), ("to", args.end)):
        if x:
            s[key] = x
    tickers = [args.ticker] if args.ticker else s["tickers"]
    if len(tickers) != 1 or tickers[0] == "*":
        stop("this script tests one ticker at a time; pick it with --ticker, here and in bin/bt sweep")
    varied, params, removed = combinations(s)
    b = bars(tickers[0], s["timeframe"], args.data)

    import vectorbt
    print(f"vectorbt {vectorbt.__version__}: {len(params):,} combinations on {len(b):,} bars of {tickers[0]}. "
          "This can take a minute or two on 1-minute bars.", file=sys.stderr)
    every = sweep(s, names, params, b)

    sw = s["sweep"]
    by = sw.get("rank_by", "sharpe")
    enough = every[0].trades >= sw.get("min_trades", 1)
    order = (every[0][by] * RANKS[by]).fillna(-np.inf)[enough].sort_values(ascending=False, kind="stable").index[:sw.get("top", 20)]
    print(f"{s.get('name', 'strategy')}  ({s['timeframe']}, {tickers[0]})")
    print(f"{len(params) + removed} combinations, {removed} removed by \"where\", {(~enough).sum()} with too few trades. Best {by} first.\n")
    table = [[*varied, "Return %", "Sharpe", "Max DD %", "Trades", "Profit factor"]]
    if len(every) > 1:
        table[0] += ["Test return %", "Test Sharpe", "Test trades"]
    for i in order:
        r = every[0].loc[i]
        table.append([f"{params[i][k]:.12g}" for k in varied] + [
            show(r.total_return_percent), show(r.sharpe), show(r.max_drawdown_percent), show(r.trades, 0), show(r.profit_factor)])
        if len(every) > 1:
            t = every[1].loc[i]
            table[-1] += [show(t.total_return_percent), show(t.sharpe), show(t.trades, 0)]
    widths = [max(map(len, x)) for x in zip(*table)]
    for row in table:
        print("  ".join(x.rjust(w) for x, w in zip(row, widths)))
    if len(every) > 1:
        print(f"\nRanked on days before {sw['test_from']}. Test columns cover that day onward.")
    print("\nSet to follow Crimson, not vectorbt's defaults: signals fill at the next open, open trades are sold at the last close,\n"
          "and Sharpe uses daily returns. Combinations with equal scores can come out in another order.", file=sys.stderr)


if __name__ == "__main__":
    main()
