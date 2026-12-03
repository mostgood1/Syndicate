"""Grade the board's IN-PLAY Suggested rows by how long the priced book's number had sat still.

Lane `inplay-suggested-age` `[2026-12-03]`, area decision-engine, the #861 lead routed 12-02:
in-play rows are flagged Suggested on book prices that have not moved for minutes
(11-29 22:49Z: 99 of 203 Suggested rows in play, 36 with `book_age_seconds` > 300 s).
Every current gate passes them: the live lane allows a book clock up to 900 s, the
observation ceiling reads the SEEN clock (<= 300 s), and the grid's `stale` reads the
seen lag. So the book clock is the one freshness clock nothing on the Suggested path
reads. This asks whether it should.

READ-ONLY. Inputs, both on the fleet data root:
  reports/suggested_set/suggested_set_state.json   graded Suggested rows (grade_suggested_set's
      own grader: pnl at the recorded price, flat 1 unit, no venue fee), keyed per
      (sport, identity, phase); each carries `t`, the recorder sighting it graded.
  reports/intelligence/opportunity_population/<date>__<sport>__partNNN.jsonl
      the recorder; `ba` (book_age_seconds) is joined back on (sport, k, t).
Nothing here re-decides a win or a loss.

Output: one table per sport and pooled, by `ba` band: bets, games, ROI %, market EV %,
95% bootstrap CI on ROI resampled over GAMES. Run under nice 19 on the fleet host.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
from collections import defaultdict

BANDS = ((0, 30, "0-30s"), (30, 120, "31-120s"), (120, 300, "121-300s"),
         (300, 600, "301-600s"), (600, 900, "601-900s"), (900, 1e18, ">900s"))


def band_of(ba):
    if ba is None:
        return "no_clock"
    for lo, hi, name in BANDS:
        if (ba <= hi) and (ba > lo or lo == 0):
            return name
    return ">900s"


def decimal_from_american(px):
    if px is None:
        return None
    px = float(px)
    return 1 + (px / 100.0 if px > 0 else 100.0 / -px)


def load_graded(root, date_from, date_to):
    path = os.path.join(root, "reports", "suggested_set", "suggested_set_state.json")
    with open(path) as fh:
        state = json.load(fh)
    out = []
    for key, entry in (state.get("graded") or {}).items():
        row = (entry or {}).get("row") or {}
        if row.get("phase") != "live":
            continue
        d = str(row.get("date") or "")
        if not (date_from <= d <= date_to):
            continue
        if row.get("pnl") is None:
            continue
        out.append(row)
    return out


def join_ba(root, rows):
    want = defaultdict(set)  # (date, sport) -> {(k, t)}
    for r in rows:
        want[(r["date"], r["sport"])].add((r["k"], r["t"]))
    pop = os.path.join(root, "reports", "intelligence", "opportunity_population")
    names = sorted(os.listdir(pop))
    found = {}
    for (date, sport), keys in sorted(want.items()):
        prefix = f"{date}__{sport}__part"
        for name in names:
            if not (name.startswith(prefix) and name.endswith(".jsonl")):
                continue
            with open(os.path.join(pop, name)) as fh:
                for line in fh:
                    if '"sg": true' not in line and '"sg":true' not in line:
                        continue
                    try:
                        rec = json.loads(line)
                    except ValueError:
                        continue
                    kt = (rec.get("k"), rec.get("t"))
                    if kt in keys:
                        found[(date, sport) + kt] = rec
    return found


def summarise(rows, resamples, seed=7):
    bets = len(rows)
    if not bets:
        return None
    games = defaultdict(list)
    for r in rows:
        games[r["game"]].append(r)
    roi = sum(r["pnl"] for r in rows) / bets
    mev = [r["p_market"] * decimal_from_american(r["px"]) - 1 for r in rows
           if r.get("p_market") is not None and r.get("px") is not None]
    rng = random.Random(seed)
    glist = list(games.values())
    samples = []
    for _ in range(resamples):
        pick = [glist[rng.randrange(len(glist))] for _ in glist]
        n = sum(len(g) for g in pick)
        samples.append(sum(r["pnl"] for g in pick for r in g) / n)
    samples.sort()
    lo = samples[int(0.025 * resamples)]
    hi = samples[int(0.975 * resamples) - 1]
    return {"bets": bets, "games": len(games), "roi_pct": round(100 * roi, 2),
            "market_ev_pct": round(100 * sum(mev) / len(mev), 2) if mev else None,
            "ci95": [round(100 * lo, 2), round(100 * hi, 2)]}


def slice_report(rows, found, how, resamples):
    joined = []
    for r in rows:
        rec = found.get((r["date"], r["sport"], r["k"], r["t"]))
        if rec is None or rec.get("ba") is None:
            continue
        joined.append(dict(r, ba=rec["ba"], bq=rec.get("bq"), bk=rec.get("bk") or r.get("bk"),
                           ev=rec.get("ev") if rec.get("ev") is not None else r.get("ev")))
    evs = sorted(x["ev"] for x in joined if x.get("ev") is not None)
    cuts = (evs[len(evs) // 3], evs[2 * len(evs) // 3]) if evs else (0, 0)

    def label(x):
        if how == "ev":
            ev = x.get("ev")
            if ev is None:
                return "ev?"
            return "ev_low" if ev < cuts[0] else ("ev_mid" if ev < cuts[1] else "ev_high")
        if how == "book":
            return str(x.get("bk") or "?")
        bq = x.get("bq")
        if bq is None:
            return "bq?"
        return "bq2-3" if bq <= 3 else ("bq4-6" if bq <= 6 else "bq7+")

    cells = defaultdict(list)
    for x in joined:
        age = "fresh<=300" if x["ba"] <= 300 else "old>300"
        cells[(age, label(x))].append(x)
        if x["sport"] == "nba":
            cells[("nba " + age, label(x))].append(x)
    if how == "ev":
        print(f"EV tercile cuts (ev_pct): {cuts[0]:.2f} / {cuts[1]:.2f}")
    print(f"{'age|' + how:<34}{'bets':>7}{'games':>7}{'roi%':>8}{'mktEV%':>8}  ci95")
    for key in sorted(cells):
        s = summarise(cells[key], resamples)
        if s["games"] < 30:
            continue
        print(f"{key[0] + '|' + key[1]:<34}{s['bets']:>7}{s['games']:>7}{s['roi_pct']:>8}"
              f"{str(s['market_ev_pct']):>8}  {s['ci95']}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-root", default=os.environ.get("SYNDICATE_DATA_ROOT"))
    ap.add_argument("--from", dest="date_from", default="2026-10-15")
    ap.add_argument("--to", dest="date_to", default="2026-12-02")
    ap.add_argument("--resamples", type=int, default=1000)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--slice", choices=("ev", "book", "bq"),
                    help="lane inplay-fresh-price-loss: split fresh (ba<=300) vs old (ba>300) by EV tercile, "
                         "priced book, or books quoting")
    args = ap.parse_args(argv)
    if not args.data_root:
        sys.exit("--data-root or SYNDICATE_DATA_ROOT is required (the fleet data root)")
    rows = load_graded(args.data_root, args.date_from, args.date_to)
    found = join_ba(args.data_root, rows)
    if args.slice:
        return slice_report(rows, found, args.slice, args.resamples)
    by = defaultdict(list)
    unjoined = 0
    for r in rows:
        rec = found.get((r["date"], r["sport"], r["k"], r["t"]))
        if rec is None:
            unjoined += 1
            continue
        ba = rec.get("ba")
        r = dict(r, ba=ba, gs=rec.get("gs"))
        b = band_of(ba)
        by[("all", b)].append(r)
        by[(r["sport"], b)].append(r)
        by[(r["sport"], "ALL")].append(r)
        by[("all", "ALL")].append(r)
    report = {"window": [args.date_from, args.date_to], "graded_live_rows": len(rows),
              "joined": len(rows) - unjoined, "unjoined": unjoined, "cells": {}}
    order = [n for _, _, n in BANDS] + ["no_clock", "ALL"]
    sports = sorted({s for s, _ in by})
    for sport in ["all"] + [s for s in sports if s != "all"]:
        for b in order:
            if (sport, b) in by:
                report["cells"][f"{sport}|{b}"] = summarise(by[(sport, b)], args.resamples)
    if args.json:
        print(json.dumps(report, indent=1))
        return 0
    print(f"window {args.date_from}..{args.date_to}  graded live Suggested rows {len(rows)}  "
          f"joined to ba {report['joined']}  unjoined {unjoined}")
    print(f"{'sport|band':<22}{'bets':>7}{'games':>7}{'roi%':>8}{'mktEV%':>8}  ci95")
    for key, s in report["cells"].items():
        print(f"{key:<22}{s['bets']:>7}{s['games']:>7}{s['roi_pct']:>8}{str(s['market_ev_pct']):>8}  {s['ci95']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
