#!/usr/bin/env python3
"""Time Crimson, vectorbt and backtesting.py on the same EMA cross, and measure their memory and size on disk.

  .venv/bin/python validation/benchmark.py                                  the sample: SPY, 7,620 one-minute bars
  .venv/bin/python validation/benchmark.py --data data --ticker SPY         your import

There are two jobs: one backtest, and a sweep of 1,000 pairs of averages. Every tool gets the same bars, rules and
costs, and works out profit, Sharpe and drawdown.

- Each measurement runs in a new process, and the best of --runs counts.
- Crimson uses every core, and backtesting.py does in the sweep. vectorbt uses one, so Crimson is also timed on one.
- Crimson's time is the whole command, from start to printed result.
- The Python tools' time is only the backtests. Importing the libraries, the first compile, reading the file and
  grouping the bars are left out, which favors them. The "whole" column has everything.
- Memory is the most that was in use at once, by all processes of the tool together.
- Size is the bt program, or the installed Python packages the tool needs. Python itself is not counted.
"""

import argparse
import importlib.metadata as meta
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import warnings
from pathlib import Path

from common import BT, ROOT

STRATEGY = ROOT / "examples" / "07-ema-sweep-1m.json"
TOOLS = ["bt", "vectorbt", "backtesting.py"]
NAMES = {"bt": "Crimson", "bt, one core": "Crimson, 1 core"}
JOBS = ["one", "sweep"]


def check_data(ticker, data):
    if not Path(BT).is_file():
        sys.exit("error: Crimson isn't built yet. Run: scripts/setup.sh")
    if (data / f"{ticker}.intraday.bars").is_file():
        return
    usual = data.resolve() in ((ROOT / "data").resolve(), (ROOT / "testdata").resolve())
    out = "   then use --data data" if usual and data.name != "data" else "" if usual else f" --out {shlex.quote(str(data))}"
    have = ", ".join(sorted(p.name.split(".")[0] for p in data.glob("*.intraday.bars")))
    sys.exit(f"error: there are no 1-minute bars for {ticker} in {data}/. "
             + (f"It has: {have}.\n" if have else "It has no intraday bars at all.\n")
             + f"Import them:  scripts/import.sh <your files or database> --tickers {shlex.quote(ticker)}{out}\n"
             "Or use the sample:  --data testdata --ticker SPY")


# Each worker runs in a process of its own and prints its time and the final equity of the best pair.

def vectorbt_worker(job, ticker, data):
    import vectorbt_sweep as v

    s, names = v.read_strategy(STRATEGY)
    b = v.bars(ticker, s["timeframe"], data)
    params = v.combinations(s)[1] if job == "sweep" else [s["params"]]
    v.sweep(s, names, params[:2], b[:2000])  # compile first
    t = time.perf_counter()
    r = v.sweep(s, names, params, b)[0]
    return time.perf_counter() - t, 100_000 + r.net_profit[r.sharpe.idxmax()], len(b)


def backtesting_worker(job, ticker, data):
    import backtesting
    import pandas as pd
    import talib
    import vectorbt_sweep as v
    from backtesting import Backtest, Strategy
    from backtesting.lib import crossover

    warnings.filterwarnings("ignore")
    backtesting.backtesting._tqdm = lambda x, **_: x  # no progress bars
    s, _ = v.read_strategy(STRATEGY)
    b = v.bars(ticker, s["timeframe"], data)
    df = pd.DataFrame({"Open": b.open, "High": b.high, "Low": b.low, "Close": b.close})
    df.index = pd.to_datetime(b.ts, unit="ms")

    global Cross  # so that worker processes can find it

    class Cross(Strategy):
        fast, slow = s["params"]["fast"], s["params"]["slow"]

        def init(self):
            self.f = self.I(talib.EMA, self.data.Close, self.fast)
            self.s = self.I(talib.EMA, self.data.Close, self.slow)

        def next(self):
            if crossover(self.f, self.s):
                self.buy()
            elif crossover(self.s, self.f):
                self.position.close()

    # Slippage is charged as a commission, which comes to the same money.
    test = Backtest(df, Cross, cash=100_000, commission=0.0001, finalize_trades=True)
    t = time.perf_counter()
    if job == "one":
        r = test.run()
    else:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            lists = {k: range(x["from"], x["to"] + 1, x["step"]) for k, x in s["sweep"]["params"].items()}
            r = test.optimize(**lists, maximize="Sharpe Ratio")
    return time.perf_counter() - t, r["Equity Final [$]"], len(b)


def memory_of(pid):
    """Memory of a process and its children, in MB, counting shared pages once. Linux only."""
    total, todo = 0, [pid]
    while todo:
        p = todo.pop()
        try:
            total += int(re.search(r"^Pss:\s+(\d+)", Path(f"/proc/{p}/smaps_rollup").read_text(), re.M)[1])
            for task in Path(f"/proc/{p}/task").iterdir():
                todo += map(int, (task / "children").read_text().split())
        except (OSError, TypeError):
            pass
    return total / 1024


def measure(command):
    """Run a command. Returns its output, seconds and most memory in MB."""
    with tempfile.TemporaryFile("w+") as out, tempfile.TemporaryFile("w+") as err:
        t = time.perf_counter()
        p = subprocess.Popen(command, stdout=out, stderr=err, cwd=ROOT)
        most, wait = 0.0, 0.002
        while True:
            done, status, use = os.wait4(p.pid, os.WNOHANG)
            if done:
                break
            most = max(most, memory_of(p.pid))
            time.sleep(wait)
            wait = min(wait * 1.1, 0.1)
        took = time.perf_counter() - t
        p.returncode = os.waitstatus_to_exitcode(status)
        for f in (out, err):
            f.seek(0)
        if p.returncode:
            try:  # bt reports its own mistakes as JSON
                e = json.loads(out.read())["error"]
                sys.exit(f"error from bt: {e['field']}: {e['message']}")
            except (ValueError, KeyError, TypeError):
                sys.exit(f"error: {shlex.join(map(str, command))}\n{err.read().strip()[-2000:]}")
        single = use.ru_maxrss / (1024 * 1024 if sys.platform == "darwin" else 1024)
        return out.read(), took, max(most, single)


def peak_of_bt(command):
    """Most memory bt used, in MB. Its result waits in a pipe that is too small for it, so there is time to look. Linux only."""
    import fcntl

    end, start = os.pipe()
    fcntl.fcntl(end, 1031, 4096)  # F_SETPIPE_SZ
    p = subprocess.Popen(command, stdout=start, cwd=ROOT)
    os.close(start)
    first = os.read(end, 1)
    time.sleep(0.05)
    peak = re.search(r"VmHWM:\s+(\d+)", Path(f"/proc/{p.pid}/status").read_text())
    with open(end, "rb") as f:
        rest = f.read()
    p.wait()
    assert peak and len(first + rest) > 4097, "bt finished before its memory could be read"
    return int(peak[1]) / 1024


def run(tool, job, ticker, data, runs):
    best = None
    for _ in range(runs):
        if tool.startswith("bt"):
            command = [*(["taskset", "-c", "0"] if tool != "bt" else []), BT, "sweep" if job == "sweep" else "run", str(STRATEGY), "--json", "--data", str(data), "--ticker", ticker]
            text, whole, memory = measure(command)
            if sys.platform == "linux":
                memory = peak_of_bt(command)  # the general way counts this script's own memory, which is larger
            r = json.loads(text)
            r = r["rows"][0] if job == "sweep" else r["results"][0]
            seconds, equity, bars = whole, r["metrics"]["end_equity"], r.get("data", {}).get("bars")
        else:
            command = [sys.executable, __file__, "--worker", tool, job, "--data", str(data), "--ticker", ticker]
            text, whole, memory = measure(command)
            seconds, equity, bars = json.loads(text.splitlines()[-1])
        found = {"seconds": seconds, "whole_seconds": whole, "memory_mb": memory, "end_equity": equity, "bars": bars}
        if best is None or seconds < best["seconds"]:
            best = found
    return best


def package_mb(name):
    """Installed size of a package and everything it needs."""
    from packaging.requirements import Requirement

    seen, todo, total = set(), [name], 0
    while todo:
        key = re.sub(r"[-_.]+", "-", todo.pop()).lower()
        if key in seen:
            continue
        seen.add(key)
        try:
            d = meta.distribution(key)
        except meta.PackageNotFoundError:
            continue
        # Compiled .pyc files are left out, since they depend on what has been run.
        total += sum(f.size or 0 for f in d.files or [] if f.suffix != ".pyc")
        for text in d.requires or []:
            r = Requirement(text)
            if r.marker is None or r.marker.evaluate({"extra": ""}):
                todo.append(r.name)
    return total / 1e6, len(seen)


def machine():
    name = platform.processor() or platform.machine()
    try:
        name = re.search(r"model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text())[1]
    except (OSError, TypeError):
        pass
    return {"processor": name, "cores": os.cpu_count(), "system": platform.platform(), "python": platform.python_version()}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=ROOT / "testdata")
    ap.add_argument("--ticker", default="SPY")
    ap.add_argument("--runs", type=int, default=3, help="how often to repeat each measurement (sweeps in Python run once)")
    ap.add_argument("--tools", default=",".join(TOOLS), help="which tools, such as bt,vectorbt")
    ap.add_argument("--save", type=Path, help="also write the figures to this JSON file")
    ap.add_argument("--worker", nargs=2, help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.worker:
        f = vectorbt_worker if args.worker[0] == "vectorbt" else backtesting_worker
        print(json.dumps([float(x) for x in f(args.worker[1], args.ticker, args.data)]))
        return
    args.data = args.data.resolve()
    check_data(args.ticker, args.data)
    tools = args.tools.split(",")
    if set(tools) - set(TOOLS):
        ap.error(f"--tools can be {','.join(TOOLS)}")

    size = {"bt": (Path(BT).stat().st_size / 1e6, 0)}
    size |= {"vectorbt": package_mb("vectorbt"), "backtesting.py": package_mb("backtesting")}
    found = {"machine": machine(), "ticker": args.ticker, "versions": {
        "bt": subprocess.run([BT, "--version"], capture_output=True, text=True).stdout.split()[-1],
        "vectorbt": meta.version("vectorbt"), "backtesting.py": meta.version("backtesting")},
        "size_mb": {k: round(v[0], 1) for k, v in size.items()}, "packages": {k: v[1] for k, v in size.items()}, "jobs": {}}
    m = found["machine"]
    print(f"{m['processor']}, {m['cores']} logical cores, {m['system']}, Python {m['python']}")
    for job in JOBS:
        rows = {}
        extra = ["bt, one core"] if job == "sweep" and "bt" in tools and shutil.which("taskset") else []
        for tool in tools + extra:
            print(f"  running {NAMES.get(tool, tool)}, {'1,000 pairs' if job == 'sweep' else 'one backtest'} ...", file=sys.stderr, flush=True)
            rows[tool] = run(tool, job, args.ticker, args.data, args.runs if job == "one" or tool.startswith("bt") else 1)
        found["jobs"][job] = rows
        bars = next((int(r["bars"]) for r in rows.values() if r["bars"]), 0)
        print(f"\n{'1,000 pairs of averages' if job == 'sweep' else 'One backtest'}, {args.ticker}, {bars:,} one-minute bars"
              if bars else f"\n1,000 pairs of averages, {args.ticker}")
        print(f"{'':16}{'Seconds':>10}{'Whole':>10}{'Memory MB':>12}{'End equity':>14}")
        for tool, r in rows.items():
            print(f"{NAMES.get(tool, tool):16}{r['seconds']:>10.3f}{r['whole_seconds']:>10.3f}{r['memory_mb']:>12,.0f}{r['end_equity']:>14,.2f}")
    print("\nSize on disk")
    for tool in tools:
        mb, n = size[tool]
        print(f"{NAMES.get(tool, tool):16}{mb:>10,.1f} MB" + (f"   {n} packages, without Python itself" if n else "   one program"))
    if args.save:
        args.save.write_text(json.dumps(found, indent=2) + "\n")


if __name__ == "__main__":
    main()
