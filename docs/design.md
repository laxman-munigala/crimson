# Design

```
your data -> importer (Python) -> .bars files -> bt (Blood) -> tables, JSON, HTML
                                                  ^
                                        strategy file (JSON)
```

The importer does the slow, varied work once: reading formats, time zones and calendars, and checking bars. The engine only
reads one simple format, so it has no dependencies and starts in milliseconds.

`bt` is the command of Crimson.

## A run

1. **Load** one ticker's bars and build each timeframe the strategy uses.
2. **Work out indicators**, each distinct one once, in parallel, over whole columns.
3. **Line up** longer timeframes with the strategy's bars, using only bars that have closed.
4. **Evaluate rules** into one true or false column each.
5. **Simulate** in a single pass over the bars, holding at most one position.
6. **Measure** the trades and daily equity.

A sweep does steps 1 to 3 once for all combinations. It then runs steps 4 to 6 for each combination across all cores. That
is why sweeps are fast.

## Decisions

- **JSON rules, with Blood as the way out.** JSON is easy for people and agents to write, check and store. Its rules are
  evaluated a column at a time, so they cost little next to native code.
- **Signals fill at the next open.** The close that made the signal can't also be the price you got.
- **When a bar is ambiguous, take the worse outcome.** The stop wins if one bar reaches both stop and target.
- **Hours are counted from the open.** For US stocks an hourly bar runs 09:30 to 10:30, and the last one ends at 16:00.
- **One account per ticker.** Shared cash needs rules for which signal gets the money. It is left for later.
- **ADR and ATR are different.** ADR is the average of high minus low over 20 days. ATR also counts the gap from the previous
  close, and smooths over 14 bars. Both come in dollars and in percent.

## Source files

| File in `engine/src` | Holds |
|---|---|
| `main` | The command line |
| `spec`, `expr`, `catalog`, `schema` | Reading strategy files, rules, the list of indicators, the JSON Schema |
| `bars`, `indicators` | Loading and grouping bars, indicator formulas |
| `plan`, `custom` | Turning a strategy into columns and signals |
| `sim`, `metrics`, `run` | The simulator, the figures, single runs and sweeps |
| `output`, `report` | Tables, JSON, HTML |

To add an indicator, write its function in `indicators.blood`, describe it in `catalog.blood` and call it in `compute` in
`plan.blood`. Then run `bin/bt schema --out docs/strategy.schema.json` and add a comparison to `validation/`.

## After changing the engine

Run `scripts/validate.sh`. It rebuilds Crimson, runs its tests, and compares its indicators, trades and figures with TA-Lib,
backtesting.py and vectorbt. [validation.md](validation.md) explains what is compared.
