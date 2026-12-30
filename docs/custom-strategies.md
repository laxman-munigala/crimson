# Strategies in Blood

Use a JSON file when you can. When a rule needs memory or counting, write it in Blood instead. You only write the
signals. Stops, sizing, costs, sessions, metrics, sweeps and reports work the same way.

`streak_reversal` in [engine/src/custom.blood](../engine/src/custom.blood) is a working example. It buys after a number of
lower closes in a row, and [examples/06-custom-streak.json](../examples/06-custom-streak.json) uses it.

## Add your own

This one buys on the first trading day of each month.

1. In `engine/src/custom.blood`, add a function that fills in the signals:

   ```blood
   /// Buy on the first trading day of each month.
   priv fn new_month(input: CustomInput, params: Map<str, f64>) -> Signals fails { BadInput } {
       allow_params(params, [])?
       let day: [i64] = input.bars.day
       let out = no_signals(day.len())
       for i in 1..day.len() { out.long_entry[i] = day[i] / 100 != day[i - 1] / 100 }
       out
   }
   ```

2. In the same file, add its name to `custom_names`, and a line to `custom_signals`:

   ```blood
   pub fn custom_names() -> Vec<str> { ["streak_reversal", "new_month"] }
   ```

   ```blood
   "new_month" => new_month(input, params)?,
   ```

3. Run `scripts/setup.sh` to build it.

4. Use it from a JSON file. `max_bars` makes each trade last five days:

   ```
   {"tickers": ["SPY"], "timeframe": "1d", "custom": {"name": "new_month"}, "max_bars": 5}
   ```

## What a function gets

- `input.bars` has the columns `open`, `high`, `low`, `close`, `volume`, `day` (yyyymmdd), `minute`, `ts` and `close_ts`.
- `input.column("trend")` gives an indicator declared in the JSON file, already lined up with the bars, or `.None`.
- `params` holds the numbers under `custom.params`. They can be `"$name"`, so sweeps work.
- Return `long_entry`, `long_exit`, `short_entry` and `short_exit`, with one value per bar.

**A signal on bar `i` may only read bars up to `i`.** It fills at the open of bar `i + 1`. JSON rules can't look ahead,
but nothing stops Blood code from reading `close[i + 1]`, and results from that are worthless.

## Test it

Add a test to `engine/src/bt_tests.blood`, then run `../.blood/blood test` inside `engine/`. `bt columns` shows your
signals next to the prices.
