"""Grade the logged 'Our view' rows against final scores.

    ~/venv/bin/python scripts/grade_scenario_views.py --views views_nfl_2026-12-24.jsonl --states state_401873140.jsonl --event-id <grid event id>

Totals only for now (full, h1, h2, q1..q4). A row wins if its side beat the line; a push is dropped. Prints, per market and overall:
rows, win rate, our log loss vs the market's de-vigged log loss on the same rows. Rows from one game are NOT independent; the count
of games is printed so nobody mistakes 30 rows for 30 bets.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path

WINDOW = {"full": (1, 2, 3, 4), "h1": (1, 2), "h2": (3, 4), "q1": (1,), "q2": (2,), "q3": (3,), "q4": (4,)}


def final_scores(states_path):
    """Latest recorded state; a window is graded only once its last quarter is over (see grade())."""
    lines = [json.loads(x) for x in Path(states_path).read_text().splitlines() if x.strip()]
    return lines[-1] if lines else None


def periods_done(rec):
    st = str(rec.get("status"))
    if "Final" in st:
        return 4
    if "Halftime" in st:
        return 2
    p = rec.get("period") or 0
    return max(0, p - 1)


def grade(views, final):
    out = []
    for v in views:
        if v.get("kind") != "total" or v.get("period") not in WINDOW or v.get("line") is None:
            continue
        qs = WINDOW[v["period"]]
        if periods_done(final) < max(qs):
            continue
        h, a = final["home_linescores"], final["away_linescores"]
        if len(h) < max(qs):
            continue
        pts = sum(h[q - 1] + a[q - 1] for q in qs)
        if pts == v["line"]:
            continue
        over = pts > v["line"]
        p_over = v["p"] if v["side"] == "over" else 1 - v["p"]
        mp = v.get("market_p")
        m_over = None if mp is None else (mp if v["side"] == "over" else 1 - mp)
        out.append({"market": v["market"], "event": v["event_id"], "won": (v["side"] == "over") == over, "p_over": p_over, "m_over": m_over, "over": over, "pts": pts, "line": v["line"], "side": v["side"]})
    return out


def ll(p, y):
    p = min(max(p, 1e-4), 1 - 1e-4)
    return -(math.log(p) if y else math.log(1 - p))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--views", required=True); ap.add_argument("--states", required=True); ap.add_argument("--event-id")
    a = ap.parse_args()
    final = final_scores(a.states)
    if not final:
        print("no state recorded yet"); return 1
    views = [json.loads(x) for x in Path(a.views).read_text().splitlines() if x.strip()]
    if a.event_id:
        views = [v for v in views if v["event_id"] == a.event_id]
    g = grade(views, final)
    by = defaultdict(list)
    for r in g:
        by[r["market"]].append(r); by["ALL"].append(r)
    for k, rs in sorted(by.items()):
        wins = sum(r["won"] for r in rs)
        ours = sum(ll(r["p_over"], r["over"]) for r in rs) / len(rs)
        mk = [r for r in rs if r["m_over"] is not None]
        mkt = sum(ll(r["m_over"], r["over"]) for r in mk) / len(mk) if mk else float("nan")
        print(f'{k:12s} rows {len(rs):3d} games {len({r["event"] for r in rs})} win {wins / len(rs) * 100:5.1f}%  our log loss {ours:.3f}  market {mkt:.3f}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
