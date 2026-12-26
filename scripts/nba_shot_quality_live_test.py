#!/usr/bin/env python3
"""Registered test (rules: .syndicate/prereg_2026-12-26_nba_shot_quality_live.md): shot-quality luck at the quarter breaks vs the live line.

Expected points per field goal from location and shot type (model trained on 2025-26 only); luck = actual FG points - expected, per team, up to the
end of period 1, 2 and 3; the rule fades the lucky side at the first live DraftKings/Fanatics/FanDuel quote 10-180 s after the break; ROI at the
quoted price, game-clustered bootstrap, placebo and split-half checks. Read-only on ~/ledgers, ~/espn_nba_box and ~/nba_history/shots.

Run: python scripts/nba_shot_quality_live_test.py --out result.json     (a few minutes, a few hundred MB)
"""
from __future__ import annotations

import argparse
import csv
import glob
import gzip
import json
import math
import os
import random
import re
import statistics
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

HOME = os.path.expanduser("~")
SPLIT = "2026-12-01"
BOOKS = {"draftkings", "fanatics", "fanduel"}
BREAKS = (1, 2, 3)
LAG_MIN, LAG_MAX = 10.0, 180.0
Q_TAU = 0.70
ABBR = {"Atlanta Hawks": "ATL", "Boston Celtics": "BOS", "Brooklyn Nets": "BKN", "Charlotte Hornets": "CHA", "Chicago Bulls": "CHI",
        "Cleveland Cavaliers": "CLE", "Dallas Mavericks": "DAL", "Denver Nuggets": "DEN", "Detroit Pistons": "DET", "Golden State Warriors": "GS",
        "Houston Rockets": "HOU", "Indiana Pacers": "IND", "Los Angeles Clippers": "LAC", "LA Clippers": "LAC", "Los Angeles Lakers": "LAL",
        "Memphis Grizzlies": "MEM", "Miami Heat": "MIA", "Milwaukee Bucks": "MIL", "Minnesota Timberwolves": "MIN", "New Orleans Pelicans": "NO",
        "New York Knicks": "NY", "Oklahoma City Thunder": "OKC", "Orlando Magic": "ORL", "Philadelphia 76ers": "PHI", "Phoenix Suns": "PHX",
        "Portland Trail Blazers": "POR", "Sacramento Kings": "SAC", "San Antonio Spurs": "SA", "Toronto Raptors": "TOR", "Utah Jazz": "UTAH",
        "Washington Wizards": "WSH"}


# ----------------------------------------------------------------------------- expected points
def shot_type_group(t: str) -> int:
    t = (t or "").lower()
    if "dunk" in t:
        return 0
    if "tip" in t or "putback" in t:
        return 1
    if "layup" in t or "finger roll" in t or "hook" in t:
        return 2
    if "floating" in t or "floater" in t:
        return 3
    if "step back" in t or "fade" in t:
        return 4
    if "pullup" in t:
        return 5
    if "jump" in t:
        return 6
    return 7


def shot_features(d: pd.DataFrame) -> np.ndarray:
    dx, dy = d.x.values - 25.0, d.y.values - 5.25
    dist = np.hypot(dx, dy)
    ang = np.arctan2(np.abs(dx), dy + 1e-6)
    grp = d.type.map(shot_type_group).values
    return np.column_stack([dist, ang, d.x.values, d.y.values, (d.points_attempted.values == 3).astype(float), grp])


def load_shots(path: str) -> pd.DataFrame:
    d = pd.read_csv(path, dtype={"game_id": str, "team_id": str})
    d = d[(d.x > -1000) & (d.y > -1000) & (d.points_attempted.isin([2, 3]))].copy()
    d["made"] = d.scoring.astype(bool).astype(int)
    return d


def fit_xp(train: pd.DataFrame) -> HistGradientBoostingClassifier:
    m = HistGradientBoostingClassifier(max_depth=5, learning_rate=0.08, max_iter=200, categorical_features=[5], random_state=0)
    m.fit(shot_features(train), train.made.values)
    return m


# ----------------------------------------------------------------------------- joins
def team_id_map(cache: str) -> dict:
    if os.path.exists(cache):
        return json.load(open(cache))
    req = urllib.request.Request("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams", headers={"User-Agent": "research-collector/1.0"})
    d = json.load(urllib.request.urlopen(req, timeout=60))
    out = {str(t["team"]["id"]): t["team"]["abbreviation"] for t in d["sports"][0]["leagues"][0]["teams"]}
    json.dump(out, open(cache, "w"))
    return out


def load_games(box_dir: str) -> dict:
    g = {}
    for f in sorted(glob.glob(os.path.join(box_dir, "box_*.csv"))):
        with open(f, newline="") as fh:
            for r in csv.DictReader(fh):
                gid = r["game_id"]
                e = g.setdefault(gid, {"date": r["date"], "home": None, "away": None, "hp": None, "ap": None})
                try:
                    tp, op = float(r["team_pts"]), float(r["opp_pts"])
                except (ValueError, KeyError):
                    continue
                if r["home"] in ("1", "1.0"):
                    e["home"], e["hp"], e["ap"] = r["team"], tp, op
                else:
                    e["away"] = r["team"]
    return {k: v for k, v in g.items() if v["home"] and v["away"] and v["hp"] is not None}


def break_times(plays: list) -> dict:
    out = {}
    for p in plays:
        per = p.get("per")
        if per in BREAKS:
            out[per] = max(out.get(per, 0.0), float(p["t"]))
    return out


def parse_ts(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()


def load_quotes(qdir: str, keyset: dict) -> dict:
    """{espn game id: [(captured epoch, market, book, selection, line, price)]} for main full-game totals/spreads from the three books."""
    out = defaultdict(list)
    for f in sorted(glob.glob(os.path.join(qdir, "q_*.jsonl.gz"))):
        with gzip.open(f, "rt") as fh:
            for l in fh:
                if '"kind":"game"' not in l:
                    continue
                r = json.loads(l)
                if r.get("segment") != "full" or r.get("market") not in ("totals", "spreads") or r.get("bookmaker") not in BOOKS:
                    continue
                h, a = ABBR.get(r["home_team"]), ABBR.get(r["away_team"])
                try:
                    ct = parse_ts(r["commence_time"])
                except Exception:
                    continue
                gid = keyset.get((h, a, int(ct // 86400)))
                if gid is None:
                    gid = keyset.get((h, a, int(ct // 86400) - 1))
                if gid is None or r.get("line") is None or r.get("price") is None or (isinstance(r["line"], float) and math.isnan(r["line"])):
                    continue
                out[gid].append((parse_ts(r["captured_at"]), r["market"], r["bookmaker"], r["selection"], float(r["line"]), float(r["price"])))
    return out


def dec_odds(american: float) -> float:
    return 1 + american / 100.0 if american > 0 else 1 + 100.0 / -american


def first_quote(rows: list, market: str, T: float):
    """Earliest book capture in [T+10, T+180]: both sides of the same book and instant. Returns {selection: (line, price)}, or None."""
    cand = sorted(r for r in rows if r[1] == market and T + LAG_MIN <= r[0] <= T + LAG_MAX)
    by = defaultdict(dict)
    for ts, _, bk, sel, line, price in cand:
        by[(ts, bk)][sel] = (line, price)
    for key in sorted(by):
        s = by[key]
        if market == "totals" and "over" in s and "under" in s:
            return {"over": s["over"], "under": s["under"]}
        if market == "spreads" and "home" in s and "away" in s:
            return {"home": s["home"], "away": s["away"]}
    return None


# ----------------------------------------------------------------------------- stats
def boot_ci(x, n=2000, lo=2.5, seed=1):
    rng = np.random.default_rng(seed)
    x = np.asarray(x, float)
    if len(x) == 0:
        return (float("nan"),) * 3
    m = np.array([rng.choice(x, len(x)).mean() for _ in range(n)])
    return float(x.mean()), float(np.percentile(m, lo)), float(np.percentile(m, 100 - lo))


def slope_ci(x, y, groups, n=1000, seed=2):
    x, y, groups = np.asarray(x, float), np.asarray(y, float), np.asarray(groups)
    if len(x) < 10:
        return {"n": len(x), "slope": None}
    def sl(ix):
        xx, yy = x[ix], y[ix]
        xc = xx - xx.mean()
        return float((xc * (yy - yy.mean())).sum() / max((xc ** 2).sum(), 1e-9))
    base = sl(np.arange(len(x)))
    rng = np.random.default_rng(seed)
    ug = np.unique(groups)
    idx = {g: np.where(groups == g)[0] for g in ug}
    bs = []
    for _ in range(n):
        pick = rng.choice(ug, len(ug))
        bs.append(sl(np.concatenate([idx[g] for g in pick])))
    return {"n": len(x), "games": int(len(ug)), "slope": round(base, 4), "lo": round(float(np.percentile(bs, 2.5)), 4), "hi": round(float(np.percentile(bs, 97.5)), 4)}


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="nba_shot_quality_live_result.json")
    ap.add_argument("--diagnose", action="store_true", help="print join counts only; no luck, price or outcome is related")
    a = ap.parse_args()
    shots_dir = f"{HOME}/nba_history/shots/espn"
    tmap = team_id_map(f"{HOME}/nba_history/shots/espn_team_ids.json")
    tr = load_shots(f"{shots_dir}/nba_espn_shots_2025_26.csv")
    model = fit_xp(tr)
    te = load_shots(f"{shots_dir}/nba_espn_shots_2026_27.csv")
    te["xp"] = model.predict_proba(shot_features(te))[:, 1] * te.points_attempted.values
    te["pts"] = te.made * te.points_attempted
    te["t"] = te.wallclock.map(lambda s: parse_ts(s) if isinstance(s, str) else float("nan"))
    te["team"] = te.team_id.map(tmap)
    res = {"xp_train_shots": int(len(tr)), "xp_test_shots": int(len(te))}
    res["xp_calibration_2026_27"] = {"mean_xp": round(float(te.xp.mean()), 4), "mean_actual": round(float(te.pts.mean()), 4)}
    games = load_games(f"{HOME}/espn_nba_box")
    keyset = {(v["home"], v["away"], int(parse_ts(v["date"] + "T12:00:00Z") // 86400)): k for k, v in games.items()}
    quotes = load_quotes(f"{HOME}/ledgers/nba_q", keyset)
    shots_by_game = {k: g for k, g in te.groupby("game_id")}
    rows = []  # one per game x break
    dropped = defaultdict(int)
    for gid, gm in games.items():
        pf = f"{HOME}/ledgers/nba_espn/{gid}.json"
        if gid not in shots_by_game or not os.path.exists(pf) or gid not in quotes:
            dropped["no shots/plays/quotes"] += 1
            continue
        plays = json.load(open(pf))
        if len(plays) < 200:
            dropped["under 200 plays"] += 1
            continue
        bt = break_times(plays)
        s = shots_by_game[gid]
        for b in BREAKS:
            if b not in bt:
                continue
            T = bt[b]
            ss = s[s.t <= T]
            lh = ss[ss.team == gm["home"]]
            la = ss[ss.team == gm["away"]]
            if len(lh) + len(la) < 10:
                continue
            luck_h = float(lh.pts.sum() - lh.xp.sum())
            luck_a = float(la.pts.sum() - la.xp.sum())
            row = {"gid": gid, "date": gm["date"], "b": b, "luck_total": luck_h + luck_a, "luck_diff": luck_h - luck_a,
                   "final_total": gm["hp"] + gm["ap"], "final_margin": gm["hp"] - gm["ap"]}
            row["q_totals"] = first_quote(quotes[gid], "totals", T)
            row["q_spreads"] = first_quote(quotes[gid], "spreads", T)
            rows.append(row)
    df = pd.DataFrame(rows)
    res["dropped"] = dict(dropped)
    res["game_breaks"] = int(len(df))
    res["games"] = int(df.gid.nunique())
    if a.diagnose:
        print(json.dumps({"xp": res, "dropped": res["dropped"], "games": res["games"], "game_breaks": res["game_breaks"],
                          "with_totals_quote": {int(b): int(sum(1 for q in df[df.b == b].q_totals if q is not None)) for b in BREAKS},
                          "with_spreads_quote": {int(b): int(sum(1 for q in df[df.b == b].q_spreads if q is not None)) for b in BREAKS},
                          "games_in_box": len(games), "games_with_quotes": len(quotes), "test_games": int(df[df.date >= SPLIT].gid.nunique())}, default=str))
        return
    fit, test = df[df.date < SPLIT], df[df.date >= SPLIT]
    res["fit_games"], res["test_games"] = int(fit.gid.nunique()), int(test.gid.nunique())
    tau = {}
    for mk, col in (("totals", "luck_total"), ("spreads", "luck_diff")):
        for b in BREAKS:
            v = fit[fit.b == b][col].abs()
            tau[(mk, b)] = float(v.quantile(Q_TAU)) if len(v) >= 20 else float("inf")
    res["tau"] = {f"{k[0]}_b{k[1]}": round(v, 3) for k, v in tau.items()}

    def settle(row, mk):
        """(side, stake result per unit) for the rule at this break, or None."""
        q = row["q_" + mk]
        if q is None:
            return None
        if mk == "totals":
            t = tau[(mk, row["b"])]
            if row["luck_total"] >= t:
                side = "under"
            elif row["luck_total"] <= -t:
                side = "over"
            else:
                return None
            line, price = q[side]
            tot = row["final_total"]
            if tot == line:
                return (side, 0.0, 0)
            won = tot > line if side == "over" else tot < line
        else:
            t = tau[(mk, row["b"])]
            if row["luck_diff"] >= t:
                side = "away"
            elif row["luck_diff"] <= -t:
                side = "home"
            else:
                return None
            line, price = q[side]
            home_cover = row["final_margin"] + q["home"][0]
            if home_cover == 0:
                return (side, 0.0, 0)
            won = (home_cover > 0) == (side == "home")
        return (side, (dec_odds(price) - 1) if won else -1.0, 1)

    def bets(frame, mk, luck_col=None, perm=None):
        out = []
        for gid, g in frame.sort_values("b").groupby("gid"):
            for _, r in g.iterrows():
                rr = r
                if perm is not None:
                    rr = r.copy()
                    rr[luck_col] = perm[(r.b, r.gid)]
                s = settle(rr, mk)
                if s is not None:
                    out.append((gid, r.date, s[1], s[2]))
                    break
        return out

    rng = random.Random(7)
    for mk, col in (("totals", "luck_total"), ("spreads", "luck_diff")):
        bl = bets(test, mk)
        rets = [x[2] for x in bl if x[3]]
        n, games_n = len(bl), len({x[0] for x in bl})
        roi, lo, hi = boot_ci(rets, lo=2.5)
        out = {"bets": n, "games": games_n, "roi": round(roi, 4) if n else None, "lo97.5": round(lo, 4) if n else None, "hi": round(hi, 4) if n else None}
        # placebo: shuffle luck among test games at the same break
        pl, pl_a, pl_b = [], [], []
        dates = sorted({x for x in test.date})
        mid = dates[len(dates) // 2] if dates else None
        for _ in range(200):
            perm = {}
            for b in BREAKS:
                sub = test[test.b == b]
                vals = list(sub[col].values)
                rng.shuffle(vals)
                for (gid_, v) in zip(sub.gid.values, vals):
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

        # secondary: slope of the residual vs the line on luck, every test game-break with a quote
        def sec(frame):
            xs, ys, gs, bb = [], [], [], []
            for _, r in frame.iterrows():
                q = r["q_" + mk]
                if q is None:
                    continue
                if mk == "totals":
                    ys.append(r.final_total - q["over"][0])
                else:
                    ys.append(r.final_margin + q["home"][0])
                xs.append(r[col]); gs.append(r.gid); bb.append(r.b)
            return xs, ys, gs, bb
        sx = {}
        for name, frame in (("test", test), ("fit", fit)):
            xs, ys, gs, bb = sec(frame)
            sx[name] = {"all": slope_ci(xs, ys, gs)}
            for b in BREAKS:
                ix = [i for i, v in enumerate(bb) if v == b]
                sx[name][f"b{b}"] = slope_ci([xs[i] for i in ix], [ys[i] for i in ix], [gs[i] for i in ix])
        res[f"slope_{mk}"] = sx
    json.dump(res, open(a.out, "w"), indent=1, default=str)
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
