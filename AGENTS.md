# Guide for AI agents

Crimson tests trading strategies described in JSON. Its command is `bin/bt`. If `bin/bt` is missing, run `scripts/setup.sh`.

1. See what data there is: `bin/bt data --json`. Add `--data testdata` to every command to use the sample data.
2. Read `docs/strategy.schema.json` for every field, indicator and default. `docs/strategy.md` explains how orders fill.
3. Pipe a strategy in and read the figures:

   ```bash
   echo '{"tickers":["SPY"],"timeframe":"1d","indicators":{"ma":{"type":"sma","period":50}},"entry":"close > ma","exit":"close < ma"}' \
     | bin/bt run - --json --summary --data testdata
   ```

4. If the exit code is 2, fix the field in `{"error":{"field","message"}}` and try again. The message lists what is allowed.
5. Drop `--summary` when you need trades and daily equity. `docs/results.md` describes the output.
6. For many parameter values use one `bt sweep`, not many runs. It shares the work and uses all cores.

## Judging a result

- Compare `total_return_percent` with `buy_hold_return_percent`.
- Read `warnings` and `skipped_entries` first. They often mean the strategy isn't doing what you intended.
- Don't trust ratios from a few trades or a few weeks, and don't report `cagr_percent` for short periods.
- After a sweep, judge by `test_metrics` (set `sweep.test_from`). The best row on past data is partly luck.
- Keep costs realistic. Strategies with many trades are sensitive to `slippage_percent`.

- Results are simulated, and Crimson is experimental. Don't present them as financial advice. See `docs/disclaimer.md`.

## Changing the engine

The code is in `engine/src`, and `docs/design.md` says what each file holds. Run `scripts/validate.sh` afterwards.
It compares Crimson with other tools and needs Python 3.12 or newer.
