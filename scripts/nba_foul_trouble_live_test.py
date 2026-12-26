#!/usr/bin/env python3
"""Registered test (rules: .syndicate/prereg_2026-12-26_nba_foul_trouble_live.md): foul trouble at the quarter breaks vs the live line.

Same data, joins, price rule, split, bootstrap and placebo as scripts/nba_shot_quality_live_test.py (imported); only the signal differs.
Run: python scripts/nba_foul_trouble_live_test.py --out result.json
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import random
import re
import statistics
import sys
from collections import defaultdict

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nba_shot_quality_live_test as sq  # noqa: E402

HOME = sq.HOME
LOST_SHARE = 0.30
MIN_AVG = 20.0
FOUL_AT = {1: 2, 2: 3, 3: 4}
FOUL_RE = re.compile(r"\b(shooting foul|personal foul|loose ball foul|personal take foul|transition take foul|away from play foul|clear path foul|"
                     r"flagrant foul|offensive charge|offensive foul)\b", re.I)


def load_box_players(box_dir: str):
    """{(team, name): [(date, minutes, points)] sorted} plus per-game rosters [(team, name, minutes_final)]."""
    hist = defaultdict(list)
    roster = defaultdict(list)
    for f in sorted(glob.glob(os.path.join(box_dir, "box_*.csv"))):
        with open(f, newline="") as fh:
            for r in csv.DictReader(fh):
                try:
                    mins, pts = float(r["min"]), float(r["pts"] or 0)
                except (ValueError, KeyError):
                    continue
                if str(r.get("dnp") or "0") not in ("0", "0.0", "") or mins <= 0:
                    continue
                hist[(r["team"], r["player_name"])].append((r["date"], mins, pts))
                roster[r["game_id"]].append((r["team"], r["player_name"], mins))
    for v in hist.values():
        v.sort()
    return hist, roster


def trailing(hist, team, name, date):
    prior = [x for x in hist.get((team, name), []) if x[0] < date][-10:]
    if len(prior) < 5:
        return None
    mn = statistics.fmean(x[1] for x in prior)
    ppm = sum(x[2] for x in prior) / max(sum(x[1] for x in prior), 1.0)
    return mn, ppm


def foul_counts(plays, roster_names, upto_per):
    """{name: fouls} through the end of period upto_per; names matched to the roster (longest first)."""
    names = sorted(roster_names, key=len, reverse=True)
    c = defaultdict(int)
    unmatched = 0
    for p in plays:
        if p.get("per", 99) > upto_per:
            continue
        t = p.get("txt") or ""
        if "turnover" in t.lower() and "offensive foul" in t.lower():
            continue  # the turnover line repeats the offensive foul
        if "technical" in t.lower() or not FOUL_RE.search(t):
            continue
        who = next((n for n in names if t.startswith(n + " ")), None)
        if who is None:
            unmatched += 1
        else:
            c[who] += 1
    return c, unmatched


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="nba_foul_trouble_live_result.json")
    ap.add_argument("--diagnose", action="store_true")
    a = ap.parse_args()
    BREAKS, SPLIT = sq.BREAKS, sq.SPLIT
    games = sq.load_games(f"{HOME}/espn_nba_box")
    hist, roster = load_box_players(f"{HOME}/espn_nba_box")
    keyset = {(v["home"], v["away"], int(sq.parse_ts(v["date"] + "T12:00:00Z") // 86400)): k for k, v in games.items()}
    quotes = sq.load_quotes(f"{HOME}/ledgers/nba_q", keyset)
    rows, mech = [], []
    unmatched_total = 0
    dropped = defaultdict(int)
    for gid, gm in games.items():
        pf = f"{HOME}/ledgers/nba_espn/{gid}.json"
        if not os.path.exists(pf) or gid not in quotes:
            dropped["no plays/quotes"] += 1
            continue
        plays = json.load(open(pf))
        if len(plays) < 200:
            dropped["under 200 plays"] += 1
            continue
        bt = sq.break_times(plays)
        ros = roster.get(gid, [])
        tr = {(t, n): trailing(hist, t, n, gm["date"]) for t, n, _ in ros}
        names = [n for t, n, _ in ros]
        for b in BREAKS:
            if b not in bt:
                continue
            fc, um = foul_counts(plays, names, b)
            unmatched_total += um
            left = 48.0 - 12.0 * b
            lost = {gm["home"]: 0.0, gm["away"]: 0.0}
            for t, n, _ in ros:
                x = tr[(t, n)]
                if x is None or x[0] < MIN_AVG or fc.get(n, 0) < FOUL_AT[b] or t not in lost:
                    continue
                lost[t] += LOST_SHARE * x[0] * (left / 48.0) * x[1]
            row = {"gid": gid, "date": gm["date"], "b": b, "sig_diff": lost[gm["away"]] - lost[gm["home"]],
                   "sig_total": lost[gm["home"]] + lost[gm["away"]], "final_total": gm["hp"] + gm["ap"],
                   "final_margin": gm["hp"] - gm["ap"]}
            T = bt[b]
            row["q_totals"] = sq.first_quote(quotes[gid], "totals", T)
            row["q_spreads"] = sq.first_quote(quotes[gid], "spreads", T)
            rows.append(row)
            if b == 2:
                for t, n, fm in ros:
                    x = tr[(t, n)]
                    if x is not None and x[0] >= MIN_AVG:
                        mech.append({"gid": gid, "trouble": int(fc.get(n, 0) >= 3), "ratio": fm / x[0]})
    df = pd.DataFrame(rows)
    res = {"dropped": dict(dropped), "game_breaks": int(len(df)), "games": int(df.gid.nunique()), "unmatched_foul_lines": unmatched_total}
    fit, test = df[df.date < SPLIT], df[df.date >= SPLIT]
    res["fit_games"], res["test_games"] = int(fit.gid.nunique()), int(test.gid.nunique())
    res["share_game_breaks_with_trouble"] = {int(b): round(float((df[df.b == b].sig_total > 0).mean()), 3) for b in BREAKS}
    if a.diagnose:
        print(json.dumps(res))
        return
    tau = {}
    for mk, col in (("totals", "sig_total"), ("spreads", "sig_diff")):
        for b in BREAKS:
            v = fit[fit.b == b][col].abs()
            tau[(mk, b)] = max(float(v.quantile(sq.Q_TAU)), 0.5) if len(v) >= 20 else float("inf")
    res["tau"] = {f"{k[0]}_b{k[1]}": round(v, 3) for k, v in tau.items()}

    def settle(row, mk):
        q = row["q_" + mk]
        if q is None:
            return None
        t = tau[(mk, row["b"])]
        if mk == "totals":
            if row["sig_total"] < t:
                return None
            side = "under"
            line, price = q[side]
            tot = row["final_total"]
            if tot == line:
                return (side, 0.0, 0)
            won = tot < line
        else:
            if row["sig_diff"] >= t:
                side = "home"
            elif row["sig_diff"] <= -t:
                side = "away"
            else:
                return None
            line, price = q[side]
            hc = row["final_margin"] + q["home"][0]
            if hc == 0:
                return (side, 0.0, 0)
            won = (hc > 0) == (side == "home")
        return (side, (sq.dec_odds(price) - 1) if won else -1.0, 1)

    def bets(frame, mk, col=None, perm=None):
        out = []
        for gid, g in frame.sort_values("b").groupby("gid"):
            for _, r in g.iterrows():
                rr = r
                if perm is not None:
                    rr = r.copy()
                    rr[col] = perm[(r.b, r.gid)]
                s = settle(rr, mk)
                if s is not None:
                    out.append((gid, r.date, s[1], s[2]))
                    break
        return out

    rng = random.Random(7)
    dates = sorted(set(test.date))
    mid = dates[len(dates) // 2] if dates else ""
    for mk, col in (("totals", "sig_total"), ("spreads", "sig_diff")):
        bl = bets(test, mk)
        rets = [x[2] for x in bl if x[3]]
        n, games_n = len(bl), len({x[0] for x in bl})
        roi, lo, hi = sq.boot_ci(rets, lo=2.5)
        out = {"bets": n, "games": games_n, "roi": round(roi, 4) if n else None, "lo97.5": round(lo, 4) if n else None, "hi": round(hi, 4) if n else None}
        pl, pl_a, pl_b = [], [], []
        for _ in range(200):
            perm = {}
            for b in BREAKS:
                sub = test[test.b == b]
                vals = list(sub[col].values)
                rng.shuffle(vals)
                for gid_, v in zip(sub.gid.values, vals):
                    perm[(b, gid_)] = v
            pb = bets(test, mk, col, perm)
            r_ = [x[2] for x in pb if x[3]]
            pl.append(statistics.fmean(r_) if r_ else 0.0)
            ra = [x[2] for x in pb if x[3] and x[1] < mid]
            rb = [x[2] for x in pb if x[3] and x[1] >= mid]
            pl_a.append(statistics.fmean(ra) if ra else 0.0)
            pl_b.append(statistics.fmean(rb) if rb else 0.0)
        out["placebo_p95"] = round(float(np.percentile(pl, 95)), 4)
        out["placebo_median"] = round(float(np.percentile(pl, 50)), 4)
        ha = [x[2] for x in bl if x[3] and x[1] < mid]
        hb = [x[2] for x in bl if x[3] and x[1] >= mid]
        out["roi_first_half"] = round(statistics.fmean(ha), 4) if ha else None
        out["roi_second_half"] = round(statistics.fmean(hb), 4) if hb else None
        out["half_placebo_median"] = [round(float(np.percentile(pl_a, 50)), 4), round(float(np.percentile(pl_b, 50)), 4)]
        readable = n >= 100 and games_n >= 30
        out["verdict"] = ("UNREADABLE (fewer than 100 bets or 30 games)" if not readable else
                          ("PASS" if (lo > 0 and roi > out["placebo_p95"] and ha and hb and statistics.fmean(ha) > out["half_placebo_median"][0]
                                      and statistics.fmean(hb) > out["half_placebo_median"][1]) else "FAIL"))
        res[f"primary_{mk}"] = out
        sx = {}
        for name, frame in (("test", test), ("fit", fit)):
            xs, ys, gs, bb = [], [], [], []
            for _, r in frame.iterrows():
                q = r["q_" + mk]
                if q is None:
                    continue
                ys.append((r.final_total - q["over"][0]) if mk == "totals" else (r.final_margin + q["home"][0]))
                xs.append(r[col]); gs.append(r.gid); bb.append(r.b)
            sx[name] = {"all": sq.slope_ci(xs, ys, gs)}
            for b in BREAKS:
                ix = [i for i, v in enumerate(bb) if v == b]
                sx[name][f"b{b}"] = sq.slope_ci([xs[i] for i in ix], [ys[i] for i in ix], [gs[i] for i in ix])
        res[f"slope_{mk}"] = sx
    m = pd.DataFrame(mech)
    if len(m):
        d = sq.slope_ci(m.trouble.values, m.ratio.values, m.gid.values)
        res["mechanism_half"] = {"players_with_trouble": int(m.trouble.sum()), "players_without": int((1 - m.trouble).sum()),
                                 "mean_minutes_ratio_trouble": round(float(m[m.trouble == 1].ratio.mean()), 3),
                                 "mean_minutes_ratio_no_trouble": round(float(m[m.trouble == 0].ratio.mean()), 3),
                                 "difference_clustered": d}
    json.dump(res, open(a.out, "w"), indent=1, default=str)
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
