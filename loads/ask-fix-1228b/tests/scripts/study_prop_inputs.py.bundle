"""Do form, matchup, usage, rest and the sim add anything to the no-vig price on NBA player props? Out-of-sample, one feature at a time.

Read-only. Inputs (copy from the fleet with `ssh syndicate-ro "cat ..."`): `cheatsheets/nba/<D>.json` (the sheet rows: pregame de-vigged consensus
`check.p_market`, the sim `check.p_model`, the form values `check.form10`, `vs_opponent`, `projected`) and
`nba_source/data/processed/recon_props_<D>.csv` (box-score actuals incl. minutes, team, game). Every feature uses only games BEFORE the row's date
(form and the sheet's evidence were built before tip; minutes, rest and opponent defence are rebuilt here from earlier recon files).
Sample = the sheet's pool (<= ~150 rows a day), graded here the way `grade_nba_props_vs_market.py` does. Not every priced line.

Method: logistic regression of the result on logit(no-vig price) as a fixed offset plus ONE standardised feature (signed so + means "favours the
side taken"). Fitted on the earlier 70% of dates, scored on the later 30%. Gain = Brier(price) - Brier(price+feature), bootstrap over dates (4000).
K features tested -> intervals are widened to 1 - 0.05/K (Bonferroni). Also: do rows where several signals agree hit more often than priced?
Usage: python scripts/study_prop_inputs.py SHEET_DIR RECON_DIR [--json out.json]
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import math
import os
import random
import re
import unicodedata
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

import numpy as np

STATS = {"player_points": "pts", "player_rebounds": "reb", "player_assists": "ast", "player_threes": "threes",
         "player_points_rebounds_assists": "pra", "player_points_rebounds": "pr", "player_points_assists": "pa",
         "player_rebounds_assists": "ra", "player_steals": "stl", "player_blocks": "blk"}
NUM = ("pts", "reb", "ast", "threes", "stl", "blk", "pra", "pr", "pa", "ra", "min")


def nk(name: str) -> str:
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower().replace(".", "")
    return re.sub(r"\s+(jr|sr|ii|iii|iv)$", "", re.sub(r"[^a-z ]", "", s)).strip()


def load_recon(d):
    logs = defaultdict(list)  # player -> [(date, team, game, vals)]
    games = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))  # (date,game) -> team -> stat totals
    for f in sorted(glob.glob(os.path.join(d, "recon_props_*.csv"))):
        for r in csv.DictReader(open(f, encoding="utf-8")):
            try:
                v = {k: float(r[k] or 0) for k in NUM}
            except (KeyError, ValueError):
                continue
            logs[nk(r["player_name"])].append((r["date"], r["team_abbr"], r["game_id"], v))
            for k in NUM:
                games[(r["date"], r["game_id"])][r["team_abbr"]][k] += v[k]
    for v in logs.values():
        v.sort(key=lambda x: x[0])
    return logs, games


def team_allowed(games):
    """team -> sorted [(date, opponent_stat_totals)] : what each team's opponent put up in each game."""
    out = defaultdict(list)
    for (dt, gid), teams in games.items():
        if len(teams) != 2:
            continue
        a, b = list(teams)
        out[a].append((dt, teams[b]))
        out[b].append((dt, teams[a]))
    for v in out.values():
        v.sort(key=lambda x: x[0])
    return out


def build(sheets, recon):
    logs, games = load_recon(recon)
    allowed = team_allowed(games)
    rows = {}
    for f in sorted(glob.glob(os.path.join(sheets, "20??-??-??.json"))):
        if os.path.getsize(f) == 0:
            continue
        doc = json.load(open(f, encoding="utf-8"))
        gen = str(doc.get("generated_at") or "")
        for r in doc.get("rows") or []:
            commence = str(r.get("commence_time") or "")
            chk = r.get("check") or {}
            stat = STATS.get(r.get("market"))
            side = str(r.get("side") or "").lower()
            if not stat or side not in ("over", "under") or not gen or not commence or gen >= commence \
                    or chk.get("p_market") is None or r.get("line") is None:
                continue
            day = (datetime.fromisoformat(commence.replace("Z", "+00:00")) - timedelta(hours=6)).strftime("%Y-%m-%d")
            who = nk(r.get("player") or "")
            todays = [x for x in logs.get(who, []) if x[0] == day]
            if not todays or todays[0][3]["min"] <= 0:
                continue
            line = float(r["line"])
            x = todays[0][3][stat]
            if x == line:
                continue
            y = 1.0 if ((x > line) == (side == "over")) else 0.0
            sgn = 1.0 if side == "over" else -1.0
            prior = [g for g in logs[who] if g[0] < day and g[3]["min"] > 0]
            feats = {}
            vals = (chk.get("form10") or {}).get("values") or []
            if len(vals) >= 5:
                over = float(np.mean([v > line for v in vals]))
                feats["form10"] = sgn * (over - 0.5)
            if r.get("projected") is not None:
                feats["projection"] = sgn * (float(r["projected"]) - line) / max(1.0, math.sqrt(abs(line)))
            vo = r.get("vs_opponent") or {}
            if (vo.get("games") or 0) >= 2 and vo.get("same_line"):
                hits = vo["hits"]  # hit is for the side taken
                feats["vs_opponent"] = (hits - 0.5 * vo["games"]) / vo["games"]
            if len(prior) >= 8:
                m5 = float(np.mean([g[3]["min"] for g in prior[-5:]]))
                m15 = float(np.mean([g[3]["min"] for g in prior[-15:]]))
                feats["minutes_trend"] = sgn * (m5 - m15) / 5.0
                rest = (date.fromisoformat(day) - date.fromisoformat(prior[-1][0])).days
                feats["rest_days"] = sgn * (min(rest, 5) - 2) / 2.0 if True else 0
                tot = [g[3][stat] for g in prior[-15:]]
                feats["season_level"] = sgn * (float(np.mean(tot)) - line) / max(1.0, float(np.std(tot)) + 1e-9)
            opp = r.get("opponent")
            if opp and len(allowed.get(opp, [])) >= 8:
                hist = [t[1][stat] for t in allowed[opp] if t[0] < day]
                league = [t[1][stat] for tm in allowed.values() for t in tm if t[0] < day]
                if len(hist) >= 8 and len(league) > 100:
                    feats["opp_allows"] = sgn * (float(np.mean(hist)) - float(np.mean(league))) / (float(np.std(league)) + 1e-9)
            pm = float(chk["p_market"])
            if not 0.02 < pm < 0.98:
                continue
            rec = {"date": day, "y": y, "pm": pm, "stat": stat, "side": side, "feats": feats, "gen": gen, "price": chk.get("price"), "event": r.get("event_id"), "who": who, "team": r.get("team"), "line": line}
            if chk.get("p_model") is not None:
                rec["feats"]["sim_vs_price"] = float(chk["p_model"]) - pm
            k = (r.get("event_id"), who, stat, side, line)
            if k not in rows or gen > rows[k]["gen"]:
                rows[k] = rec
    return list(rows.values())


def fit_offset_logit(X, y, off, l2=1.0, iters=50):
    b = np.zeros(X.shape[1] + 1)
    A = np.hstack([np.ones((len(X), 1)), X])
    pen = np.eye(len(b)) * l2
    pen[0, 0] = 0
    for _ in range(iters):
        p = 1 / (1 + np.exp(-(off + A @ b)))
        g = A.T @ (p - y) + pen @ b
        H = (A * (p * (1 - p))[:, None]).T @ A + pen
        step = np.linalg.solve(H, g)
        b -= step
        if np.abs(step).max() < 1e-8:
            break
    return b


def gain_ci(rows, names, cut, draws=4000):
    train = [r for r in rows if r["date"] < cut]
    test = [r for r in rows if r["date"] >= cut]
    def mat(rs):
        X = np.array([[r["feats"][n] for n in names] for r in rs])
        return X, np.array([r["y"] for r in rs]), np.log(np.array([r["pm"] for r in rs]) / (1 - np.array([r["pm"] for r in rs])))
    Xtr, ytr, otr = mat(train)
    mu, sd = Xtr.mean(0), Xtr.std(0) + 1e-9
    b = fit_offset_logit((Xtr - mu) / sd, ytr, otr)
    Xte, yte, ote = mat(test)
    p1 = 1 / (1 + np.exp(-(ote + b[0] + ((Xte - mu) / sd) @ b[1:])))
    p0 = 1 / (1 + np.exp(-ote))
    d = (p0 - yte) ** 2 - (p1 - yte) ** 2
    by = defaultdict(list)
    for r, v in zip(test, d):
        by[r["date"]].append(v)
    keys = list(by)
    rng = random.Random(7)
    means = []
    for _ in range(draws):
        s = n = 0
        for k in rng.choices(keys, k=len(keys)):
            s += sum(by[k]); n += len(by[k])
        means.append(s / n)
    means.sort()
    return len(train), len(test), float(d.mean()), means, b[1:].tolist()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sheets"); ap.add_argument("recon"); ap.add_argument("--json", default="")
    a = ap.parse_args()
    rows = build(a.sheets, a.recon)
    dates = sorted({r["date"] for r in rows})
    print("graded rows", len(rows), "dates", dates[0], dates[-1], "hit", np.mean([r["y"] for r in rows]).round(4), "mean price", np.mean([r["pm"] for r in rows]).round(4))
    cut = dates[int(len(dates) * 0.7)]
    names = ["form10", "projection", "vs_opponent", "minutes_trend", "rest_days", "season_level", "opp_allows", "sim_vs_price"]
    K = len(names)
    lo_q, hi_q = 0.025 / K, 1 - 0.025 / K
    out = {"rows": len(rows), "dates": [dates[0], dates[-1]], "train_before": cut, "features": {}}
    for n in names:
        sub = [r for r in rows if n in r["feats"]]
        if len(sub) < 400:
            print(n, "too few", len(sub)); continue
        ntr, nte, g, means, coef = gain_ci(sub, [n], cut)
        lo, hi = means[int(lo_q * len(means))], means[int(hi_q * len(means)) - 1]
        verdict = "HELPS" if lo > 0 else "NO GAIN (interval spans 0)" if hi >= 0 else "HURTS"
        print(f"{n:15s} rows {len(sub)} test {nte} gain {g:+.5f} adj-CI [{lo:+.5f},{hi:+.5f}] coef {coef[0]:+.3f}  {verdict}")
        out["features"][n] = {"rows": len(sub), "test": nte, "gain": round(g, 5), "ci_bonferroni": [round(lo, 5), round(hi, 5)], "coef": round(coef[0], 3), "verdict": verdict}
    full = [r for r in rows if all(n in r["feats"] for n in names)]
    if len(full) > 600:
        ntr, nte, g, means, coef = gain_ci(full, names, cut)
        print(f"ALL together rows {len(full)} test {nte} gain {g:+.5f} CI95 [{means[100]:+.5f},{means[3900]:+.5f}]")
        out["all_together"] = {"rows": len(full), "test": nte, "gain": round(g, 5), "ci95": [round(means[100], 5), round(means[3900], 5)]}
    # agreement: how many of the contextual signals favour the side taken
    sig = ["form10", "projection", "vs_opponent", "opp_allows", "season_level"]
    out["agreement"] = {}
    for need in (2, 3, 4):
        sub = [r for r in rows if sum(n in r["feats"] for n in sig) >= 4 and sum(r["feats"].get(n, 0) > 0 for n in sig) >= need]
        sub0 = [r for r in sub if sum(r["feats"].get(n, 0) > 0 for n in sig) == need]
        for label, s in ((f">= {need} of 5 favour the side", sub),):
            if len(s) < 100:
                continue
            by = defaultdict(list)
            for r in s:
                by[r["date"]].append(r["y"] - r["pm"])
            keys = list(by); rng = random.Random(7); m = []
            for _ in range(4000):
                t = c = 0
                for k in rng.choices(keys, k=len(keys)):
                    t += sum(by[k]); c += len(by[k])
                m.append(t / c)
            m.sort()
            res = {"n": len(s), "hit": round(float(np.mean([r["y"] for r in s])), 4), "priced": round(float(np.mean([r["pm"] for r in s])), 4),
                   "hit_minus_priced": round(float(np.mean([r["y"] - r["pm"] for r in s])), 4), "ci95": [round(m[100], 4), round(m[3900], 4)]}
            print(label, res)
            out["agreement"][label] = res
    # Same-game pairs: do two legs hit together more or less often than the product of their chances? (the parlay question)
    G = defaultdict(list)
    for r in rows:
        if r["pm"] >= 0.55:
            G[r["event"]].append(r)
    pairs = defaultdict(list)
    for ev, rs in G.items():
        for i in range(len(rs)):
            for j in range(i + 1, len(rs)):
                x, z = rs[i], rs[j]
                if x["date"] != z["date"] or (x["who"] == z["who"] and x["stat"] == z["stat"]):
                    continue
                kind = "same_player" if x["who"] == z["who"] else "teammates" if x["team"] == z["team"] else "opponents"
                dirn = "same_direction" if x["side"] == z["side"] else "opposite_direction"
                pairs[f"{kind}|{dirn}"].append((x["date"], ev, x["y"] * z["y"], x["pm"] * z["pm"]))
    out["pairs"] = {}
    for k, v in sorted(pairs.items()):
        v.sort()
        ds = sorted({t[0] for t in v}); cutp = ds[int(len(ds) * 0.7)]
        for label, sub in (("all", v), ("later_30pct", [t for t in v if t[0] >= cutp])):
            if len(sub) < 60:
                continue
            by = defaultdict(list)
            for t in sub:
                by[t[1]].append(t[2] - t[3])
            ks = list(by); rng = random.Random(7); m = []
            for _ in range(2000):
                tt = cc = 0
                for q in rng.choices(ks, k=len(ks)):
                    tt += sum(by[q]); cc += len(by[q])
                m.append(tt / cc)
            m.sort()
            res = {"pairs": len(sub), "games": len(ks), "joint": round(float(np.mean([t[2] for t in sub])), 4),
                   "if_independent": round(float(np.mean([t[3] for t in sub])), 4),
                   "diff": round(float(np.mean([t[2] - t[3] for t in sub])), 4), "ci95": [round(m[50], 4), round(m[1950], 4)]}
            out["pairs"][f"{k}|{label}"] = res
            print("pair", k, label, res)
    # Reliability of the no-vig price on ALL graded sheet props (not only Suggested), by band, with the return at the price shown.
    bands = []
    for lo, hi in ((0.0, 0.5), (0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 1.0)):
        v = [r for r in rows if lo <= r["pm"] < hi or (hi == 1.0 and r["pm"] >= lo)]
        if not v:
            continue
        priced = [r for r in v if r.get("price") is not None]
        def pu(px):
            return px / 100 if px > 0 else 100 / -px
        roi = (sum((pu(r["price"]) if r["y"] == 1 else -1) for r in priced) / len(priced)) if priced else None
        bands.append({"lo": lo, "hi": hi, "n": len(v), "stated": round(float(np.mean([r["pm"] for r in v])), 4),
                      "hit": round(float(np.mean([r["y"] for r in v])), 4),
                      "roi_pct": None if roi is None else round(100 * roi, 2), "roi_n": len(priced)})
    out["pool_bands"] = bands
    for b in bands:
        print("pool band", b)
    if a.json:
        json.dump(out, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
