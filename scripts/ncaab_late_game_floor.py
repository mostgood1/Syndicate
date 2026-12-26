"""FLOOR read for the men's NCAAB 5:00-left spot (prereg_2026-12-26_ncaab_totals_timing.md, rules B1 and B2). Play-by-play only, no prices.

Q1, "is it true on the floor": for each game in the 2025-26 ESPN corpus, at the first play of period 2 with <= 300 s left, how many points were
scored in the REST OF REGULATION vs the clock-alone expectation (points per second since tip x seconds left)? Sliced by margin and by bonus state.
Read only. `python scripts/ncaab_late_game_floor.py --corpus pbp_corpus_2026.jsonl.gz`. Games, not plays, are the unit; intervals are game-clustered bootstrap.
"""
from __future__ import annotations

import argparse
import gzip
import json
import random
import statistics as S
from collections import defaultdict

FOUL, FT = 519, 540
SPOT = 300.0


def games(path):
    for line in gzip.open(path, "rt"):
        d = json.loads(line)
        cols = d["plays_cols"]
        ix = {c: i for i, c in enumerate(cols)}
        yield d, ix


def spot_row(d, ix, spot_s=SPOT):
    """First period-2 play with clock <= spot_s; returns (index, play)."""
    pl = d["plays"]
    for i, p in enumerate(pl):
        if p[ix["period"]] == 2 and p[ix["clock"]] <= spot_s:
            return i, p
    return None, None


def build(path, spot_s=SPOT):
    rows = []
    for d, ix in games(path):
        pl = d["plays"]
        i, p = spot_row(d, ix, spot_s)
        if p is None or i == 0:
            continue
        prev = pl[i - 1]  # the state just before the spot play = score at "spot_s left"
        if prev[ix["period"]] != 2:
            continue
        h, a, r = prev[ix["home"]], prev[ix["away"]], float(prev[ix["clock"]])
        r = max(r, spot_s)
        ends = [q for q in pl if q[ix["period"]] == 2]
        if not ends:
            continue
        hf, af = ends[-1][ix["home"]], ends[-1][ix["away"]]
        ot = any(q[ix["period"]] >= 3 for q in pl)
        if not d["check"].get("pbp_final_matches"):
            continue
        elapsed = 2400.0 - r
        if elapsed <= 0:
            continue
        fouls = {"h": 0, "a": 0}
        for q in pl[:i]:
            if q[ix["period"]] == 2 and q[ix["type"]] == FOUL and q[ix["team"]] in fouls:
                fouls[q[ix["team"]]] += 1
        rows.append({"id": d["game_id"], "margin": abs(h - a), "pts_spot": h + a, "to_go": (hf + af) - (h + a), "secs": r,
                     "clock_only": (h + a) / elapsed * r, "ot": ot, "fh": fouls["h"], "fa": fouls["a"],
                     "lead": "h" if h > a else ("a" if a > h else "t")})
    return rows


def boot(vals, n=2000, seed=20261226):
    rnd = random.Random(seed)
    k = len(vals)
    ms = sorted(S.fmean(rnd.choices(vals, k=k)) for _ in range(n))
    return ms[int(0.025 * n)], ms[int(0.975 * n)]


def cell(name, rows):
    if len(rows) < 2:
        return f"{name:<34} n={len(rows)}"
    diff = [r["to_go"] - r["clock_only"] for r in rows]
    lo, hi = boot(diff)
    pm = S.fmean(r["to_go"] / (r["secs"] / 60.0) for r in rows)
    return (f"{name:<34} games {len(rows):>5}  actual {S.fmean(r['to_go'] for r in rows):6.2f}  clock-only {S.fmean(r['clock_only'] for r in rows):6.2f}"
            f"  diff {S.fmean(diff):+6.2f} [{lo:+.2f}, {hi:+.2f}]  pts/min {pm:5.2f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    a = ap.parse_args()
    rows = build(a.corpus)
    print(f"games with a 5:00 spot: {len(rows)}; reached OT: {sum(r['ot'] for r in rows)}")
    print(cell("ALL", rows))
    print("-- margin bands")
    for lo_, hi_ in ((0, 2), (3, 5), (6, 9), (10, 14), (15, 19), (20, 99)):
        print(cell(f"margin {lo_}-{hi_}", [r for r in rows if lo_ <= r["margin"] <= hi_]))
    allrate = S.fmean(r["to_go"] / (r["secs"] / 60.0) for r in rows)
    print(f"-- blowout cut-off rule: smallest M in (12,15,18,20) with next-5:00 pts/min >=15% below all-game average {allrate:.3f} (limit {allrate*0.85:.3f})")
    chosen = None
    for m in (12, 15, 18, 20):
        sel = [r for r in rows if r["margin"] >= m]
        if not sel:
            continue
        rate = S.fmean(r["to_go"] / (r["secs"] / 60.0) for r in sel)
        ok = rate <= allrate * 0.85
        print(f"  M={m}: games {len(sel)} pts/min {rate:.3f} {'QUALIFIES' if ok else 'no'}")
        if ok and chosen is None:
            chosen = m
    print("CHOSEN M:", chosen)
    print("-- close (<=5) by bonus state (7+ team fouls in the half = bonus, 10+ = double)")
    close = [r for r in rows if r["margin"] <= 5]
    for name, f in (("neither in bonus", lambda r: r["fh"] < 7 and r["fa"] < 7), ("one team in bonus", lambda r: (r["fh"] >= 7) != (r["fa"] >= 7)),
                    ("both in bonus", lambda r: r["fh"] >= 7 and r["fa"] >= 7), ("a team in double bonus", lambda r: max(r["fh"], r["fa"]) >= 10)):
        print(cell("close, " + name, [r for r in close if f(r)]))
    print("-- same, all margins")
    for name, f in (("neither", lambda r: r["fh"] < 7 and r["fa"] < 7), ("one", lambda r: (r["fh"] >= 7) != (r["fa"] >= 7)), ("both", lambda r: r["fh"] >= 7 and r["fa"] >= 7)):
        print(cell("bonus " + name, [r for r in rows if f(r)]))


if __name__ == "__main__":
    main()
