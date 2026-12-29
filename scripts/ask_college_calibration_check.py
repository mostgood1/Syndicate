#!/usr/bin/env python3
"""Offline check of the college live-total chances Ask states: do games finish over a line as often as the table said they would?
Reads a CSV of past second-half spots (game_id, spot_clock_s, home_score, away_score, margin_abs, total_at_spot, rem_points, conference_game) and the deployed table
(syndicate/features/scenario/ncaab_totals_model_v1.json). Two reads: (A) the deployed table on every row; (B) HELD OUT: a table rebuilt from half the GAMES (by game id parity) tested on the other half.
Lines tried per spot: the table's own fair total moved by -8, -4, 0, +4, +8 points (the half-point lines books post). Writes nothing; prints. Not a bet test: prices are not in the file."""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.scenario import ncaab_totals as NT  # noqa: E402

OFFS = (-8, -4, 0, 4, 8)


def phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def deployed(model, r):
    mins = float(r["spot_clock_s"]) / 60
    cell = NT.lookup(model, "game_total_from_h2", mins, float(r["margin_abs"]), None, "CONF" if r["conference_game"] == "True" else "NONCONF")
    if not cell:
        return None
    score = float(r["total_at_spot"])
    shift = NT.pace_shift(cell, score, 40.0 - mins, mins)
    return score, cell["mean"] + shift, cell["sd"] or 8.0


def rebuild(rows):
    acc = defaultdict(list)
    for r in rows:
        acc[(int(r["spot_clock_s"]) // 60, NT.margin_band(float(r["margin_abs"])))].append(float(r["rem_points"]))
    tab = {}
    for k, v in acc.items():
        if len(v) >= 30:
            m = sum(v) / len(v)
            tab[k] = (m, (sum((x - m) ** 2 for x in v) / len(v)) ** 0.5)
    return tab


def held(tab, r):
    k = (int(r["spot_clock_s"]) // 60, NT.margin_band(float(r["margin_abs"])))
    if k not in tab:
        return None
    return float(r["total_at_spot"]), tab[k][0], tab[k][1]


def report(name, items):
    print(f"\n{name}: {len(items)} line questions")
    bins = defaultdict(lambda: [0, 0.0, 0])
    brier = 0.0
    for p, y, _ in items:
        b = min(9, int(p * 10))
        bins[b][0] += 1
        bins[b][1] += p
        bins[b][2] += y
        brier += (p - y) ** 2
    for b in sorted(bins):
        n, sp, hit = bins[b]
        se = (max(hit / n * (1 - hit / n), 0.0001) / n) ** 0.5
        print(f"  said {b * 10:2d}-{b * 10 + 10:3d}%  n={n:6d}  mean said {sp / n * 100:5.1f}%  happened {hit / n * 100:5.1f}%  (+-{1.96 * se * 100:.1f})")
    print(f"  Brier {brier / len(items):.4f}")
    for lab, f in (("last 3 min", lambda t: t <= 180), ("3 to 6 min", lambda t: 180 < t <= 360), ("6 to 10 min", lambda t: t > 360)):
        sub = [(p, y) for p, y, t in items if f(t)]
        if sub:
            print(f"  {lab}: n={len(sub)}  said {sum(p for p, _ in sub) / len(sub) * 100:.1f}%  happened {sum(y for _, y in sub) / len(sub) * 100:.1f}%")
    close = [(p, y) for p, y, t in items if t[1]] if False else []


def run(rows, fn):
    items = []
    for r in rows:
        g = fn(r)
        if not g:
            continue
        score, to_go, sd = g
        fair = round((score + to_go) * 2) / 2
        for o in OFFS:
            line = math.floor(fair) + 0.5 + o
            p = 1 - phi((line - score - to_go) / sd)
            y = 1 if score + float(r["rem_points"]) > line else 0
            items.append((p, y, int(r["spot_clock_s"])))
    return items


def emp_items(rows, spots):
    items = []
    for r in rows:
        sec = int(r["spot_clock_s"])
        score, el, mg = float(r["total_at_spot"]), 40.0 - sec / 60.0, float(r["margin_abs"])
        base = NT.spots_chance_over(spots, sec / 60.0, mg, score, el, score + 20)
        if not base:
            continue
        fair = round((score + base["mean_to_go"]) * 2) / 2
        for o in OFFS:
            line = math.floor(fair) + 0.5 + o
            res = NT.spots_chance_over(spots, sec / 60.0, mg, score, el, line)
            items.append((res["p"], 1 if score + float(r["rem_points"]) > line else 0, sec))
    return items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--model", default="syndicate/features/scenario/ncaab_totals_model_v1.json")
    ap.add_argument("--close-only", action="store_true", help="only spots with a margin of 5 or less")
    a = ap.parse_args()
    rows = list(csv.DictReader(open(a.csv)))
    if a.close_only:
        rows = [r for r in rows if float(r["margin_abs"]) <= 5]
    model = json.load(open(a.model))
    report("A. deployed table, all rows", run(rows, lambda r: deployed(model, r)))
    train = [r for r in rows if int(r["game_id"]) % 2 == 0]
    test = [r for r in rows if int(r["game_id"]) % 2 == 1]
    tab = rebuild(train)
    report(f"B. HELD OUT: table from {len({r['game_id'] for r in train})} games, tested on {len({r['game_id'] for r in test})} other games", run(test, lambda r: held(tab, r)))
    report("C. deployed table on the held-out half only", run(test, lambda r: deployed(model, r)))
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build_ncaab_spots as B
    spots_train = B.build(train)
    report("D. HELD OUT, the share-of-past-games method (what Ask now states): built on one half of the games, tested on the other half", emp_items(test, spots_train))
    report("E. the same method built on the other half, tested on this half", emp_items(train, B.build(test)))


if __name__ == "__main__":
    main()
