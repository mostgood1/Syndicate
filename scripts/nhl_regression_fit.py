"""NHL flat-number fix test (plan: .syndicate/findings_2027-01-01_nhl_flatness_fix_plan.md). Lever: ProjectionProfile.regression.
Clean raw numbers (ratings through D-1). FIT 2026-10-07..11-15, TEST 2026-11-16..12-13. 12-14 on never read.
Writes one row per game with the raw win chance, model total and over chance at every grid value."""
from __future__ import annotations
import argparse, glob, json, os, sys
from dataclasses import replace
from pathlib import Path

import numpy as np, pandas as pd

HERE = os.path.dirname(__file__)
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import nhl_package_combined_test as T  # noqa: E402
from nhl_rest_travel_features import build  # noqa: E402
from nhl_shot_quality_build import load_boxes  # noqa: E402
from nhl_rest_travel_stage_bc import load_close  # noqa: E402
from syndicate.features.nhl.inseason_team_xg import (CURRENT_TO_PRIOR_SCALE, PRIOR_SCOREADJ_RATIO, blend, game_xg_scoreadj, _read_prior)  # noqa: E402
from syndicate.features.nhl.sim_engine.hockeysim import HockeyTeamFeatures, build_game_prediction  # noqa: E402
from syndicate.features.nhl.sim_engine.hockeysim.projection import project_game, NHL_PROJECTION_PROFILE  # noqa: E402
from syndicate.features.nhl import package_switches as pkg  # noqa: E402

GRID = [0.25, 0.20, 0.15, 0.10, 0.05, 0.0]


def main():
    ap = argparse.ArgumentParser()
    for k in ("games", "pred", "quotes", "box", "pbp", "prior", "out"):
        ap.add_argument("--" + k, required=True, nargs="+" if k == "games" else None)
    a = ap.parse_args()
    prior = _read_prior(Path(a.prior))
    prior_adj = {t: (f * PRIOR_SCOREADJ_RATIO.get(t, (1, 1))[0], x * PRIOR_SCOREADJ_RATIO.get(t, (1, 1))[1]) for t, (f, x) in prior.items()}
    per = []
    for f in glob.glob(os.path.join(a.pbp, "*.json")):
        try:
            p = json.load(open(f))
        except ValueError:
            continue
        if (p.get("gameDate") or "") > "2026-12-13":
            continue
        r = game_xg_scoreadj(p)
        if r is not None:
            per.append((p["gameDate"][:10], r[0], r[1], r[4], r[5]))
    per.sort()

    def ratings(before):
        cur = {}
        for d, h, aw, hxa, axa in per:
            if d >= before:
                continue
            for tm, xf, xa in ((h, hxa, axa), (aw, axa, hxa)):
                e = cur.setdefault(tm, [0, 0.0, 0.0]); e[0] += 1; e[1] += xf * CURRENT_TO_PRIOR_SCALE; e[2] += xa * CURRENT_TO_PRIOR_SCALE
        return blend(prior_adj, {t: (int(v[0]), v[1], v[2]) for t, v in cur.items()})

    sched = pd.DataFrame(build(*a.games))
    sched = sched[(sched.usable == 1) & (sched.day >= "2026-10-07") & (sched.day <= "2026-12-13")].copy()
    boxes = load_boxes(a.box, "2026-12-13")
    name2ab = {(d, h): v["home"] for (d, h), v in boxes.items()}
    away_ab = {(d, h): v["away"] for (d, h), v in boxes.items()}
    rows = {}
    for p in glob.glob(os.path.join(a.pred, "*.csv")):
        d = pd.read_csv(p)
        if len(d) == 0 or "p_home_ml_raw" not in d or str(d["date"].iloc[0]) > "2026-12-13":
            continue
        for _, r in d.iterrows():
            ab = name2ab.get((str(r["date"]), r["home"]))
            if ab and pd.notna(r["p_home_ml_raw"]) and pd.notna(r.get("home_ml_odds")) and pd.notna(r.get("away_ml_odds")):
                rows[(str(r["date"]), ab)] = (r, away_ab[(str(r["date"]), r["home"])])
    close = load_close(a.quotes, name2ab)
    cache, out = {}, []
    T.setenv()
    for _, g in sched.iterrows():
        k = (g.day, g.home)
        if k not in rows or k not in close:
            continue
        r, aab = rows[k]
        nxt = (pd.Timestamp(g.day) + pd.Timedelta(days=1)).date().isoformat()
        for key in (g.day, nxt):
            if key not in cache:
                cache[key] = ratings(key)
        clean, leaky = cache[g.day], cache[nxt]

        def proj(rt, reg):
            pf = replace(NHL_PROJECTION_PROFILE, regression=reg)
            pr = project_game(HockeyTeamFeatures(name="h", xgf_per_60=rt[g.home][0], xga_per_60=rt[g.home][1]),
                              HockeyTeamFeatures(name="a", xgf_per_60=rt[aab][0], xga_per_60=rt[aab][1]), profile=pf)
            return sum(pr.period_home_lambdas), sum(pr.period_away_lambdas)
        lh, la = proj(leaky, 0.25)
        ch, ca = proj(clean, 0.25)
        rg, _ = T.raw_game(r)
        hh, aa = sum(rg.home.period_goal_lambdas), sum(rg.away.period_goal_lambdas)
        base = pkg._shift(rg, hh * (ch / lh - 1), aa * (ca / la - 1))
        bh, ba = sum(base.home.period_goal_lambdas), sum(base.away.period_goal_lambdas)
        res = {"day": g.day, "home": g.home, "y": float(g.hs > g["as"]), "act_total": float(g.hs + g["as"]),
               "close": float(np.mean(close[k])), "line": base.market.total_line}
        for reg in GRID:
            nh, na = proj(clean, reg)
            gg = pkg._shift(base, bh * (nh / ch - 1), ba * (na / ca - 1))
            pr = build_game_prediction(gg)
            res[f"p_{reg}"], res[f"tot_{reg}"], res[f"over_{reg}"] = pr.p_home_ml, pr.model_total, pr.p_over
        # package cells (rest + tie + overtime) on the 0.25 base and on the fully stretched lambdas
        gs = pkg._shift(base, bh * (proj(clean, 0.0)[0] / ch - 1), ba * (proj(clean, 0.0)[1] / ca - 1))
        for tag, gx in (("base", base), ("stretch", gs)):
            v = T.variants(gx, (g.h_b2b, g.a_b2b))
            res[f"pk_{tag}_off"], res[f"pk_{tag}_all"] = v["off"]["raw"], v["all"]["raw"]
            res[f"pk_{tag}_tot_all"], res[f"pk_{tag}_over_all"] = v["all"]["total"], v["all"]["over"]
        out.append(res)
    pd.DataFrame(out).to_csv(a.out, index=False)
    print(len(out))


if __name__ == "__main__":
    main()
