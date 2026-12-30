"""The command line, the schema and the example strategies."""

import json
import re
import shutil
import subprocess
import sys

import jsonschema
import pytest

from common import ROOT, backtest, run_bt

EXAMPLES = sorted((ROOT / "examples").glob("*.json"))
SCHEMA = ROOT / "docs" / "strategy.schema.json"
SWEEP = {"tickers": ["SPY"], "timeframe": "1d", "params": {"x": 1}, "entry": "close > $x", "sweep": {"params": {"x": [1, 2]}}}
OK = {"tickers": ["SPY"], "timeframe": "1d", "entry": "close > open"}


@pytest.fixture(scope="module")
def validator():
    schema = json.loads(SCHEMA.read_text())
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(schema)


def test_schema_file_is_current():
    assert SCHEMA.read_text() == run_bt("schema"), "run: bin/bt schema --out docs/strategy.schema.json"


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_examples_run(path, validator):
    strategy = json.loads(path.read_text())
    validator.validate(strategy)
    run_bt("check", str(path))
    result = json.loads(run_bt("run", str(path), "--json"))
    assert sum(r["metrics"]["trades"] for r in result["results"]) > 0
    assert not any(r["warnings"] for r in result["results"])
    if "sweep" in strategy:
        assert json.loads(run_bt("sweep", str(path), "--json"))["rows"]


def test_strategies_in_the_docs_are_valid(validator):
    found = 0
    for doc in [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]:
        for block in re.findall(r"```json\n(.*?)```", doc.read_text(), re.S):
            value = json.loads(block)
            if "timeframe" in value:
                found += 1
                validator.validate(value)
                run_bt("check", "-", "--json", stdin=block)
    assert found >= 2


@pytest.mark.parametrize("change,field", [
    ({"timeframe": "2d"}, "timeframe"), ({"entry": "close > foo"}, "entry"), ({"stop": {"percent": -1}}, "stop.percent"),
    ({"tickers": ["NOPE"]}, "tickers"), ({"typo": 1}, "typo"), ({"size": {"shares": 1, "dollars": 5}}, "size"),
    ({"indicators": {"x": {"type": "ema", "length": 5}}}, "indicators.x.length"), ({"max_bars": 1.5}, "max_bars"),
])
def test_errors_name_the_field(change, field):
    out = json.loads(run_bt("run", "-", "--json", stdin=json.dumps({**OK, **change}), code=2))
    assert out["error"]["field"] == field and out["error"]["message"]


def test_missing_and_empty_data_folders_say_how_to_import(tmp_path):
    every = {**OK, "tickers": ["*"]}
    for folder, part in ((tmp_path / "gone", "there is no folder"), (tmp_path, "has no imported prices")):
        for args, strategy in ((("run", "-"), OK), (("run", "-"), every), (("sweep", "-"), SWEEP), (("data",), OK)):
            out = json.loads(run_bt(*args, "--json", stdin=json.dumps(strategy), data=folder, code=2))["error"]
            assert out["field"] == "data" and part in out["message"] and "scripts/import.sh" in out["message"]


def test_errors_without_json_and_for_missing_files():
    run_bt("run", "/no/such/file.json", code=1)
    run_bt("run", "-", stdin="{", code=2)
    run_bt("nonsense", code=2)
    run_bt("run", str(EXAMPLES[0]), "--param", "zzz=1", code=2)


def test_param_and_ticker_options():
    a = json.loads(run_bt("run", str(EXAMPLES[0]), "--param", "fast=5", "--ticker", "NVDA", "--json", "--summary"))
    assert a["params"]["fast"] == 5 and a["results"][0]["ticker"] == "NVDA"
    assert "trades" not in a["results"][0]


def test_a_single_run_of_a_sweep_file_says_so():
    text = run_bt("run", str(EXAMPLES[6]), "--param", "fast=9", "--param", "slow=21")
    assert "One backtest with fast 9, slow 21." in text
    # The command it shows has to work as printed.
    command = next(line for line in text.splitlines() if line.startswith("  bin/bt sweep "))
    done = subprocess.run(command, shell=True, cwd=ROOT, capture_output=True, text=True)
    assert "1000 combinations" in done.stdout
    odd = run_bt("run", str(EXAMPLES[4]), "--ticker", "*", "--from", "2024-01-02")
    assert "--ticker '*' --from 2024-01-02" in odd
    plain = run_bt("run", "-", stdin=json.dumps(OK))
    assert "One backtest" not in plain and "sweep" not in plain


def test_timeframe_option_matches_an_edited_file():
    path = EXAMPLES[6]
    edited = json.dumps({**json.loads(path.read_text()), "timeframe": "5m"})
    for command in ("run", "sweep"):
        a = json.loads(run_bt(command, str(path), "--timeframe", "5m", "--json"))
        b = json.loads(run_bt(command, "-", "--json", stdin=edited))
        assert a["timeframe"] == b["timeframe"] == "5m"
        assert a["strategy"]["timeframe"] == "1m"
        key = "results" if command == "run" else "rows"
        assert a[key] == b[key]
    text = run_bt("run", str(path), "--timeframe", "5m")
    assert "(5m)" in text and "--timeframe 5m" in text


def test_from_and_to_options():
    path = str(EXAMPLES[0])
    want = {**json.loads(EXAMPLES[0].read_text()), "from": "2025-01-02", "to": "2025-12-31"}
    got = json.loads(run_bt("run", path, "--from", "2025-01-02", "--to", "2025-12-31", "--json"))
    assert got["results"] == backtest(want)["results"]
    sweep = json.loads(EXAMPLES[4].read_text())
    a = json.loads(run_bt("sweep", str(EXAMPLES[4]), "--from", "2024-06-03", "--ticker", "SPY", "--json"))
    assert a["from"] == "2024-06-03"
    assert a["rows"] == backtest({**sweep, "tickers": ["SPY"], "from": "2024-06-03"}, "sweep")["rows"]
    run_bt("run", path, "--from", "2025-13-01", code=2)
    run_bt("run", path, "--from", "2025-02-01", "--to", "2025-01-01", code=2)


def test_same_input_gives_the_same_bytes():
    for command, path in (("run", EXAMPLES[2]), ("sweep", EXAMPLES[4])):
        assert run_bt(command, str(path), "--json") == run_bt(command, str(path), "--json")


def test_a_sweep_row_equals_a_single_run():
    path = str(EXAMPLES[4])
    row = json.loads(run_bt("sweep", path, "--json"))["rows"][0]
    s = json.loads(open(path).read())
    s["params"] = row["params"]
    s["to"] = "2025-12-31"
    assert backtest(s)["combined"]["metrics"] == row["metrics"]


@pytest.mark.parametrize("tf", ["1d", "1w", "390m"])
def test_periods_longer_than_the_data(tf):
    inds = {"sma": {}, "ema": {}, "rsi": {}, "atr": {}, "roc": {}, "bbands": {}, "highest": {}, "lowest": {}, "stochastic": {},
            "average_volume": {}, "relative_volume": {}, "atr_percent": {}, "adr": {}, "adr_percent": {}}
    s = {**OK, "timeframe": tf, "indicators": {f"x{i}": {"type": k, "period": 5000} for i, k in enumerate(inds)}}
    s["indicators"]["m"] = {"type": "macd", "slow": 5000}
    assert len(backtest(s)["results"][0]["warnings"]) == len(inds) + 1


def test_report_holds_the_result_and_cannot_be_escaped(tmp_path):
    s = {**OK, "name": "</script><script>alert(1)</script>"}
    result = tmp_path / "r.json"
    result.write_text(run_bt("run", "-", "--json", stdin=json.dumps(s)))
    page = run_bt("report", str(result))
    assert page.count("<script") == 2 and "https://" not in page.replace("https://json-schema.org", "")


def test_backtest_script_keeps_the_strategy_and_every_variation(tmp_path):
    for part in ("bin/bt", "scripts/backtest.sh"):
        (tmp_path / part).parent.mkdir()
        shutil.copy(ROOT / part, tmp_path / part)
    shutil.copytree(ROOT / "testdata", tmp_path / "testdata")
    results = tmp_path / "results"
    results.mkdir()
    strategy = results / "x.json"  # a strategy kept in the folder the script writes to
    strategy.write_text(json.dumps({**OK, "params": {"a": 1}}))

    def run(*args, path=strategy, code=0):
        done = subprocess.run([str(tmp_path / "scripts" / "backtest.sh"), str(path), *args], capture_output=True, text=True)
        assert done.returncode == code, done.stderr
        return done.stderr

    before = strategy.read_text()
    variations = [(), ("--ticker", "TSLA"), ("--ticker", "*"), ("--from", "2026-01-01"), ("--param", "a=2"),
                  ("--param", "a=3"), ("--data", str(tmp_path / "testdata")), ("--param", "a=1." + "0" * 300)]
    for v in variations:
        run(*v)
    run()  # the same command replaces its own files
    assert strategy.read_text() == before
    names = {p.name for p in results.iterdir()}
    assert len(names) == 1 + 2 * len(variations)
    assert {"x.result.json", "x.html", "x-ticker-TSLA.html", "x-ticker-all.html", "x-from-2026-01-01.html", "x-param-a=2.html"} <= names

    other = results / "y.result.json"  # not something the script saved
    other.write_text("mine")
    (tmp_path / "y.json").write_text(before)
    assert "left alone" in run(path=tmp_path / "y.json", code=2)
    assert other.read_text() == "mine"


def test_benchmark_explains_what_is_missing(tmp_path):
    def run(*args):
        return subprocess.run([sys.executable, str(ROOT / "validation" / "benchmark.py"), "--tools", "bt", "--runs", "1", *args],
                              capture_output=True, text=True)

    for args, part in ((("--data", str(tmp_path / "gone")), "no intraday bars at all"),
                       (("--data", str(ROOT / "testdata"), "--ticker", "QQQ"), "It has: NVDA, SPY, TSLA")):
        done = run(*args)
        assert done.returncode == 1 and part in done.stderr and "scripts/import.sh" in done.stderr
    (tmp_path / "SPY.intraday.bars").write_bytes(b"broken")
    done = run("--data", str(tmp_path))
    assert "error from bt: data:" in done.stderr and "Traceback" not in done.stderr
    assert "1,000 pairs of averages, SPY" in run().stdout
