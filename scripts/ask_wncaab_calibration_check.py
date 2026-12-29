#!/usr/bin/env python3
"""Held-out check of the women's live-total chances: build the table from half of the games (by id parity), state the chance of finishing over lines around the fair number for the
other half at every 3 minutes of the game, and compare with what happened (overtime counted, as the books settle). Both directions. Offline; prints only."""
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ask_college_calibration_check as C  # noqa: E402
import build_wncaab_spots as B  # noqa: E402
from syndicate.features.scenario import ncaab_totals as NT  # noqa: E402


GAME = 2400
CLOCKS = range(2040, 120, -180)
NBA = False


def items(test, spots):
    out = []
    for g in test:
        tot = g["final_home"] + g["final_away"]
        for sec in CLOCKS:
            e, h, a = B.state_at(g["tl"], GAME - sec)
            score, mg, el = h + a, abs(h - a), GAME / 60 - sec / 60
            base = NT.spots_chance_over(spots, sec / 60, mg, score, el, score + (110 if NBA else 30))
            if not base:
                continue
            fair = round((score + base["mean_to_go"]) * 2) / 2
            for o in C.OFFS:
                line = math.floor(fair) + 0.5 + o
                res = NT.spots_chance_over(spots, sec / 60, mg, score, el, line)
                out.append((res["p"], 1 if tot > line else 0, sec))
    return out


def build(gs):
    if NBA:
        return B.build(B.rows_of(gs, list(range(2760, 0, -60)), 2880), 48.0, 46.0, 2.0, 280)
    return B.build(B.rows_of(gs))


def main():
    global GAME, CLOCKS, NBA
    games = [json.loads(l) for f in sys.argv[1:] if not f.startswith("--") for l in open(f)]
    if "--nba" in sys.argv:
        GAME, CLOCKS, NBA = 2880, range(2760, 120, -180), True
    a = [g for g in games if int(g["id"]) % 2 == 0]
    b = [g for g in games if int(g["id"]) % 2 == 1]
    print("games", len(games), "overtime", sum(g["ot"] for g in games))
    C.report("W-D. HELD OUT: table from %d games, tested on %d others" % (len(a), len(b)), items(b, build(a)))
    C.report("W-E. the other direction: table from %d games, tested on %d others" % (len(b), len(a)), items(a, build(b)))


if __name__ == "__main__":
    main()
