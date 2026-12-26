#!/usr/bin/env python3
"""Registered test (rules: .syndicate/signal_scoring_prereg_2026-12-26.md, incl. the dated amendment): NBA pregame props.

Result 1: does a price-free signal score improve the chance on unseen games (log loss, tercile hit rate), beside the market's own chance?
Result 2: does the top tier pay at DraftKings/Fanatics prices?
Read-only. Inputs: ~/ledgers/nba_q/q_<date>.jsonl.gz (quote series, local), ~/espn_nba_box/box_<date>.csv. Writes one JSON + prints.
Memory is small (one day's last quotes at a time). Run: nice -n 19 python scripts/signal_score_test_nba_props.py --out result.json
"""
from __future__ import annotations

import argparse, csv, glob, gzip, json, math, os, random, re, statistics, unicodedata
from collections import defaultdict
from datetime import datetime, timedelta

SPLIT = "2026-12-01"
SHIFT_A, SHIFT_B = -0.0319, 0.0418  # PR 413 honest-edge fit, frozen
STAT = {
    "player_points": lambda r: r["pts"], "player_rebounds": lambda r: r["reb"], "player_assists": lambda r: r["ast"],
    "player_threes": lambda r: r["threes"],
    "player_points_rebounds": lambda r: r["pts"] + r["reb"], "player_points_assists": lambda r: r["pts"] + r["ast"],
    "player_rebounds_assists": lambda r: r["reb"] + r["ast"], "player_points_rebounds_assists": lambda r: r["pts"] + r["reb"] + r["ast"],
}
GROUP = {"player_points": "points", "player_rebounds": "rebounds", "player_assists": "assists", "player_threes": "threes"}
FAMILIES = {"form": [0, 1, 2], "minutes": [3], "situation": [4, 5, 6], "role": [7]}
FEATS = ["form_l10", "form_l5_vs_l10", "form_season", "min_trend", "b2b", "rest", "home", "starter"]


def nk(name: str) -> str:
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z ]", "", s)
    s = re.sub(r"\b(jr|sr|ii|iii|iv)\b", "", s)
    return " ".join(s.split())


def load_box(path):
    by = defaultdict(list)  # player key -> list of dict rows by date
    for f in sorted(glob.glob(os.path.join(path, "box_*.csv"))):
        with open(f, newline="") as fh:
            for r in csv.DictReader(fh):
                try:
                    if int(float(r.get("dnp") or 0)) == 1 or float(r["min"]) <= 0:
                        continue
                    row = {"date": r["date"], "game_id": r["game_id"], "team": r["team"], "opp": r.get("opp"), "home": int(float(r["home"] or 0)),
                           "start": int(float(r["starter"] or 0)), "min": float(r["min"]), "pts": float(r["pts"]), "reb": float(r["reb"]),
                           "ast": float(r["ast"]), "threes": float(r["threes"] or 0)}
                except (ValueError, KeyError):
                    continue
                by[nk(r["player_name"])].append(row)
    for v in by.values():
        v.sort(key=lambda x: x["date"])
    return by


def features(hist, d, market, line):
    prior = [h for h in hist if h["date"] < d]
    if len(prior) < 8:
        return None
    f = STAT[market]
    l10 = prior[-10:]; l5 = prior[-5:]
    m10 = statistics.fmean(f(h) for h in l10); m5 = statistics.fmean(f(h) for h in l5)
    ms = statistics.fmean(f(h) for h in prior[-40:])
    scale = max(1.0, float(line))
    last = datetime.fromisoformat(prior[-1]["date"]); cur = datetime.fromisoformat(d)
    rest = (cur - last).days
    return [(m10 - line) / scale, (m5 - m10) / scale, (ms - line) / scale,
            (statistics.fmean(h["min"] for h in l5) - statistics.fmean(h["min"] for h in l10)) / 10.0,
            1.0 if rest <= 1 else 0.0, min(rest, 7) / 7.0, 0.0,  # home flag of the game itself is set by the caller
            statistics.fmean(h["start"] for h in l10)]


def rows_for_day(path, box, d):
    last = {}
    with gzip.open(path, "rt") as fh:
        for l in fh:
            try:
                r = json.loads(l)
            except ValueError:
                continue
            if r.get("kind") != "prop" or r.get("market") not in STAT or r.get("selection") not in ("over", "under"):
                continue
            ct = r["commence_time"].replace("Z", "+00:00"); cap = r["captured_at"]
            try:
                cdt = datetime.fromisoformat(ct); kdt = datetime.fromisoformat(cap)
            except ValueError:
                continue
            gap = (cdt - kdt).total_seconds() / 60.0
            if gap < 10 or gap > 360:
                continue
            ln = r.get("line")
            if ln is None or ln != ln:
                continue
            key = (r["event_id"], r["market"], nk(r["player_name"]), float(ln), r["bookmaker"], r["selection"])
            cur = last.get(key)
            if cur is None or cap > cur[0]:
                last[key] = (cap, int(r["price"]), r["date"], r["home_team"], r["commence_time"], r["player_name"])
    # group two-sided
    lines = defaultdict(lambda: defaultdict(dict))
    meta = {}; meta2 = {}
    for (ev, mk, pl, ln, bk, sel), (cap, px, date, home, cts, pname) in last.items():
        lines[(ev, mk, pl, ln)][bk][sel] = px
        meta[(ev, mk, pl, ln)] = date
        meta2[(ev, mk, pl, ln)] = (cts, pname)
    out = []
    for (ev, mk, pl, ln), books in lines.items():
        fairs = []
        for bk, s in books.items():
            if "over" in s and "under" in s:
                po, pu = imp(s["over"]), imp(s["under"])
                if po and pu:
                    fairs.append(po / (po + pu))
        if len(fairs) < 2:
            continue
        fair = statistics.median(fairs)
        hist = box.get(pl)
        if not hist:
            continue
        date = meta[(ev, mk, pl, ln)]
        res = [h for h in hist if h["date"] == date]
        if not res:
            continue
        v = STAT[mk](res[0])
        if v == ln:
            continue
        x = features(hist, date, mk, ln)
        if x is None:
            continue
        x[6] = float(res[0]["home"])  # home flag of THIS game (known pregame)
        dk = books.get("draftkings", {}); fd = books.get("fanatics", {})
        out.append({"ev": ev, "mk": mk, "date": date, "fair": fair, "y": 1.0 if v > ln else 0.0, "x": x, "pl": pl, "ln": ln, "ct": meta2[(ev, mk, pl, ln)][0], "pname": meta2[(ev, mk, pl, ln)][1], "team": res[0]["team"], "opp": res[0].get("opp"), "gid": res[0]["game_id"],
                    "dk_o": dk.get("over"), "dk_u": dk.get("under"), "fd_o": fd.get("over"), "fd_u": fd.get("under")})
    return out


def imp(a):
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)


def dec(a):
    return 1 + a / 100 if a > 0 else 1 + 100 / -a


def logit(p):
    p = min(1 - 1e-6, max(1e-6, p)); return math.log(p / (1 - p))


def sig(z):
    return 1 / (1 + math.exp(-z))


def fit_ridge(X, y, off, lam=10.0, iters=30):
    import numpy as np
    X = np.array(X); y = np.array(y); off = np.array(off)
    mu = X.mean(0); sd = X.std(0) + 1e-9; Z = (X - mu) / sd
    Z1 = np.hstack([np.ones((len(Z), 1)), Z]); b = np.zeros(Z1.shape[1])
    P = np.eye(Z1.shape[1]) * lam; P[0, 0] = 0
    for _ in range(iters):
        p = 1 / (1 + np.exp(-(Z1 @ b + off)))
        W = p * (1 - p) + 1e-9
        g = Z1.T @ (y - p) - P @ b
        H = Z1.T @ (Z1 * W[:, None]) + P
        step = np.linalg.solve(H, g); b = b + step
        if abs(step).max() < 1e-7:
            break
    return {"b": b.tolist(), "mu": mu.tolist(), "sd": sd.tolist()}


def predict(m, X, off):
    import numpy as np
    Z = (np.array(X) - np.array(m["mu"])) / np.array(m["sd"])
    z = np.hstack([np.ones((len(Z), 1)), Z]) @ np.array(m["b"]) + np.array(off)
    return 1 / (1 + np.exp(-z)), Z * np.array(m["b"][1:])  # probability and per-feature logit contributions


def cluster_ci(rows, stat_fn, B=1000, seed=7):
    by = defaultdict(list)
    for r in rows:
        by[r["ev"]].append(r)
    keys = list(by); rnd = random.Random(seed); vals = []
    for _ in range(B):
        samp = [r for k in (rnd.choice(keys) for _ in keys) for r in by[k]]
        vals.append(stat_fn(samp))
    vals.sort()
    return stat_fn(rows), vals[int(0.025 * B)], vals[int(0.975 * B) - 1]


def logloss(p, y):
    p = min(1 - 1e-9, max(1e-9, p)); return -(y * math.log(p) + (1 - y) * math.log(1 - p))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="signal_score_nba_props_result.json")
    ap.add_argument("--quotes", default=os.path.expanduser("~/ledgers/nba_q")); ap.add_argument("--box", default=os.path.expanduser("~/espn_nba_box"))
    ap.add_argument("--max-days", type=int, default=0, help="debug only: limit days (fit side only is NOT evaluated)")
    a = ap.parse_args()
    box = load_box(a.box)
    files = sorted(glob.glob(os.path.join(a.quotes, "q_*.jsonl.gz")))
    if a.max_days:
        files = files[:a.max_days]
    data = []
    for f in files:
        data += rows_for_day(f, box, os.path.basename(f)[2:12])
    fit = [r for r in data if r["date"] < SPLIT]; test = [r for r in data if r["date"] >= SPLIT]
    res = {"rows": len(data), "fit": len(fit), "test": len(test), "games_test": len({r["ev"] for r in test}),
           "tries": {"predictors": 3, "market_groups": 5, "tier_rules": 1}}
    print(json.dumps(res))
    if a.max_days or len(fit) < 500 or len(test) < 500:
        res["status"] = "UNREADABLE: fewer than 500 fit or test lines"; json.dump(res, open(a.out, "w"), indent=1); return
    mA = fit_ridge([r["x"] for r in fit], [r["y"] for r in fit], [0.0] * len(fit))                       # signals only, no price
    mC = fit_ridge([r["x"] for r in fit], [r["y"] for r in fit], [logit(r["fair"]) for r in fit])       # market prior + signals
    pA, _ = predict(mA, [r["x"] for r in test], [0.0] * len(test))
    pC, contrib = predict(mC, [r["x"] for r in test], [logit(r["fair"]) for r in test])
    for i, r in enumerate(test):
        r["pA"], r["pC"], r["contrib"] = float(pA[i]), float(pC[i]), contrib[i]
    ll = lambda f: (lambda rows: statistics.fmean(logloss(f(r), r["y"]) for r in rows))
    res["logloss"] = {"market": ll(lambda r: r["fair"])(test), "signals_only": ll(lambda r: r["pA"])(test), "market_plus_signals": ll(lambda r: r["pC"])(test)}
    res["gain_C_vs_market"] = cluster_ci(test, lambda rows: statistics.fmean(logloss(r["fair"], r["y"]) - logloss(r["pC"], r["y"]) for r in rows))
    res["gain_A_vs_market"] = cluster_ci(test, lambda rows: statistics.fmean(logloss(r["fair"], r["y"]) - logloss(r["pA"], r["y"]) for r in rows))
    def tercile(field):
        def stat(rows):
            sc = sorted(rows, key=lambda r: -max(r[field], 1 - r[field])); n = len(sc) // 3
            hit = lambda rs: statistics.fmean((r["y"] if r[field] >= 0.5 else 1 - r["y"]) for r in rs)
            return hit(sc[:n]) - hit(sc[-n:])
        return stat
    res["tercile_hit_top_minus_bottom"] = {k: cluster_ci(test, tercile(k)) for k in ("fair", "pA", "pC")}
    groups = {}
    for g in ["points", "rebounds", "assists", "threes", "combos"]:
        rows = [r for r in test if GROUP.get(r["mk"], "combos") == g]
        if len(rows) >= 150:
            groups[g] = {"n": len(rows), "gain_C": cluster_ci(rows, lambda rs: statistics.fmean(logloss(r["fair"], r["y"]) - logloss(r["pC"], r["y"]) for r in rs))}
    res["by_group"] = groups
    picks = []
    for r in test:
        side = "o" if r["pC"] >= 0.5 else "u"
        p = r["pC"] if side == "o" else 1 - r["pC"]; fs = r["fair"] if side == "o" else 1 - r["fair"]
        if p - fs < 0.02:
            continue
        sign = 1 if side == "o" else -1
        agree = sum(1 for idxs in FAMILIES.values() if sum(r["contrib"][i] for i in idxs) * sign > 0)
        px = [r.get(f"{b}_{side}") for b in ("dk", "fd") if r.get(f"{b}_{side}") is not None]
        if agree < 3 or not px:
            continue
        best = max(px, key=dec)
        honest = 100 * ((fs + SHIFT_A + SHIFT_B * fs) * dec(best) - 1)
        if honest < 0:
            continue
        win = r["y"] if side == "o" else 1 - r["y"]
        picks.append({"ev": r["ev"], "roi": (dec(best) - 1) if win else -1.0})
    res["tier"] = {"picks": len(picks), "games": len({p["ev"] for p in picks})}
    if picks:
        res["tier"]["roi"] = cluster_ci(picks, lambda ps: statistics.fmean(p["roi"] for p in ps))
    res["coef_C"] = dict(zip(["intercept"] + FEATS, mC["b"]))
    json.dump(res, open(a.out, "w"), indent=1, default=str); print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
