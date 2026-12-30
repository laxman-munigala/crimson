"""Helpers shared by the comparison tests: run bt, and read .bars files without it."""

from __future__ import annotations

import io
import json
import os
import struct
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
BT = os.environ.get("BT", str(ROOT / "bin" / "bt"))
DATA = Path(os.environ.get("BT_TEST_DATA", ROOT / "testdata"))


def run_bt(*args: str, stdin: str | None = None, data: Path = DATA, code: int = 0) -> str:
    done = subprocess.run([BT, *args, "--data", str(data)], input=stdin, capture_output=True, text=True)
    assert done.returncode == code, f"exit {done.returncode}: {done.stderr or done.stdout}"
    return done.stdout


def backtest(strategy: dict, command: str = "run", data: Path = DATA) -> dict:
    return json.loads(run_bt(command, "-", "--json", stdin=json.dumps(strategy), data=data))


def columns(strategy: dict, data: Path = DATA) -> pd.DataFrame:
    """The bars, indicators and signals bt used."""
    text = run_bt("columns", "-", stdin=json.dumps(strategy), data=data)
    return pd.read_csv(io.StringIO(text))


def read_bars(ticker: str, kind: str, data: Path = DATA) -> pd.DataFrame:
    raw = (data / f"{ticker}.{kind}.bars").read_bytes()
    magic, version, _, n = struct.unpack_from("<8sIIQ", raw)
    assert magic == b"BTBARS01" and version == 1
    out, at = {}, 32
    for name, kind_ in [("ts", "<i8"), *((c, "<f8") for c in ("open", "high", "low", "close", "volume")),
                        *((c, "<i4") for c in ("day", "minute", "session_open", "session_close"))]:
        out[name] = np.frombuffer(raw, kind_, n, at)
        at += out[name].nbytes
    assert at == len(raw)
    return pd.DataFrame(out)


def same(ours, theirs, rel: float = 1e-8, least: int = 50) -> None:
    """Equal within a tolerance, with missing values in the same places."""
    a, b = np.asarray(ours, float), np.asarray(theirs, float)
    assert a.shape == b.shape
    assert (np.isnan(a) == np.isnan(b)).all(), "missing values are in different places"
    assert (~np.isnan(a)).sum() >= least, "too few values to compare"
    np.testing.assert_allclose(a, b, rtol=rel, atol=1e-8)
