#!/usr/bin/env python3
"""Registered test A3 (rules: .syndicate/signal_scoring_prereg_2026-12-26.md): NBA pregame props, second version.
Adds values SAVED BEFORE TIP: the sim's probability (opportunity_population), own injury status and teammates out (news/nba/injuries event log),
matchup (opponent points allowed, game pace from box scores before the date). Dropped: the minutes projection (not saved before tip).
Inputs: the A1 line set, ~/pregame_v2/pop_nba_pre.json (sim), ~/pregame_v2/inj_*.jsonl (injury events). Read-only, one job, small memory."""
from __future__ import annotations

import argparse, glob, json, math, os, statistics, sys
from collections import defaultdict
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
from signal_score_test_nba_props import (rows_for_day, load_box, nk, logit, fit_ridge, predict, cluster_ci, logloss, dec, SPLIT, SHIFT_A, SHIFT_B, GROUP)  # noqa: E402
from signal_score_test_nba_live import ABBR  # noqa: E402

OUT = {"Out", "Injured Reserve", "Suspension"}
QUES = {"Day-To-Day", "Questionable", "Doubtful", "Probable"}
FAM = {"form": [0, 1, 2], "minutes": [3], "situation": [4, 5, 6], "role": [7], "sim": [8], "availability": [9, 10], "matchup": [11, 12], "officials": [13, 14]}
NEW = ["sim_gap", "own_questionable", "mates_out_min", "opp_allow", "pace", "ref_fta", "ref_pts"]


def inj_timeline(home):
    ev = []
    for f in sorted(glob.glob(home + "/pregame_v2/inj_*.jsonl")):
        for l in open(f):
            try:
                r = json.loads(l)
            except ValueError:
                continue
            ev.append(r)
    ev.sort(key=lambda r: r["captured_at"])
    tl = defaultdict(list)  # (team abbr, nk name) -> [(captured_at, status)]
    for r in ev:
        ab = ABBR.get(r.get("team"))
        if not ab:
            continue
        st = "Active" if r.get("event") == "cleared" else r.get("status")
        tl[(ab, nk(r["athlete"]))].append((r["captured_at"], st))
    return tl


def status_at(tl, ab, name, cutoff_iso):
    last = None
    for ts, st in tl.get((ab, name), []):
        if ts <= cutoff_iso:
            last = st
        else:
            break
    return last


def team_games(path):
    import csv
    tg = defaultdict(dict)
    for f in sorted(glob.glob(os.path.join(path, "box_*.csv"))):
        with open(f, newline="") as fh:
            for r in csv.DictReader(fh):
                try:
                    tg[r["team"]][(r["date"], r["game_id"])] = (float(r["team_pts"]), float(r["opp_pts"]))
                except (ValueError, KeyError):
                    continue
    return {t: [v for _, v in sorted(g.items())] and sorted(g.items()) for t, g in tg.items()}


def mean_last(tg, team, date, idx, n=10):
    games = [v for (d, _), v in tg.get(team, []) if d < date][-n:]
    return statistics.fmean(g[idx] for g in games) if len(games) >= 5 else None


INJ = {}


def load_refs(home):
    import csv, gzip, re
    crew = {}
    with open(home + "/funnel_tables/nba_pregame_info_2026_27.csv", newline="") as fh:
        for r in csv.DictReader(fh):
            names = [re.sub(r"\s*\(#\d+\)", "", r[k]).strip() for k in ("ref_crew_chief", "ref_referee", "ref_umpire") if r.get(k)]
            if names:
                crew[r["event_id"]] = names
            INJ[r["event_id"]] = {r["home"]: r.get("inj_home_out_at_tip"), r["away"]: r.get("inj_away_out_at_tip")}
    per = defaultdict(list); fta_all = []; pts_all = []; outs = {}
    with gzip.open(home + "/funnel_tables/nba_referee_games_2023_24_to_now.csv.gz", "rt", newline="") as fh:
        for r in csv.DictReader(fh):
            try:
                fta, pts = float(r["total_fta"]), float(r["total_points"])
            except ValueError:
                continue
            fta_all.append(fta); pts_all.append(pts)
            for k in ("ref_1", "ref_2", "ref_3"):
                if r.get(k):
                    per[r[k].strip()].append((r["date"], fta, pts))
    return crew, per, statistics.fmean(fta_all), statistics.fmean(pts_all)


def crew_feats(crew, per, lf, lp, gid, date):
    names = crew.get(gid)
    if not names:
        return None
    f, p = [], []
    for n in names:
        h = [x for x in per.get(n, []) if x[0] < date]
        if len(h) >= 10:
            f.append(statistics.fmean(x[1] for x in h)); p.append(statistics.fmean(x[2] for x in h))
    if not f:
        return None
    return [(statistics.fmean(f) - lf) / 10.0, (statistics.fmean(p) - lp) / 10.0]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="signal_score_nba_pregame_v2_result.json")
    a = ap.parse_args(); home = os.path.expanduser("~")
    box = load_box(home + "/espn_nba_box"); tl = inj_timeline(home); tg = team_games(home + "/espn_nba_box")
    sim = {r["k"]: r for r in json.load(open(home + "/pregame_v2/pop_nba_pre.json"))}
    crew, per, lf, lp = load_refs(home)
    league_pf = statistics.fmean(v[0] for t in tg.values() for _, v in t[-200:]) if tg else 115.0
    rows = []
    for f in sorted(glob.glob(home + "/ledgers/nba_q/q_*.jsonl.gz")):
        rows += rows_for_day(f, box, os.path.basename(f)[2:12])
    base = len(rows); keep = []
    for r in rows:
        pn = r["pname"].lower(); ln = r["ln"]
        ks = [f"{r['ev']}|{r['mk']}|{pn}|full|{sd}|{fmt}" for sd in ("over", "under") for fmt in (repr(ln), str(int(ln)) if ln == int(ln) else repr(ln))]
        mo = next((sim[k] for k in ks[:2] if k in sim), None); mu = next((sim[k] for k in ks[2:] if k in sim), None)
        if mo:
            p_over = mo["mp"]
        elif mu:
            p_over = 1 - mu["mp"]
        else:
            continue
        ab = r["team"]; opp = r["opp"]
        if not ab or not opp:
            continue
        cutoff = datetime.fromisoformat(r["ct"].replace("Z", "+00:00")).timestamp() - 600
        cutoff_iso = datetime.utcfromtimestamp(cutoff).strftime("%Y-%m-%dT%H:%M:%SZ")
        own = status_at(tl, ab, r["pl"], cutoff_iso)
        if own in OUT:
            continue
        mates = 0.0; n_out = 0
        for (t, nm), evs in tl.items():
            if t == ab and status_at(tl, t, nm, cutoff_iso) in OUT:
                n_out += 1
            if t == ab and nm != r["pl"] and status_at(tl, t, nm, cutoff_iso) in OUT:
                hist = [h for h in box.get(nm, []) if h["date"] < r["date"]][-10:]
                if len(hist) >= 3:
                    mates += statistics.fmean(h["min"] for h in hist)
        oa = mean_last(tg, opp, r["date"], 1); tf = mean_last(tg, ab, r["date"], 0); ta = mean_last(tg, ab, r["date"], 1); of = mean_last(tg, opp, r["date"], 0)
        if None in (oa, tf, ta, of):
            continue
        rf = crew_feats(crew, per, lf, lp, r["gid"], r["date"])
        if rf is None:
            continue
        new = [logit(p_over) - logit(r["fair"]), 1.0 if own in QUES else 0.0, mates / 48.0, (oa - league_pf) / 10.0, ((tf + ta + of + oa) / 2.0 - 2 * league_pf) / 10.0] + rf
        r2 = dict(r); r2["n_out"] = n_out; r2["x1"] = r["x"]; r2["x2"] = r["x"] + new; keep.append(r2)
    res = {"a1_lines": base, "with_sim_and_context": len(keep), "tries": {"predictors": 4, "groups": 5}}
    seen = {}; 
    for r in keep:
        if r["date"] >= SPLIT and r["gid"] in INJ and r["team"] in INJ[r["gid"]] and INJ[r["gid"]][r["team"]] not in (None, ""):
            seen[(r["gid"], r["team"])] = (r["n_out"], int(float(INJ[r["gid"]][r["team"]])))
    res["injury_crosscheck_test_team_games"] = {"n": len(seen), "agree_exact": (sum(1 for a_, b_ in seen.values() if a_ == b_) / len(seen)) if seen else None}
    fit = [r for r in keep if r["date"] < SPLIT]; test = [r for r in keep if r["date"] >= SPLIT]
    res.update({"fit": len(fit), "test": len(test), "games_test": len({r["ev"] for r in test})})
    if len(fit) < 500 or len(test) < 500:
        res["status"] = "UNREADABLE"; json.dump(res, open(a.out, "w"), indent=1); print(json.dumps(res)); return
    ytr = [r["y"] for r in fit]; off = [logit(r["fair"]) for r in fit]
    mA = fit_ridge([r["x2"] for r in fit], ytr, [0.0] * len(fit)); m1 = fit_ridge([r["x1"] for r in fit], ytr, off); m2 = fit_ridge([r["x2"] for r in fit], ytr, off)
    offt = [logit(r["fair"]) for r in test]
    pA, _ = predict(mA, [r["x2"] for r in test], [0.0] * len(test)); p1, _ = predict(m1, [r["x1"] for r in test], offt); p2, c2 = predict(m2, [r["x2"] for r in test], offt)
    for i, r in enumerate(test):
        r["pA"], r["p1"], r["p2"], r["contrib"] = float(pA[i]), float(p1[i]), float(p2[i]), c2[i]
    ll = lambda f: statistics.fmean(logloss(f(r), r["y"]) for r in test)
    res["logloss"] = {"market": ll(lambda r: r["fair"]), "signals_only_with_new": ll(lambda r: r["pA"]), "market_plus_A1": ll(lambda r: r["p1"]), "market_plus_A1_and_new": ll(lambda r: r["p2"])}
    gain = lambda fld: cluster_ci(test, lambda rs: statistics.fmean(logloss(r["fair"], r["y"]) - logloss(r[fld], r["y"]) for r in rs))
    res["gain_vs_market"] = {"A1_signals": gain("p1"), "A1_plus_new": gain("p2"), "signals_only_with_new": gain("pA")}
    res["gain_new_over_A1"] = cluster_ci(test, lambda rs: statistics.fmean(logloss(r["p1"], r["y"]) - logloss(r["p2"], r["y"]) for r in rs))
    def ter(field):
        def s(rs):
            sc = sorted(rs, key=lambda r: -max(r[field], 1 - r[field])); n = len(sc) // 3
            hit = lambda x: statistics.fmean((r["y"] if r[field] >= 0.5 else 1 - r["y"]) for r in x)
            return hit(sc[:n]) - hit(sc[-n:])
        return s
    res["tercile_hit_top_minus_bottom"] = {k: cluster_ci(test, ter(k)) for k in ("fair", "pA", "p1", "p2")}
    res["by_group"] = {}
    for g in ["points", "rebounds", "assists", "threes", "combos"]:
        sub = [r for r in test if GROUP.get(r["mk"], "combos") == g]
        if len(sub) >= 150:
            res["by_group"][g] = {"n": len(sub), "gain_p2": cluster_ci(sub, lambda rs: statistics.fmean(logloss(r["fair"], r["y"]) - logloss(r["p2"], r["y"]) for r in rs))}
    # sim alone vs market on the same lines (sim chance vs fair)
    for r in test:
        r["psim"] = min(0.999, max(0.001, sig_from_gap(r)))
    res["logloss"]["sim_probability_alone"] = ll(lambda r: r["psim"])
    picks = {}
    for r in test:
        side = "o" if r["p2"] >= 0.5 else "u"; p = r["p2"] if side == "o" else 1 - r["p2"]; fs = r["fair"] if side == "o" else 1 - r["fair"]
        if p - fs < 0.02:
            continue
        sign = 1 if side == "o" else -1
        agree = sum(1 for idxs in FAM.values() if sum(r["contrib"][i] for i in idxs) * sign > 0)
        px = [r.get(f"{b}_{side}") for b in ("dk", "fd") if r.get(f"{b}_{side}") is not None]
        if agree < 3 or not px:
            continue
        best = max(px, key=dec)
        if 100 * ((fs + SHIFT_A + SHIFT_B * fs) * dec(best) - 1) < 0:
            continue
        key = (r["ev"], r["pl"], r["mk"])
        if key in picks:
            continue
        win = r["y"] if side == "o" else 1 - r["y"]
        picks[key] = {"ev": r["ev"], "roi": (dec(best) - 1) if win else -1.0}
    pl = list(picks.values()); res["tier"] = {"picks": len(pl), "games": len({p["ev"] for p in pl})}
    if pl:
        res["tier"]["roi"] = cluster_ci(pl, lambda ps: statistics.fmean(p["roi"] for p in ps))
    res["coef_p2"] = dict(zip(["intercept", "form_l10", "form_l5_vs_l10", "form_season", "min_trend", "b2b", "rest", "home", "starter"] + NEW, m2["b"]))
    json.dump(res, open(a.out, "w"), indent=1, default=str); print(json.dumps(res, indent=1, default=str))


def sig_from_gap(r):
    z = r["x2"][8] + logit(r["fair"])
    return 1 / (1 + math.exp(-z))


if __name__ == "__main__":
    main()
