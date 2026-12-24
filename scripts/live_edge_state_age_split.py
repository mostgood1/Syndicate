"""Game-state age on live flags, and whether young state beats old state (live-rail owner, 2026-12-24).

READ-ONLY. Betting change: no. Reads the graded flags written by `live_edge_accuracy.py --flags-out`.

STATE AGE = `recorded_at` - `live_state_as_of` (seconds the score data the sim priced was old when the row was written).
Part 1 (descriptive, no outcomes): per sport x market, the distribution of state age on flags (edge >= min, quote <= max).
Part 2 (outcomes): per sport x market, hit - fair for state age < cut vs >= cut, each with a 95% bootstrap CI over GAMES,
plus the contrast. Optional `--time-left` adds a column splitting each arm by share of regulation left (progress).
Only pass flags graded on slates <= 12-21: the 01-05 forward test (`live_edge_prereg_1224_spread_stateage.py`) owns later ones.

    python scripts/live_edge_state_age_split.py --flags flags.jsonl --md-out out.md
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path


def _t(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def state_age(flag):
    a, b = _t(flag.get("recorded_at")), _t(flag.get("live_state_as_of"))
    return None if a is None or b is None else (a - b).total_seconds()


def _pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def _game(f):
    return (f.get("sport"), f.get("event_id") or f.get("espn_event_id"))


def hit_minus_fair(rows, boot, rng):
    """(point pp, lo, hi, games). Bootstrap over games."""
    by = defaultdict(list)
    for f in rows:
        if f.get("hit") is None:
            continue
        by[_game(f)].append((1.0 if f["hit"] else 0.0) - float(f["p_fair_side"]))
    if not by:
        return None
    g = list(by.values())
    tot = lambda gs: 100 * sum(sum(x) for x in gs) / max(1, sum(len(x) for x in gs))  # noqa: E731
    pt = tot(g)
    if len(g) < 5:
        return pt, None, None, len(g)
    ests = sorted(tot([g[rng.randrange(len(g))] for _ in g]) for _ in range(boot))
    return pt, ests[int(0.025 * boot)], ests[int(0.975 * boot) - 1], len(g)


def fmt(r):
    if r is None:
        return "-"
    pt, lo, hi, g = r
    ci = "" if lo is None else f" [{lo:+.1f}, {hi:+.1f}]"
    return f"{pt:+.1f}{ci} ({g}g)"


def left_bucket(f):
    p = f.get("progress")
    if p is None:
        return "?"
    left = 1 - float(p)
    return "left>=50%" if left >= 0.5 else ("left 20-50%" if left >= 0.2 else "left<20%")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--flags", required=True)
    ap.add_argument("--min-edge", type=float, default=3.0)
    ap.add_argument("--max-quote-age", type=float, default=120.0)
    ap.add_argument("--cut", type=float, default=120.0)
    ap.add_argument("--boot", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=20261224)
    ap.add_argument("--time-left", action="store_true")
    ap.add_argument("--md-out", default=None)
    a = ap.parse_args(argv)
    rows = [json.loads(l) for l in open(a.flags, encoding="utf-8") if l.strip()]
    rows = [f for f in rows if f.get("segment") == "full" and abs(float(f.get("edge_pp") or 0)) >= a.min_edge
            and (f.get("quote_age_seconds") is not None and float(f["quote_age_seconds"]) <= a.max_quote_age)]
    cells = defaultdict(list)
    for f in rows:
        cells[(f["sport"], f["market"])].append(f)
    out = [f"# State age on live flags (edge >= {a.min_edge}, quote <= {a.max_quote_age:.0f}s, full game, first sightings)\n",
           "| sport | market | flags | games | median age s | p90 s | share >= 60 s | share >= cut | unknown |", "|---|---|---|---|---|---|---|---|---|"]
    rng = random.Random(a.seed)
    split = ["\n## hit - fair (pp), young vs old state, CI over games\n",
             f"| sport | market | young (< {a.cut:.0f}s) | old (>= {a.cut:.0f}s) | young - old |", "|---|---|---|---|---|"]
    tl = ["\n## by time left x state age (hit - fair pp)\n", "| sport | market | time left | young | old |", "|---|---|---|---|---|"]
    for (sp, mk), fl in sorted(cells.items()):
        ages = [(state_age(f), f) for f in fl]
        known = [(x, f) for x, f in ages if x is not None]
        xs = [x for x, _ in known]
        if not xs:
            out.append(f"| {sp} | {mk} | {len(fl)} | - | - | - | - | - | {len(fl)} |")
            continue
        out.append(f"| {sp} | {mk} | {len(fl)} | {len({_game(f) for f in fl})} | {statistics.median(xs):.0f} | {_pct(xs, .9):.0f} | "
                   f"{sum(x >= 60 for x in xs) / len(xs):.0%} | {sum(x >= a.cut for x in xs) / len(xs):.0%} | {len(fl) - len(xs)} |")
        y = [f for x, f in known if x < a.cut]
        o = [f for x, f in known if x >= a.cut]
        ry, ro = hit_minus_fair(y, a.boot, rng), hit_minus_fair(o, a.boot, rng)
        d = "-" if not ry or not ro else f"{ry[0] - ro[0]:+.1f}"
        split.append(f"| {sp} | {mk} | {fmt(ry)}, n={len(y)} | {fmt(ro)}, n={len(o)} | {d} |")
        if a.time_left:
            for b in ("left>=50%", "left 20-50%", "left<20%"):
                yy = [f for f in y if left_bucket(f) == b]
                oo = [f for f in o if left_bucket(f) == b]
                tl.append(f"| {sp} | {mk} | {b} | {fmt(hit_minus_fair(yy, a.boot, rng))} n={len(yy)} | {fmt(hit_minus_fair(oo, a.boot, rng))} n={len(oo)} |")
    text = "\n".join(out + split + (tl if a.time_left else [])) + "\n"
    print(text)
    if a.md_out:
        Path(a.md_out).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
