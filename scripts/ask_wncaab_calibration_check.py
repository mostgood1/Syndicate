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


def items(test, spots):
    out = []
    for g in test:
        tot = g["final_home"] + g["final_away"]
        for sec in range(2040, 120, -180):
            e, h, a = B.state_at(g["tl"], 2400 - sec)
            score, mg, el = h + a, abs(h - a), 40 - sec / 60
            base = NT.spots_chance_over(spots, sec / 60, mg, score, el, score + 30)
            if not base:
                continue
            fair = round((score + base["mean_to_go"]) * 2) / 2
            for o in C.OFFS:
                line = math.floor(fair) + 0.5 + o
                res = NT.spots_chance_over(spots, sec / 60, mg, score, el, line)
                out.append((res["p"], 1 if tot > line else 0, sec))
    return out


def main():
    games = [json.loads(l) for l in open(sys.argv[1])]
    a = [g for g in games if int(g["id"]) % 2 == 0]
    b = [g for g in games if int(g["id"]) % 2 == 1]
    print("games", len(games), "overtime", sum(g["ot"] for g in games))
    C.report("W-D. HELD OUT: table from %d games, tested on %d others" % (len(a), len(b)), items(b, B.build(B.rows_of(a))))
    C.report("W-E. the other direction: table from %d games, tested on %d others" % (len(b), len(a)), items(a, B.build(B.rows_of(b))))


if __name__ == "__main__":
    main()
