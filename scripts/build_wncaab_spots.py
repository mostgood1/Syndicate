#!/usr/bin/env python3
"""Builds the women's college live-total table: for each minute of a regulation game (from 35:00 down to 1:00 left, every 60 seconds) and lead band, the count of past games by
points still to come to the end of the game (overtime INCLUDED, as the books settle). Input: the JSON-lines file scripts/fetch_wncaab_scores_timeline.py writes. Output: a spots file in the
same form as the men's (ncaab_spots_v1.json), read by ncaab_totals.spots_chance_over. Offline; run by hand."""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.scenario import ncaab_totals as NT  # noqa: E402

MAXPTS = 90
CLOCKS = list(range(2100, 0, -60))        # seconds left in the game: 35:00 .. 1:00


def state_at(tl, e):
    best = tl[0]
    for x in tl:
        if x[0] <= e:
            best = x
        else:
            break
    return best


def rows_of(games, clocks=CLOCKS):
    for g in games:
        tot = g["final_home"] + g["final_away"]
        for sec in clocks:
            e, h, a = state_at(g["tl"], 2400 - sec)
            yield {"game_id": g["id"], "spot_clock_s": sec, "margin_abs": abs(h - a), "total_at_spot": h + a, "rem_points": tot - (h + a)}


def build(rows) -> dict:
    cells = defaultdict(list)
    for r in rows:
        cells[(int(r["spot_clock_s"]), NT.margin_band(float(r["margin_abs"])))].append((float(r["rem_points"]), float(r["total_at_spot"])))
    out = {}
    for (sec, band), v in sorted(cells.items()):
        if len(v) < 30:
            continue
        elapsed = 40.0 - sec / 60.0
        n = len(v)
        hist = [0] * (MAXPTS + 1)
        for x, _ in v:
            hist[min(MAXPTS, int(round(x)))] += 1
        mr = sum(x for x, _ in v) / n
        out.setdefault(str(sec), {})[band] = {"n": n, "mean": round(mr, 2), "co": 0.0, "b": 0.0, "hist": hist}
    return {"v": 1, "max_mins": 35.0, "min_elapsed": 5.0, "source": "women's college, ESPN public play feeds", "cells": out}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("timelines")
    ap.add_argument("--out", default="syndicate/features/scenario/wncaab_spots_v1.json")
    a = ap.parse_args()
    games = [json.loads(l) for l in open(a.timelines)]
    doc = build(rows_of(games))
    doc["games"] = len(games)
    doc["overtime_games"] = sum(1 for g in games if g["ot"])
    Path(a.out).write_text(json.dumps(doc, separators=(",", ":")))
    print("games", len(games), "ot", doc["overtime_games"], "cells", sum(len(v) for v in doc["cells"].values()), "->", a.out)


if __name__ == "__main__":
    main()
