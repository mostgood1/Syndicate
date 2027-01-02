"""NHL on-ice leads (plan: .syndicate/findings_2027-01-02_nhl_ice_leads.md). Ice-only tests from the cached play-by-play of
2026-27 regular-season games through 2026-12-13 (12-14 on is never read). Rules are fixed in the plan BEFORE this runs.
CHOOSE = games dated <= 2026-11-15, JUDGE = 2026-11-16..2026-12-13. No prices are used here; survivors become price tests."""
from __future__ import annotations

import argparse, glob, json, os, sys
from collections import defaultdict

import numpy as np

HERE = os.path.dirname(__file__)
sys.path[:0] = [HERE, os.path.dirname(HERE)]
from syndicate.features.nhl.goalie_gsax import game_goalie_shots  # noqa: E402

CUT = "2026-11-15"
LAST = "2026-12-13"


def secs(p):
    mm, ss = str(p.get("timeInPeriod") or "0:0").split(":")
    return (int(p["periodDescriptor"]["number"]) - 1) * 1200 + int(mm) * 60 + int(ss)


def boot(x, n=2000, seed=7):
    x = np.asarray(x, float)
    if len(x) < 3:
        return None
    rng = np.random.default_rng(seed)
    m = x[rng.integers(0, len(x), (n, len(x)))].mean(1)
    return [round(float(x.mean()), 3), round(float(np.percentile(m, 2.5)), 3), round(float(np.percentile(m, 97.5)), 3)]


def bootdiff(a, b, n=2000, seed=7):
    a, b = np.asarray(a, float), np.asarray(b, float)
    if len(a) < 3 or len(b) < 3:
        return None
    rng = np.random.default_rng(seed)
    d = a[rng.integers(0, len(a), (n, len(a)))].mean(1) - b[rng.integers(0, len(b), (n, len(b)))].mean(1)
    return [round(float(a.mean() - b.mean()), 3), round(float(np.percentile(d, 2.5)), 3), round(float(np.percentile(d, 97.5)), 3)]


def parse(pbp):
    hid, aid = pbp["homeTeam"]["id"], pbp["awayTeam"]["id"]
    plays = [p for p in pbp.get("plays", []) if p["periodDescriptor"]["number"] <= 3 and p["periodDescriptor"].get("periodType", "REG") == "REG"]
    plays.sort(key=lambda p: (secs(p), p.get("sortOrder", 0)))
    g = {"home": pbp["homeTeam"]["abbrev"], "away": pbp["awayTeam"]["abbrev"], "date": pbp["gameDate"][:10], "goals": [], "pens": [], "pull": {}, "hs": 0, "as": 0}
    hs = as_ = 0
    for p in plays:
        t = secs(p)
        code = str(p.get("situationCode") or "")
        k = p["typeDescKey"]
        if len(code) == 4 and p["periodDescriptor"]["number"] == 3:
            for side, idx, sc in (("away", 0, as_ - hs), ("home", 3, hs - as_)):
                if code[idx] == "0" and side not in g["pull"] and sc in (-1, -2):
                    g["pull"][side] = (3600 - t, -sc)
        if k == "goal":
            d = p.get("details", {})
            side = "home" if d.get("eventOwnerTeamId") == hid else "away"
            en = len(code) == 4 and ((side == "home" and code[0] == "0") or (side == "away" and code[3] == "0"))
            g["goals"].append((t, side, en))
            hs, as_ = (d.get("homeScore", hs), d.get("awayScore", as_))
        elif k == "penalty":
            d = p.get("details", {})
            if d.get("typeCode") in ("MIN", "BEN") and int(d.get("duration") or 0) in (2, 4):
                g["pens"].append((t, "home" if d.get("eventOwnerTeamId") == hid else "away"))
    g["hs"], g["as"] = hs, as_
    g["sc_at"] = lambda tt, gl=g["goals"]: (sum(1 for x in gl if x[0] <= tt and x[1] == "home"), sum(1 for x in gl if x[0] <= tt and x[1] == "away"))
    return g


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pbp", required=True)
    a = ap.parse_args()
    games, xg_rows = [], []
    for f in sorted(glob.glob(os.path.join(a.pbp, "*.json"))):
        try:
            p = json.load(open(f))
        except ValueError:
            continue
        d = (p.get("gameDate") or "")[:10]
        if not d or d > LAST or str(p.get("gameType")) != "2":
            continue
        g = parse(p)
        g["id"] = os.path.basename(f)[:-5]
        games.append(g)
        rows = game_goalie_shots(p)
        if rows:
            agg = defaultdict(lambda: [0.0, 0.0])
            for gk, x, ga in rows:              # one row per SHOT: sum to one line per goalie per game
                agg[gk][0] += x
                agg[gk][1] += ga
            for gk, (x, ga) in agg.items():
                if x >= 1.0:                    # a start, not a relief appearance with a handful of shots
                    xg_rows.append((d, gk, x, ga))
    games.sort(key=lambda g: (g["date"], g["id"]))
    ch = [g for g in games if g["date"] <= CUT]
    ju = [g for g in games if g["date"] > CUT]
    out = {"games": len(games), "choose": len(ch), "judge": len(ju)}

    # ---- EN: one-goal regulation games (margin ignoring empty-net goals) -> share that got an empty-net goal by the leader
    def en_share(gs):
        n = k = 0
        for g in gs:
            hs = sum(1 for x in g["goals"] if x[1] == "home" and not x[2]); as_ = sum(1 for x in g["goals"] if x[1] == "away" and not x[2])
            if abs(hs - as_) == 1:
                lead = "home" if hs > as_ else "away"
                n += 1
                k += any(x[2] and x[1] == lead for x in g["goals"])
        return {"one_goal_games": n, "with_empty_net_goal_by_leader": k, "share": round(k / max(n, 1), 3)}
    out["EN"] = {"model": 0.3006, "choose": en_share(ch), "judge": en_share(ju)}

    # ---- L1 goalie pull timing
    def pulls(gs, margin):
        by = defaultdict(list)
        for g in gs:
            for side, (rem, m) in g["pull"].items():
                if m == margin:
                    by[g[side]].append(rem)
        return by
    res = {}
    for m in (1, 2):
        pc, pj = pulls(ch, m), pulls(ju, m)
        allc = [x for v in pc.values() for x in v]
        allj = [x for v in pj.values() for x in v]
        common = [t for t in pc if t in pj and len(pc[t]) >= 3 and len(pj[t]) >= 3]
        corr = float(np.corrcoef([np.mean(pc[t]) for t in common], [np.mean(pj[t]) for t in common])[0, 1]) if len(common) > 5 else None
        res[f"down{m}"] = {"pulls_choose": len(allc), "mean_seconds_left_choose": round(float(np.mean(allc)), 1) if allc else None,
                           "pulls_judge": len(allj), "mean_seconds_left_judge": round(float(np.mean(allj)), 1) if allj else None,
                           "sd_of_team_means_choose": round(float(np.std([np.mean(v) for v in pc.values() if len(v) >= 3])), 1),
                           "teams_with_3plus_both_windows": len(common), "team_mean_corr_choose_vs_judge": None if corr is None else round(corr, 2)}
    # early pullers (top third of down-1 mean seconds-left in CHOOSE, >=4 pulls); judge: games where such a team trails by 1 with 6:00 left
    pc = pulls(ch, 1)
    means = {t: np.mean(v) for t, v in pc.items() if len(v) >= 4}
    if means:
        cutv = np.percentile(list(means.values()), 67)
        early = {t for t, v in means.items() if v >= cutv}
        res["early_pullers"] = sorted(early)
        rows_e, rows_o = [], []
        for g in ju:
            hs, as_ = g["sc_at"](3600 - 360)
            for side, sc in (("home", as_ - hs), ("away", hs - as_)):
                if sc == 1:
                    late = [x for x in g["goals"] if x[0] > 3240]
                    tied = 1.0 if g["hs"] == g["as"] else 0.0
                    (rows_e if g[side] in early else rows_o).append((len(late), tied))
        res["judge_trailing_by_1_at_6min"] = {"early_pullers": {"games": len(rows_e), "late_goals": boot([r[0] for r in rows_e]), "tied_at_end": boot([r[1] for r in rows_e])},
                                              "others": {"games": len(rows_o), "late_goals": boot([r[0] for r in rows_o]), "tied_at_end": boot([r[1] for r in rows_o])},
                                              "late_goals_diff": bootdiff([r[0] for r in rows_e], [r[0] for r in rows_o])}
    out["L1_goalie_pull"] = res

    # ---- L2 goalie first start after a heavy night
    last = {}
    heavy, normal, b2b = [], [], []
    for d, gk, x, ga in sorted(xg_rows):
        prev = last.get(gk)
        if prev is not None and d > CUT:
            pd_, px, pga = prev
            gap = (np.datetime64(d) - np.datetime64(pd_)).astype(int)
            over = ga - x
            is_heavy = (pga >= 5) or (px >= 3.5)
            (heavy if is_heavy else normal).append(over)
            if gap == 1:
                b2b.append(over)
        last[gk] = (d, x, ga)
    out["L2_goalie_after_heavy_night"] = {"rule": "previous start GA>=5 or xG faced>=3.5", "heavy": {"starts": len(heavy), "goals_minus_xg": boot(heavy)},
                                          "normal": {"starts": len(normal), "goals_minus_xg": boot(normal)}, "diff": bootdiff(heavy, normal),
                                          "back_to_back_start": {"starts": len(b2b), "goals_minus_xg": boot(b2b)}}

    # ---- L3 second period after a penalty-heavy first period
    def l3(gs):
        hv, nm = [], []
        for g in gs:
            p1 = sum(1 for t, _ in g["pens"] if t < 1200)
            p2g = sum(1 for x in g["goals"] if 1200 <= x[0] < 2400)
            (hv if p1 >= 5 else nm).append(p2g)
        return hv, nm
    hc, nc = l3(ch); hj, nj = l3(ju)
    out["L3_second_period_after_penalty_run"] = {"rule": "first period has 5+ minor penalties (both teams)", "choose": {"heavy": len(hc), "p2_goals": boot(hc), "others": boot(nc)},
                                                  "judge": {"heavy": len(hj), "p2_goals": boot(hj), "others": boot(nj), "diff": bootdiff(hj, nj)}}

    # ---- O3 goal hazard by minute (late-period bump) and O4 clustering after a goal
    def minute(gs):
        c = np.zeros(60); ng = len(gs)
        for g in gs:
            for t, _, _ in g["goals"]:
                c[min(59, t // 60)] += 1
        per = c.reshape(3, 20)
        first2 = per[:, :2].sum() / (3 * 2 * ng); last2 = per[:, 18:].sum() / (3 * 2 * ng); mid = per[:, 2:18].sum() / (3 * 16 * ng)
        return {"goals_per_game_minute_first2": round(float(first2), 4), "last2": round(float(last2), 4), "middle": round(float(mid), 4),
                "last2_over_middle": round(float(last2 / mid), 3), "first2_over_middle": round(float(first2 / mid), 3)}
    out["O3_period_edges"] = {"choose": minute(ch), "judge": minute(ju)}
    def clus(gs):
        n = k = 0; lam_sum = 0.0
        for g in gs:
            tg = [x[0] for x in g["goals"]]
            rate = len(tg) / 3600.0
            for i, t in enumerate(tg[:-1]):
                n += 1
                k += (tg[i + 1] - t) <= 120 and (tg[i + 1] // 1200 == t // 1200)
                lam_sum += 1 - np.exp(-rate * 120)
        return {"goals_followed": n, "next_goal_within_2min_same_period": round(k / n, 3), "expected_at_game_rate": round(lam_sum / n, 3)}
    out["O4_goal_clustering"] = {"choose": clus(ch), "judge": clus(ju)}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
