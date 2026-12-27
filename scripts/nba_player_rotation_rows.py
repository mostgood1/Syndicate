#!/usr/bin/env python3
"""Per player-game rows for the NBA rotation table: minutes and points by quarter, exits and returns, fouls after each quarter, margin after Q3.

Source: ~/nba_history/events/nba_events_{2025_26,2026_27}.csv.gz (ESPN play log: substitutions, scoring, fouls, period ends; ESPN athlete ids) and
~/espn_nba_box (starters, names, final minutes, date). On-floor time is rebuilt from the starters and the substitution events; the rebuild is
checked against the box-score minutes and the error is printed.

Run: python scripts/nba_player_rotation_rows.py --out rows.csv.gz
"""
from __future__ import annotations

import argparse
import csv
import glob
import gzip
import os
from collections import defaultdict

import pandas as pd

HOME = os.path.expanduser("~")
PERIOD_LEN = {1: 720, 2: 720, 3: 720, 4: 720}


def load_box(box_dir):
    games, starters, names, final_min = {}, defaultdict(set), {}, {}
    for f in sorted(glob.glob(os.path.join(box_dir, "box_*.csv"))):
        with open(f, newline="") as fh:
            for r in csv.DictReader(fh):
                gid = r["game_id"]
                games.setdefault(gid, {"date": r["date"], "teams": {}})
                try:
                    pid = str(int(float(r["player_id"])))
                except ValueError:
                    continue
                games[gid]["teams"][pid] = r["team"]
                games[gid].setdefault("home", {})[r["team"]] = r["home"] in ("1", "1.0")
                names[pid] = r["player_name"]
                try:
                    final_min[(gid, pid)] = float(r["min"])
                except ValueError:
                    pass
                if r.get("starter") in ("1", "1.0", "True", "true"):
                    starters[(gid, r["team"])].add(pid)
    return games, starters, names, final_min


def pid(x):
    try:
        return str(int(float(x)))
    except (ValueError, TypeError):
        return None


def game_rows(g, gid, info, starters, final_min):
    """Return list of player-game dicts for one game dataframe (events sorted)."""
    g = g[g.period <= 4].copy()
    if g.empty:
        return []
    g = g.sort_values(["period", "seq"], kind="stable")
    side_of = {t: ("home" if h else "away") for t, h in info.get("home", {}).items()}
    on = {side_of[t]: set(starters.get((gid, t), set())) for t in side_of}
    if any(len(v) != 5 for v in on.values()):
        return []
    secs = defaultdict(lambda: [0.0] * 5)          # pid -> seconds in period 1..4
    since = {}                                      # pid -> clock when he came on (secs left) within the current period
    exits = defaultdict(list)                       # (pid, period) -> [(clock_left, 'out'|'in')]
    pts = defaultdict(lambda: [0.0] * 5)
    fouls_after = defaultdict(lambda: [0, 0, 0, 0, 0])
    foul_n = defaultdict(int)
    score_end = {}
    cur_period = 0
    for _, e in g.iterrows():
        per = int(e.period)
        if per != cur_period:
            if cur_period:   # close out the previous period for everyone on the floor
                for t in on:
                    for p in on[t]:
                        secs[p][cur_period] += since.get(p, PERIOD_LEN[cur_period]) - 0.0
                for p in list(foul_n):
                    fouls_after[p][cur_period] = foul_n[p]
            cur_period = per
            for t in on:
                for p in on[t]:
                    since[p] = PERIOD_LEN[per]
        clock = float(e.clock)
        k = e.kind
        if k == "sub":
            pout, pin = pid(e.p1_id), pid(e.p2_id)   # ESPN logs p1 = player leaving, p2 = player entering
            t = e.side
            if t in on and pout in on[t] and pin:
                secs[pout][per] += since.get(pout, PERIOD_LEN[per]) - clock
                on[t].discard(pout)
                exits[(pout, per)].append((clock, "out"))
                on[t].add(pin)
                since[pin] = clock
                exits[(pin, per)].append((clock, "in"))
        elif k == "fg_made":
            p = pid(e.p1_id)
            if p:
                pts[p][per] += 3 if "three point" in str(e.desc).lower() else 2
        elif k == "ft":
            p = pid(e.p1_id)
            if p and " makes " in str(e.desc):
                pts[p][per] += 1
        elif k == "foul":
            p = pid(e.p1_id)
            d = str(e.desc).lower()
            if p and "technical" not in d:
                foul_n[p] += 1
        elif k == "period_end":
            score_end[per] = (float(e.home_score), float(e.away_score))
    if cur_period:
        for t in on:
            for p in on[t]:
                secs[p][cur_period] += since.get(p, PERIOD_LEN[cur_period])
        for p in list(foul_n):
            fouls_after[p][cur_period] = foul_n[p]
    if 3 not in score_end or 4 not in score_end:
        return []
    out = []
    allp = set(secs) | set(pts) | set(foul_n)
    for p in allp:
        team = info["teams"].get(p)
        if team is None or p not in secs:
            continue
        home_side = None
        row = {"game_id": gid, "date": info["date"], "pid": p, "team": team,
               "starter": int(p in starters.get((gid, team), set()))}
        for q in range(1, 5):
            row[f"min_q{q}"] = secs[p][q] / 60.0
            row[f"pts_q{q}"] = pts[p][q] if p in pts else 0.0
        mx = fouls_after[p]
        # carry the foul count forward through quarters where the player did not appear in the log
        run = 0
        for q in range(1, 5):
            run = max(run, mx[q])
            row[f"fouls_q{q}"] = run
        out.append((row, exits))
    return [(r, {q: sorted(exits.get((r["pid"], q), []), key=lambda x: -x[0]) for q in (2, 4)}) for r, _ in out], score_end


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--seasons", default="2025_26,2026_27")
    a = ap.parse_args()
    games, starters, names, final_min = load_box(f"{HOME}/espn_nba_box")
    rows, err = [], []
    skipped = defaultdict(int)
    home_of = {}
    for s in a.seasons.split(","):
        ev = pd.read_csv(f"{HOME}/nba_history/events/nba_events_{s}.csv.gz", dtype={"game_id": str}, low_memory=False)
        ev = ev[ev.phase == "regular"]
        ev["seq"] = pd.to_numeric(ev.seq, errors="coerce")
        ev["period"] = pd.to_numeric(ev.period, errors="coerce")
        ev["clock"] = pd.to_numeric(ev.clock, errors="coerce")
        ev = ev.dropna(subset=["period", "clock", "seq"])
        for gid, g in ev.groupby("game_id"):
            info = games.get(gid)
            if not info:
                skipped["not in box"] += 1
                continue
            ot = int((g.period > 4).any())
            res = game_rows(g, gid, info, starters, final_min)
            if not res:
                skipped["no starters/period ends"] += 1
                continue
            plist, score_end = res
            hs3, as3 = score_end[3]
            teams = {t: ("home" if h else "away") for t, h in info.get("home", {}).items()}
            for r, ex in plist:
                side = teams.get(r["team"])
                if side is None:
                    skipped["no side"] += 1
                    continue
                m3 = (hs3 - as3) if side == "home" else (as3 - hs3)
                r["margin_q3"] = m3
                r["ot"] = ot
                r["home"] = int(side == "home")
                r["q2_events"] = ";".join(f"{c:.0f}{k[0]}" for c, k in ex[2])
                r["q4_events"] = ";".join(f"{c:.0f}{k[0]}" for c, k in ex[4])
                r["name"] = names.get(r["pid"], "")
                fm = final_min.get((gid, r["pid"]))
                tot = sum(r[f"min_q{q}"] for q in range(1, 5))
                if fm is not None and fm >= 5 and not ot:
                    err.append(abs(tot - fm) if fm <= tot + 12 else 99)   # overtime games differ; 99 flags a mismatch
                rows.append(r)
    df = pd.DataFrame(rows)
    df.to_csv(a.out, index=False, compression="gzip")
    e = pd.Series(err)
    print({"rows": len(df), "games": int(df.game_id.nunique()), "skipped": dict(skipped),
           "reconstruction_vs_box_minutes": {"n": int(len(e)), "median_abs_err": round(float(e.median()), 3),
                                              "share_within_1min": round(float((e <= 1).mean()), 3),
                                              "share_within_2min": round(float((e <= 2).mean()), 3)}})


if __name__ == "__main__":
    main()
