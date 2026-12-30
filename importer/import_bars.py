#!/usr/bin/env python3
"""Import price bars into the format Crimson reads. Give it a file, a folder or a DuckDB database.

  scripts/import.sh prices/                         every CSV or Parquet file in a folder
  scripts/import.sh prices.db                       a DuckDB database
  scripts/import.sh prices/ --tickers SPY,NVDA --from 2024-01-01 --to 2025-12-31
  scripts/import.sh btc.csv --market crypto

It works out the columns, the bar length and the tickers, and says what it chose. Your files are only
read, never changed. Importing a ticker again replaces it. docs/data.md explains the other options.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import struct
import sys
import zoneinfo
from pathlib import Path

import duckdb
import numpy as np

MAGIC = b"BTBARS01"
VERSION = 1
US_EARLY_CLOSES = Path(__file__).resolve().parent / "us_early_closes.csv"
FIELDS = ("time", "open", "high", "low", "close", "volume", "ticker")
# Column names that are recognized without --columns, in any case, best first.
NAMES = {
    "time": ["time", "datetime", "timestamp", "date", "ts", "window_start", "t"],
    "open": ["open", "o"], "high": ["high", "h"], "low": ["low", "l"], "close": ["close", "c"],
    "volume": ["volume", "vol", "v"], "ticker": ["ticker", "symbol"],
}
MARKETS = {"us": ("America/New_York", (570, 960)), "crypto": ("UTC", (0, 1440))}
FILE_TYPES = re.compile(r"\.(csv|tsv|txt|parquet|pq)(\.gz)?$", re.I)
DAY_MS = 86_400_000

# Conditions a usable bar must meet. NaN is excluded because DuckDB sorts it above every number.
PRICES_OK = (
    "ts IS NOT NULL AND open > 0 AND high > 0 AND low > 0 AND close > 0 "
    "AND isfinite(open) AND isfinite(high) AND isfinite(low) AND isfinite(close) "
    "AND volume >= 0 AND isfinite(volume)"
)
RANGE_OK = "high >= greatest(open, close, low) AND low <= least(open, close, high)"


def clock(text: str) -> int:
    """Minutes after midnight for HH:MM, where 24:00 is the end of the day."""
    m = re.fullmatch(r"(\d\d):(\d\d)", text)
    minutes = int(m[1]) * 60 + int(m[2]) if m and int(m[2]) < 60 else -1
    if not 0 <= minutes <= 1440:
        raise argparse.ArgumentTypeError(f"{text!r} is not a time like 09:30")
    return minutes


def session_hours(text: str) -> tuple[int, int]:
    start, _, end = text.partition("-")
    hours = clock(start), clock(end)
    if hours[0] >= hours[1]:
        raise argparse.ArgumentTypeError("the session must open before it closes, on the same day")
    return hours


def column_map(text: str) -> dict[str, str]:
    out = {}
    for part in text.split(","):
        ours, sep, theirs = part.partition("=")
        if not sep or ours not in FIELDS or not theirs:
            raise argparse.ArgumentTypeError(
                f"{part!r}: write ours=theirs, where ours is one of {', '.join(FIELDS)}"
            )
        out[ours] = theirs
    return out


def quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def load_early_closes(path: Path) -> dict[int, int]:
    """Map yyyymmdd to the minute of the day the session closed early."""
    with path.open() as f:
        return {int(r["date"].replace("-", "")): clock(r["close"]) for r in csv.DictReader(f)}


def fail(message: str) -> None:
    sys.exit(f"error: {message}")


def find_files(paths: list[Path]) -> list[Path]:
    """The price files named, or inside the folders named."""
    out = []
    for p in paths:
        if p.is_dir():
            inside = sorted(f for f in p.rglob("*") if f.is_file() and FILE_TYPES.search(f.name))
            if not inside:
                fail(f"no CSV or Parquet files in {p}")
            out += inside
        elif not p.is_file():
            fail(f"no such file or folder: {p}")
        elif not FILE_TYPES.search(p.name):
            fail(f"{p}: only CSV, Parquet and DuckDB (.db, .duckdb) can be imported")
        else:
            out.append(p)
    return list(dict.fromkeys(out))


def files_sql(files: list[Path]) -> str:
    """The FROM clause for files of one type."""
    parquet = {bool(re.search(r"\.(parquet|pq)$", f.name, re.I)) for f in files}
    if len(parquet) > 1:
        fail("there are both CSV and Parquet files; import one type at a time")
    listed = ", ".join("'" + str(f).replace("'", "''") + "'" for f in files)
    return f"{'read_parquet' if parquet.pop() else 'read_csv'}([{listed}], filename = true, union_by_name = true)"


def time_sql(con, source: str, col: str, zone: str, date: str | None) -> str:
    """An expression for the bar time in UTC milliseconds, whatever type the column has."""
    kind = str(con.execute(f"SELECT {col} FROM {source} LIMIT 0").description[0][1]).upper()
    if kind == "TIME" and date:
        return f"epoch_ms(({date}::DATE + {col}) AT TIME ZONE '{zone}')"
    if "INT" in kind or kind in ("DOUBLE", "FLOAT", "NUMBER") or kind.startswith("DECIMAL"):
        top = con.execute(f"SELECT max(abs({col})) FROM {source}").fetchall()[0][0] or 0
        # Seconds, milliseconds, microseconds or nanoseconds since 1970, told apart by size.
        for limit, factor in ((1e11, "* 1000"), (1e14, ""), (1e17, "// 1000"), (1e20, "// 1000000")):
            if top < limit:
                return f"({col}::HUGEINT {factor})::BIGINT"
        fail("the time column holds numbers too large to be a time")
    if "TIME ZONE" in kind or kind == "TIMESTAMP_TZ":
        return f"epoch_ms({col})"
    if "TIMESTAMP" in kind or kind in ("DATE", "DATETIME"):
        # A time without a zone is a clock time in --data-time-zone.
        return f"epoch_ms({col}::TIMESTAMP AT TIME ZONE '{zone}')"
    fail(f"the time column has type {kind}; expected a timestamp, a date or a number")


def match_columns(have: list[str], given: dict[str, str]) -> dict[str, str | None]:
    """The source's name for each of our columns, or None when there isn't one."""
    lower = {h.lower(): h for h in have}
    out = {}
    for f in FIELDS:
        wanted = [given[f]] if f in given else NAMES[f]
        out[f] = next((lower[w.lower()] for w in wanted if w.lower() in lower), None)
    return out


def select_sql(con, args, source: str, label: str) -> str:
    """A query that gives the source our column names and UTC milliseconds."""
    try:
        have = [d[0] for d in con.execute(f"SELECT * FROM {source} LIMIT 0").description]
    except duckdb.Error as e:
        fail(f"can't read {label}: {e}")
    found = match_columns(have, args.columns)
    if missing := [f for f in FIELDS if f != "ticker" and not found[f]]:
        shown = ", ".join(h for h in have if h != "filename")
        fail(f"{label} has no {missing[0]} column. Its columns are: {shown}. Name it with --columns {missing[0]}=<name>")
    cols = {f: quoted(c) for f, c in found.items() if c}
    if args.ticker:
        ticker = "'" + args.ticker.replace("'", "''") + "'"
    elif "ticker" in cols:
        ticker = cols["ticker"]
    elif "filename" in have:
        ticker = r"regexp_replace(parse_filename(filename), '\.(csv|tsv|txt|parquet|pq)(\.gz)?$', '', 'i')"
    else:
        fail(f"{label} has no ticker column. Name it with --columns ticker=<name>, or give --ticker")
    date = next((quoted(h) for h in have if h.lower() == "date"), None)
    ts = time_sql(con, source, cols["time"], args.data_time_zone or args.time_zone, date)
    prices = ", ".join(f"{cols[f]}::DOUBLE AS {f}" for f in ("open", "high", "low", "close", "volume"))
    # Tickers become file names, so BRK.B is stored as BRK-B and BTC/USD as BTC-USD.
    return f"SELECT translate({ticker}::VARCHAR, './', '--') AS ticker, {ts} AS ts, {prices} FROM {source}"


def usual_gap(con, query: str) -> int:
    """Milliseconds between one bar and the next, most often. 0 when no ticker has two bars."""
    gap = con.execute(
        f"""
        SELECT gap FROM (SELECT ts - lag(ts) OVER (PARTITION BY ticker ORDER BY ts) AS gap FROM ({query}))
        WHERE gap > 0 GROUP BY gap ORDER BY count(*) DESC, gap LIMIT 1
        """
    ).fetchall()
    return gap[0][0] if gap else 0


def kind_of(gap: int, label: str, interval: int | None) -> str:
    if interval:
        return "intraday"
    if gap == 0:
        fail(f"{label} has fewer than two bars per ticker, so the bar length is unknown")
    if 20 * 3_600_000 <= gap <= 4 * DAY_MS:
        return "daily"
    if gap % 60_000 or gap > 390 * 60_000:
        fail(f"{label} has a bar every {gap / 60_000:g} minutes; Crimson needs 1 to 390 minutes, or daily bars")
    return "intraday"


def open_files(con, args) -> dict[str, str]:
    """Sort files into intraday and daily, and return a query for each kind."""
    files = find_files(args.source)
    groups: dict[str, list[Path]] = {}
    gaps = {}
    for f in files:
        gaps[f] = usual_gap(con, select_sql(con, args, files_sql([f]), str(f)))
        groups.setdefault(kind_of(gaps[f], str(f), args.interval), []).append(f)
    steps = sorted({gaps[f] // 60_000 for f in groups.get("intraday", [])})
    if len(steps) > 1 and not args.interval:
        fail(f"the files have different bar lengths ({', '.join(map(str, steps))} minutes); import one length at a time")
    for kind, some in groups.items():
        print(f"found {len(some)} {kind} file{'s' if len(some) > 1 else ''}, such as {some[0].name}")
    return {k: select_sql(con, args, files_sql(some), f"the {k} files") for k, some in groups.items()}


def open_database(con, args) -> dict[str, str]:
    """Pick the shortest intraday table and the daily table of a database."""
    path = str(args.source[0]).replace("'", "''")
    try:
        con.execute(f"ATTACH '{path}' AS src (READ_ONLY)")
    except duckdb.Error as e:
        fail(f"can't open {args.source[0]}: {e}")
    tables: dict[str, list[str]] = {}
    for schema, table, column in con.execute(
        "SELECT schema_name, table_name, column_name FROM duckdb_columns() WHERE database_name = 'src' AND NOT internal ORDER BY ALL"
    ).fetchall():
        tables.setdefault(table if schema == "main" else f"{schema}.{table}", []).append(column)
    if missing := [t for t in args.tables or [] if t not in tables]:
        fail(f"no table called {missing[0]}. The tables are: {', '.join(tables)}")
    usable = {}
    for name, have in tables.items():
        if args.tables and name not in args.tables:
            continue
        found = match_columns(have, args.columns)
        if not args.tables and not all(found[f] or (f == "ticker" and args.ticker) for f in FIELDS):
            continue
        query = select_sql(con, args, "src." + ".".join(quoted(p) for p in name.split(".", 1)), f"table {name}")
        gap = usual_gap(con, query)
        if gap or args.tables:
            usable[name] = (kind_of(gap, f"table {name}", args.interval), gap, query)
    out = {}
    for kind in ("intraday", "daily"):
        some = sorted((gap, name) for name, (k, gap, _) in usable.items() if k == kind)
        if len(some) > 1 and some[0][0] == some[1][0]:
            fail(f"tables {some[0][1]} and {some[1][1]} have the same bar length; choose with --tables")
        if some:
            gap, name = some[0]
            print(f"using table {name} for {f'{gap // 60_000}-minute' if kind == 'intraday' else 'daily'} bars")
            out[kind] = usable[name][2]
    if not out:
        fail(f"no table has a time, open, high, low, close, volume and ticker column. The tables are: {', '.join(tables)}. "
             "Pick one with --tables and name its columns with --columns")
    return out


def make_views(con, args) -> list[str]:
    """Create a view called intraday, daily or both."""
    database = [p for p in args.source if p.suffix.lower() in (".db", ".duckdb")]
    if database and len(args.source) > 1:
        fail("import a database on its own")
    if database and not database[0].is_file():
        fail(f"no such file: {database[0]}")
    queries = open_database(con, args) if database else open_files(con, args)
    for kind, query in queries.items():
        if kind == "daily":
            # Daily bars stamped at midnight UTC name a date, not a moment, so keep that date.
            if con.execute(f"SELECT count(*) FROM ({query}) WHERE ts % {DAY_MS} != 0").fetchall()[0][0] == 0:
                moved = f"epoch_ms((to_timestamp(ts / 1000) AT TIME ZONE 'UTC') AT TIME ZONE '{args.time_zone}')"
                query = f"SELECT ticker, {moved} AS ts, open, high, low, close, volume FROM ({query})"
        con.execute(f"CREATE TEMP VIEW {kind} AS {query}")
    return [k for k in ("intraday", "daily") if k in queries]


def find_problems(con, kind: str, tickers: list[str], dates: str, params: list) -> list[dict]:
    """List unusable or inconsistent bars, and stop on duplicates."""
    rows = con.execute(
        f"""
        SELECT ticker, strftime(to_timestamp(ts / 1000), '%Y-%m-%d %H:%M'),
               CASE WHEN NOT coalesce({PRICES_OK}, false) THEN 'missing_or_invalid_value'
                    ELSE 'price_outside_high_low' END, open, high, low, close
        FROM {kind}
        WHERE list_contains(?, ticker) AND NOT coalesce({PRICES_OK} AND {RANGE_OK}, false) {dates}
        ORDER BY ticker, ts
        """,
        [tickers, *params],
    ).fetchall()
    # NaN has no place in JSON.
    clean = lambda x: None if isinstance(x, float) and not np.isfinite(x) else x
    names = ("ticker", "at", "problem", "open", "high", "low", "close")
    found = [dict(zip(names, map(clean, r))) for r in rows]
    dups = con.execute(
        f"""
        SELECT ticker, count(*) FROM (
            SELECT ticker, ts FROM {kind} WHERE list_contains(?, ticker) AND ts IS NOT NULL
            GROUP BY ticker, ts HAVING count(*) > 1
        ) GROUP BY ticker ORDER BY ticker
        """,
        [tickers],
    ).fetchall()
    if dups:
        listed = ", ".join(f"{t} ({n})" for t, n in dups)
        fail(f"the {kind} bars have more than one bar for the same time: {listed}")
    return found


def fetch(con, kind: str, ticker: str, where: str, params: list, shift_ms: int) -> dict[str, np.ndarray]:
    """Read a ticker's bars in time order, with each bar's market date and minute."""
    return con.execute(
        f"""
        WITH b AS (
            SELECT ts - {shift_ms} AS ts, open, high, low, close, volume,
                   to_timestamp((ts - {shift_ms}) / 1000) AS t
            FROM {kind} WHERE ticker = ? AND {PRICES_OK}
        )
        SELECT ts, open, high, low, close, volume,
               (year(t) * 10000 + month(t) * 100 + day(t))::INTEGER AS day,
               (hour(t) * 60 + minute(t))::INTEGER AS minute
        FROM b WHERE true {where} ORDER BY ts
        """,
        [ticker, *params],
    ).fetchnumpy()


def daily_from_intraday(c: dict[str, np.ndarray], hours: tuple[int, int], early: dict[int, int]) -> dict:
    """Build daily bars from the regular-session intraday bars."""
    close = session_closes(c["day"], hours[1], early)
    keep = (c["minute"] >= hours[0]) & (c["minute"] < close)
    c = {k: v[keep] for k, v in c.items()}
    n = len(c["ts"])
    if n == 0:
        return c
    starts = np.flatnonzero(np.r_[True, c["day"][1:] != c["day"][:-1]])
    ends = np.r_[starts[1:], n] - 1
    return {
        "ts": c["ts"][starts],
        "open": c["open"][starts],
        "high": np.maximum.reduceat(c["high"], starts),
        "low": np.minimum.reduceat(c["low"], starts),
        "close": c["close"][ends],
        "volume": np.add.reduceat(c["volume"], starts),
        "day": c["day"][starts],
        "minute": c["minute"][starts],
    }


def session_closes(days: np.ndarray, usual: int, early: dict[int, int]) -> np.ndarray:
    out = np.full(len(days), usual, dtype=np.int32)
    for day, minute in early.items():
        out[days == day] = minute
    return out


def write_bars(path: Path, tf_sec: int, cols: dict[str, np.ndarray]) -> str:
    """Write one .bars file and return its 16-digit content hash."""
    kinds = {"ts": "<i8", "day": "<i4", "minute": "<i4", "session_open": "<i4", "session_close": "<i4"}
    order = ("ts", "open", "high", "low", "close", "volume", "day", "minute", "session_open", "session_close")
    body = b"".join(cols[name].astype(kinds.get(name, "<f8")).tobytes() for name in order)
    digest = hashlib.sha256(body).digest()[:8]
    header = struct.pack("<8sIIQ", MAGIC, VERSION, tf_sec, len(cols["ts"])) + digest
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(header + body)
    tmp.replace(path)
    return digest[::-1].hex()


def names_list(text: str) -> list[str]:
    return [t for t in re.split(r"[,\s]+", text) if t]


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="scripts/import.sh", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", nargs="+", type=Path, help="CSV or Parquet files, folders of them, or one DuckDB database")
    ap.add_argument("--tickers", type=names_list, metavar="A,B,C", help="only these tickers (default: all)")
    ap.add_argument("--from", dest="start", type=dt.date.fromisoformat, metavar="YYYY-MM-DD", help="first day to import")
    ap.add_argument("--to", dest="end", type=dt.date.fromisoformat, metavar="YYYY-MM-DD", help="last day to import")
    ap.add_argument("--market", choices=MARKETS, default="us",
                    help="us: New York, 09:30-16:00 (default). crypto: UTC, open all day, every day")
    ap.add_argument("--out", type=Path, default=Path("data"), help="folder to write to (default: data)")
    fix = ap.add_argument_group("only when the automatic choice is wrong")
    fix.add_argument("--columns", type=column_map, default={}, metavar="OURS=THEIRS,...",
                     help=f"your names for {', '.join(FIELDS)}")
    fix.add_argument("--tables", type=names_list, metavar="A,B", help="database tables to use")
    fix.add_argument("--ticker", help="the ticker, when neither a column nor the file name gives it")
    fix.add_argument("--stamped-at", choices=["open", "close"], default="open",
                     help="whether an intraday bar's time is when it opened or closed (default: open)")
    fix.add_argument("--data-time-zone", metavar="ZONE", help="zone of times stored without one (default: the market's)")
    fix.add_argument("--interval", type=int, metavar="MINUTES", help="intraday bar length")
    fix.add_argument("--time-zone", metavar="ZONE", help="another market's time zone, such as Europe/London")
    fix.add_argument("--session", type=session_hours, metavar="HH:MM-HH:MM", help="another market's hours")
    fix.add_argument("--early-closes", type=Path, metavar="FILE", help="CSV of date,close for another market's short days")
    fix.add_argument("--bad-bars", choices=["drop", "keep"], default="drop",
                     help="bars whose open or close is outside high/low (default: drop)")
    args = ap.parse_args()

    zone, hours = MARKETS[args.market]
    args.time_zone, args.session = args.time_zone or zone, args.session or hours
    for z in filter(None, (args.time_zone, args.data_time_zone)):
        try:
            zoneinfo.ZoneInfo(z)
        except (zoneinfo.ZoneInfoNotFoundError, ValueError):
            ap.error(f"unknown time zone: {z}")
    if args.interval is not None and not 1 <= args.interval <= 390:
        ap.error("--interval must be 1 to 390 minutes")
    if args.start and args.end and args.end < args.start:
        ap.error("--to must not be before --from")
    return args


def earlier_import(out: Path) -> dict:
    """The manifest of what is already in the folder, so another import adds to it."""
    try:
        m = json.loads((out / "manifest.json").read_text())
        if m["format_version"] == VERSION:
            return m
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {"files": [], "problems": {}}


def main() -> int:
    args = parse_args()
    con = duckdb.connect()
    con.execute(f"SET TimeZone = '{args.time_zone}'")
    kinds = make_views(con, args)
    is_us = args.time_zone == "America/New_York" and args.session == (570, 960)
    calendar = args.early_closes or (US_EARLY_CLOSES if is_us else None)
    early = load_early_closes(calendar) if calendar else {}

    union = " UNION ".join(f"SELECT ticker FROM {k}" for k in kinds)
    known = {r[0] for r in con.execute(union).fetchall() if r[0]}
    tickers = sorted({t.translate(str.maketrans("./", "--")) for t in args.tickers or known})
    if missing := [t for t in tickers if t not in known]:
        fail(f"not in the source: {', '.join(missing)}. It has: {', '.join(sorted(known)[:50])}")
    if odd := [t for t in tickers if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,19}", t)]:
        fail(f"tickers may use letters, digits, - and _ (20 at most): {', '.join(odd)}")
    if not tickers:
        fail("the source has no bars")

    interval = 1
    if "intraday" in kinds:
        interval = args.interval or usual_gap(con, "SELECT ticker, ts FROM intraday") // 60_000
        if off := con.execute(f"SELECT count(*) FROM intraday WHERE ts % {interval * 60000} != 0").fetchall()[0][0]:
            fail(f"{off} intraday bars don't start on a {interval}-minute mark; check --interval")
    shift = interval * 60_000 if args.stamped_at == "close" else 0
    keep_range = f"AND {RANGE_OK}" if args.bad_bars == "drop" else ""
    dates, date_params = "", []
    for op, day in ((">=", args.start), ("<=", args.end)):
        if day:
            dates += f" AND to_timestamp(ts / 1000)::DATE {op} ?::DATE"
            date_params.append(day.isoformat())
    problems = {k: find_problems(con, k, tickers, dates, date_params) for k in kinds}

    args.out.mkdir(parents=True, exist_ok=True)
    before = earlier_import(args.out)
    own_daily = {f["ticker"] for f in before["files"] if f["kind"] == "daily" and f.get("from") == "source"}
    files, kept = [], []

    def save(ticker: str, kind: str, tf_sec: int, cols: dict[str, np.ndarray]) -> None:
        path = args.out / f"{ticker}.{kind}.bars"
        n = len(cols["ts"])
        if n == 0:
            return
        cols["session_open"] = np.full(n, args.session[0], dtype=np.int32)
        cols["session_close"] = session_closes(cols["day"], args.session[1], early)
        files.append({
            "ticker": ticker, "kind": kind, "interval_minutes": tf_sec // 60, "bars": n,
            "first_day": int(cols["day"][0]), "last_day": int(cols["day"][-1]),
            "hash": write_bars(path, tf_sec, cols),
            "from": "source" if kind in kinds else "intraday", "time_zone": args.time_zone, "session": list(args.session),
        })

    for ticker in tickers:
        intraday = None
        if "intraday" in kinds:
            intraday = fetch(con, "intraday", ticker, f"{keep_range} {dates}", date_params, shift)
            save(ticker, "intraday", interval * 60, intraday)
        if "daily" in kinds:
            daily = fetch(con, "daily", ticker, f"{keep_range} {dates}", date_params, 0)
            if len(np.unique(daily["day"])) != len(daily["day"]):
                fail(f"{ticker} has more than one daily bar on the same market date")
        elif ticker in own_daily and (args.out / f"{ticker}.daily.bars").is_file():
            kept.append(ticker)  # real daily bars imported earlier are better than built ones
            continue
        else:
            daily = daily_from_intraday(intraday, args.session, early)
        if len(daily["ts"]):
            # Daily sources stamp a bar anywhere in its day; bt wants the moment the session opened.
            daily["ts"] = daily["ts"] + (args.session[0] - daily["minute"].astype(np.int64)) * 60_000
            daily["minute"] = np.full(len(daily["ts"]), args.session[0], dtype=np.int32)
        save(ticker, "daily", 86400, daily)

    new = {(f["ticker"], f["kind"]) for f in files}
    everything = files + [f for f in before["files"] if (f["ticker"], f["kind"]) not in new
                          and (args.out / f"{f['ticker']}.{f['kind']}.bars").is_file()]
    listed = {k: [p for p in before["problems"].get(k, []) if k not in kinds or p["ticker"] not in tickers] + problems.get(k, [])
              for k in ("intraday", "daily")}
    manifest = {
        "format_version": VERSION,
        "files": sorted(everything, key=lambda f: (f["ticker"], f["kind"])),
        "problems": listed,
    }
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=1, allow_nan=False) + "\n")

    if not files:
        fail("no bars were imported; check --from, --to and --tickers")
    days = [d for f in files for d in (f["first_day"], f["last_day"])]
    span = " to ".join(f"{d // 10000}-{d // 100 % 100:02}-{d % 100:02}" for d in (min(days), max(days)))
    done = len({f["ticker"] for f in files})
    print(f"imported {done} ticker{'s' if done > 1 else ''}, {sum(f['bars'] for f in files):,} bars, {span}, into {args.out}/")
    if empty := sorted(set(tickers) - {f["ticker"] for f in files}):
        print(f"no bars in that period for: {', '.join(empty)}")
    if kept:
        print(f"kept the daily bars imported earlier for: {', '.join(kept)}")
    for kind, found in problems.items():
        if found:
            invalid = sum(p["problem"] == "missing_or_invalid_value" for p in found)
            names = ", ".join(sorted({p["ticker"] for p in found}))
            fate = "dropped" if args.bad_bars == "drop" else "kept, except any with missing or invalid values"
            print(f"{len(found)} {kind} bars have problems, {invalid} of them invalid values ({fate}): {names}")
            print("  see manifest.json for each one")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
