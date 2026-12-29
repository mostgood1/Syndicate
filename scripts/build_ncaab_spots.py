#!/usr/bin/env python3
"""Builds the compact second-half 'spots' table the college live-total chances come from: for each clock (10:00 down to 1:00 left) and margin band, the count of past games
by points still to come to the end of the game (overtime included), plus the pace fit. Input: a CSV with game_id, spot_clock_s, margin_abs, total_at_spot, rem_points
(the 2025-26 men's regular-season file). Output: JSON next to the code. Offline; run by hand. Games with an even game id can be kept out with --holdout-even (for the check)."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.scenario import ncaab_totals as NT  # noqa: E402

MAXPTS = 90


def build(rows) -> dict:
    cells = defaultdict(list)
    for r in rows:
        sec = int(r["spot_clock_s"])
        cells[(sec, NT.margin_band(float(r["margin_abs"])))].append((float(r["rem_points"]), float(r["total_at_spot"])))
    out = {}
    for (sec, band), v in sorted(cells.items()):
        if len(v) < 30:
            continue
        elapsed = 40.0 - sec / 60.0
        rem = [min(MAXPTS, int(round(x))) for x, _ in v]
        co = [t / elapsed * (sec / 60.0) for _, t in v]
        n = len(v)
        mr, mc = sum(x for x, _ in v) / n, sum(co) / n
        sxx = sum((c - mc) ** 2 for c in co)
        b = sum((c - mc) * (x - mr) for c, (x, _) in zip(co, v)) / sxx if sxx else 0.0
        hist = [0] * (MAXPTS + 1)
        for x in rem:
            hist[x] += 1
        out.setdefault(str(sec), {})[band] = {"n": n, "mean": round(mr, 2), "co": round(mc, 2), "b": round(b, 3), "hist": hist}
    return {"v": 1, "source": "men's college 2025-26 regular season, second-half spots", "contract": "cells[seconds_left][margin band] = {n, mean points to come incl. overtime, co = mean pace-only count, b = slope of points to come on it, hist[k] = games with k points to come}", "cells": out}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--out", default="syndicate/features/scenario/ncaab_spots_v1.json")
    a = ap.parse_args()
    rows = list(csv.DictReader(open(a.csv)))
    doc = build(rows)
    doc["games"] = len({r["game_id"] for r in rows})
    Path(a.out).write_text(json.dumps(doc, separators=(",", ":")))
    print("cells", sum(len(v) for v in doc["cells"].values()), "games", doc["games"], "->", a.out)


if __name__ == "__main__":
    main()
