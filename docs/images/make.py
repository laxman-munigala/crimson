#!/usr/bin/env python3
"""Draw header.svg and benchmark.svg. The figures come from docs/benchmark.json, saved by validation/benchmark.py.

flow.png is not made here: open flow.excalidraw at excalidraw.com, edit it, and export it as PNG with its background.
"""

import json
from pathlib import Path

HERE = Path(__file__).parent
RED, BG, TEXT, SOFT, OTHER, TRACK = "#dc1f3a", "#0a0a0a", "#f2f2f2", "#a3a3a3", "#8a8a8a", "#262626"
FONT = "ui-monospace,SFMono-Regular,Menlo,Consolas,'DejaVu Sans Mono','Liberation Mono',monospace"


def text(x, y, s, size=16, fill=TEXT, weight=400, anchor="start"):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" text-anchor="{anchor}">{s}</text>'


def svg(name, w, h, label, parts):
    (HERE / name).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{label}" '
        f'font-family="{FONT}">\n<rect width="{w}" height="{h}" rx="12" fill="{BG}"/>\n' + "\n".join(parts) + "\n</svg>\n")


def highlight(x, y, s, size):
    """Dark bold text on a red block. textLength keeps it inside the block in any font."""
    w = len(s) * size * 0.62
    return (f'<rect x="{x}" y="{y - size}" width="{w + size * 0.6:.0f}" height="{size * 1.35:.0f}" fill="{RED}"/>'
            f'<text x="{x + size * 0.3:.0f}" y="{y}" font-size="{size}" fill="{BG}" font-weight="700" textLength="{w:.0f}">{s}</text>')


def seconds(x):
    return f"{x:.2f} s" if x < 10 else f"{x:.1f} s"


def megabytes(x):
    return f"{x:.1f} MB" if x < 10 else f"{int(x + 0.5):,} MB"


def bar(x, y, w, fill):
    w = max(w, 2)
    r = min(4, w / 2)
    return f'<path d="M{x} {y}h{w - r:.1f}q{r} 0 {r} {r}v{16 - 2 * r}q0 {r} -{r} {r}h-{w - r:.1f}z" fill="{fill}"/>'


def main():
    svg("header.svg", 1220, 170, "Crimson, a backtesting framework written in Blood", [
        f'<text x="50" y="104" font-size="66" fill="{RED}" font-weight="700" textLength="280" lengthAdjust="spacingAndGlyphs">crimson</text>',
        text(380, 78, "backtest trading strategies", 28, TEXT, 700), text(380, 116, "on your own data, in milliseconds", 21, SOFT),
        text(1026, 98, "written in", 21, SOFT, 400, "end"), highlight(1040, 98, "blood", 34),
    ])

    d = json.loads((HERE.parent / "benchmark.json").read_text())
    sweep, tools = d["jobs"]["sweep"], ["bt", "vectorbt", "backtesting.py"]
    panels = [("time", "1,000 backtests, start to finish", {t: sweep[t]["whole_seconds"] for t in tools}, seconds),
              ("memory", "most in use at once", {t: sweep[t]["memory_mb"] for t in tools}, megabytes),
              ("size", "on disk, with dependencies", d["size_mb"], megabytes)]
    parts, x0, width = [], 50, 350
    bars = int(next(r["bars"] for r in sweep.values() if r["bars"]))
    parts.append(text(x0, 60, f"1,000 pairs of averages, {bars:,} one-minute bars", 26, TEXT, 700))
    for k, (title, note, values, show) in enumerate(panels):
        x = x0 + k * (width + 35)
        parts += [text(x, 110, title, 24, TEXT, 700), text(x, 138, note, 17, SOFT)]
        for i, t in enumerate(tools):
            y = 172 + i * 62
            full = (width - 10) * values[t] / max(values.values())
            parts += [text(x, y + 10, "Crimson" if t == "bt" else t, 19, TEXT if t == "bt" else SOFT, 700 if t == "bt" else 400),
                      text(x + width - 10, y + 10, show(values[t]), 19, TEXT, 700 if t == "bt" else 400, "end"),
                      bar(x, y + 20, full, RED if t == "bt" else OTHER)]
    m = d["machine"]
    name = m["processor"].replace("(R)", "").replace("(TM)", "")
    parts.append(text(x0, 388, f"{d['ticker']} · {name}, {m['cores']} threads · shorter is better", 17, SOFT))
    told = "; ".join(f"{a}: " + ", ".join(f"{'Crimson' if t == 'bt' else t} {show(v[t])}" for t in tools) for a, _, v, show in panels)
    svg("benchmark.svg", 1220, 420, f"1,000 backtests on {bars:,} bars. {told}", parts)


if __name__ == "__main__":
    main()
