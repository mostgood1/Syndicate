#!/usr/bin/env python3
"""Replay the 5-point 'our number vs the market' alert (syndicate/features/scenario/gap_alerts.py) over saved nights: our number from live_evidence/<sport>/<date>.jsonl (same record as the score and clock),
the market from the saved quote log. Prints how many alerts would have fired per league and per hour. Read-only; reads files you point it at.
    python scripts/replay_gap_alerts.py --evidence DIR/live_evidence --quotes DIR_WITH q_<sport>_<MM-DD>.jsonl --days 12-29,12-30,12-31
Two market readings: strict = a line counts only when it changed within 120 s of the check (the quote log writes only changes); lenient = a line counts as re-checked while it is the book's newest line and under 10 minutes old
(closer to what the live lines file does, which re-checks every pull). The real job lies between the two."""
from __future__ import annotations

import argparse
import collections
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.scenario import gap_alerts as GA  # noqa: E402

LEAGUE = {"nba": "nbalive", "ncaab": "ncaamb", "wncaab": "ncaaw"}


def ts(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()


def load_quotes(path, names):
    """{(home, away): {book: [(captured, changed, line, over, under)]}} for full-game totals of the named games."""
    out = collections.defaultdict(lambda: collections.defaultdict(dict))
    with open(path, encoding="utf-8") as f:
        for ln in f:
            if '"totals"' not in ln or '"full"' not in ln:
                continue
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            k = (r.get("home_team"), r.get("away_team"))
            if k not in names or r.get("market") != "totals" or r.get("segment") != "full" or r.get("line") is None or not r.get("book_updated_at"):
                continue
            side = r.get("selection")
            if side not in ("over", "under"):
                continue
            try:
                ch = ts(r["book_updated_at"].replace(" ", "T"))
                cap = ts(r["captured_at"])
            except ValueError:
                continue
            out[k][str(r["bookmaker"]).lower()].setdefault((cap, float(r["line"])), {"changed": ch})[side] = r["price"]
    return out


def rows_at(book_hist, t, mode):
    rows = []
    for book, hist in book_hist.items():
        past = sorted((c, ln, d) for (c, ln), d in hist.items() if c <= t)
        if not past:
            continue
        cap, line, d = past[-1]
        age = t - d["changed"]
        if mode == "strict":
            seen = None
        else:
            seen = 60.0 if age <= 600 else None
        rows.append({"book": book, "line": line, "over": d.get("over"), "under": d.get("under"), "age_s": round(age), "seen_age_s": seen, "gone": False})
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--evidence", required=True)
    ap.add_argument("--quotes", required=True)
    ap.add_argument("--days", default="12-29,12-30,12-31")
    ap.add_argument("--provider", default="resim")
    ap.add_argument("--gap", type=float, default=GA.GAP_MIN, help="threshold to try (the registered one is 5)")
    ap.add_argument("--modes", default="strict,lenient")
    a = ap.parse_args()
    GA.GAP_MIN = a.gap
    for mode in a.modes.split(","):
        tally = collections.Counter()
        hours = collections.defaultdict(set)
        examples = []
        for day in a.days.split(","):
            for sport in ("nba", "ncaab", "wncaab"):
                p = Path(a.evidence) / sport / f"2026-{day}.jsonl"
                qp = Path(a.quotes) / (f"q_{sport}_{day}.jsonl" if sport != "wncaab" else f"w12{day[-2:]}.jsonl")
                if not p.exists() or not qp.exists():
                    continue
                recs = [json.loads(l) for l in p.open()]
                recs = [r for r in recs if r.get("source") == "live_resim" and r.get("state")]
                names = {(r["home_name"], r["away_name"]) for r in recs}
                quotes = load_quotes(qp, names)
                fired = set()
                for r in sorted(recs, key=lambda r: r["observed_at"]):
                    t = ts(r["observed_at"])
                    hours[sport].add(datetime.fromtimestamp(t).strftime("%Y-%m-%d %H") + "Z")
                    got = GA.PROVIDERS[a.provider](r, "g")
                    if not got:
                        continue
                    st = r["state"]
                    item = {"sport": sport, "league": LEAGUE[sport], "id": r["event_id"], "away": r["away_name"], "home": r["home_name"], "away_pts": st.get("awayScore"), "home_pts": st.get("homeScore"),
                            "clock": f"{st.get('period')}/{int(st.get('clockSeconds') or 0)}", "state": st, "seg": "g", "ours": got[0], "ours_label": got[1],
                            "rows": rows_at(quotes.get((r["home_name"], r["away_name"]), {}), t, mode)}
                    al = GA.alert_for(item, t)
                    if al and al["key"] not in fired:
                        fired.add(al["key"])
                        tally[(day, sport)] += 1
                        if len(examples) < 6:
                            examples.append((day, sport, item["away"], item["home"], item["clock"], round(got[0], 1), al["line"], al["primary"]))
        print(f"== {mode} market reading, provider {a.provider}, full game, gap {a.gap:g}")
        for sport in ("nba", "ncaab", "wncaab"):
            tot = sum(v for (d, s), v in tally.items() if s == sport)
            hrs = len(hours[sport])
            per_day = {d: tally.get((d, sport), 0) for d in a.days.split(",")}
            print(f"  {sport:7s} alerts {tot:4d} over {hrs:3d} hours with live games = {tot / hrs if hrs else 0:.2f}/hour   by day {per_day}")
        for e in examples:
            print("   e.g.", e)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
