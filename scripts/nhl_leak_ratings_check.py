"""Does the saved RAW number carry the game's own result through the in-season team ratings? (coordinator question 2027-01-01)
Worst case assumed: the final predictions file for day D was built from ratings that already include day D's finished games
(`refresh_inseason_team_xg` has no cutoff by slate date). For each of the 459 games (2026-10-07..12-13) rebuild the score-adjusted
ratings through D (leaky) and through D-1 (clean) from the cached play-by-play, scale the saved lambdas by the clean/leaky
projection ratio per side, re-run the raw sim, and compare Brier vs results and vs the close, with the package switches off and on.
12-14 onward is never read."""
from __future__ import annotations
import argparse, glob, json, os, sys
import numpy as np, pandas as pd
HERE = os.path.dirname(__file__)
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import nhl_package_combined_test as T  # noqa: E402
from nhl_rest_travel_features import build  # noqa: E402
from nhl_shot_quality_build import load_boxes  # noqa: E402
from nhl_rest_travel_stage_bc import boot, load_close  # noqa: E402
from syndicate.features.nhl import package_switches as pkg  # noqa: E402
from syndicate.features.nhl.inseason_team_xg import (CURRENT_TO_PRIOR_SCALE, PRIOR_SCOREADJ_RATIO, blend, game_xg_scoreadj, _read_prior)  # noqa: E402
from syndicate.features.nhl.sim_engine.hockeysim import HockeyTeamFeatures  # noqa: E402
from syndicate.features.nhl.sim_engine.hockeysim.projection import project_game  # noqa: E402
from pathlib import Path  # noqa: E402
from dataclasses import replace  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    for k in ("games", "pred", "quotes", "box", "pbp", "prior"):
        ap.add_argument("--" + k, required=True, nargs="+" if k == "games" else None)
    a = ap.parse_args()
    prior = _read_prior(Path(a.prior))
    prior_adj = {t: (f * PRIOR_SCOREADJ_RATIO.get(t, (1, 1))[0], x * PRIOR_SCOREADJ_RATIO.get(t, (1, 1))[1]) for t, (f, x) in prior.items()}
    per = []  # (date, home, away, hxfa, axfa)
    for f in glob.glob(os.path.join(a.pbp, "*.json")):
        try:
            p = json.load(open(f))
        except ValueError:
            continue
        if (p.get("gameDate") or "") > "2026-12-13":
            continue
        r = game_xg_scoreadj(p)
        if r is None:
            continue
        per.append((p["gameDate"][:10], r[0], r[1], r[4], r[5]))
    per.sort()

    def ratings(before):  # games strictly before `before`, or through when before is date+1 char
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
    cache = {}
    out = []
    for _, g in sched.iterrows():
        k = (g.day, g.home)
        if k not in rows or k not in close:
            continue
        r, aab = rows[k]
        day_next = (pd.Timestamp(g.day) + pd.Timedelta(days=1)).date().isoformat()
        for key in (g.day, day_next):
            if key not in cache:
                cache[key] = ratings(key)
        clean, leaky = cache[g.day], cache[day_next]
        def proj(rt):
            pr = project_game(HockeyTeamFeatures(name="h", xgf_per_60=rt[g.home][0], xga_per_60=rt[g.home][1]),
                              HockeyTeamFeatures(name="a", xgf_per_60=rt[aab][0], xga_per_60=rt[aab][1]))
            return sum(pr.period_home_lambdas), sum(pr.period_away_lambdas)
        (ch, ca), (lh, la) = proj(clean), proj(leaky)
        rg, _ = T.raw_game(r)
        sc = pkg._shift  # scale each side's total by clean/leaky
        rg_clean = sc(rg, sum(rg.home.period_goal_lambdas) * (ch / lh - 1), sum(rg.away.period_goal_lambdas) * (ca / la - 1))
        res = {"day": g.day, "home": g.home, "y": float(g.hs > g["as"]), "close": float(np.mean(close[k])), "h_b2b": g.h_b2b, "a_b2b": g.a_b2b}
        for tag, gg in (("leaky", rg), ("clean", rg_clean)):
            v = T.variants(gg, (g.h_b2b, g.a_b2b))
            res[f"{tag}_off"], res[f"{tag}_all"] = v["off"]["raw"], v["all"]["raw"]
        res["d_lambda_pp"] = (res["leaky_off"] - res["clean_off"]) * 100
        out.append(res)
    df = pd.DataFrame(out)
    b = lambda c: round(float(((df[c] - df.y) ** 2).mean()), 5)
    res = {"games": int(len(df)), "brier": {c: b(c) for c in ("leaky_off", "clean_off", "leaky_all", "clean_all", "close")},
           "leaky_minus_clean_pp": {"mean": round(float(df.d_lambda_pp.mean()), 3), "mean_abs": round(float(df.d_lambda_pp.abs().mean()), 3), "max_abs": round(float(df.d_lambda_pp.abs().max()), 3)},
           "corr_with_result": round(float(np.corrcoef(df.d_lambda_pp, df.y)[0, 1]), 3)}
    for nm, x, y in (("leaky_vs_clean_off", "leaky_off", "clean_off"), ("clean_all_vs_clean_off", "clean_all", "clean_off"),
                     ("clean_all_vs_close", "clean_all", "close"), ("clean_off_vs_close", "clean_off", "close")):
        m, ci = boot((df[x] - df.y) ** 2 - (df[y] - df.y) ** 2)
        res[nm] = {"d_brier": round(m, 5), "ci95": [round(ci[0], 5), round(ci[1], 5)]}
    print(json.dumps(res, indent=1))
    df.to_csv("leakcheck.csv", index=False)


if __name__ == "__main__":
    main()
