"""Combined effect of the three NHL package switches (back-to-back terms, tie rate, overtime winner) on the 459 games of
the rest/travel Stage B set (2026-10-07..2026-12-13; the 12-14 holdout is never read), against our raw number and the close,
plus how many of TODAY's games move by 2 points or more. Nothing is refit; the switches carry frozen constants.
Method: rebuild each game's UN-anchored period lambdas from the saved predictions row (served periods rescaled so the
switches-off raw run reproduces the saved p_home_ml_raw), then run the producer's own predict_game with the switches off and on
(same seed, so the comparison is paired)."""
from __future__ import annotations

import argparse, glob, json, os, sys
from dataclasses import replace

import numpy as np
import pandas as pd

HERE = os.path.dirname(__file__)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from build_nhl_artifacts import predict_game  # noqa: E402
from nhl_rest_travel_features import build  # noqa: E402
from nhl_shot_quality_build import load_boxes  # noqa: E402
from nhl_rest_travel_stage_bc import boot, load_close  # noqa: E402
from syndicate.features.nhl import package_switches as pkg  # noqa: E402
from syndicate.features.nhl.sim_engine.hockeysim import (  # noqa: E402
    HockeyGameFeatures, HockeyMarketLines, HockeyTeamFeatures, build_game_prediction)

KEYS = (pkg.REST_ENV, pkg.TIE_ENV, pkg.OT_ENV)
W = 0.35


def setenv(rest=False, tie=False, ot=False):
    for k, v in zip(KEYS, (rest, tie, ot)):
        if v:
            os.environ[k] = "on"
        else:
            os.environ.pop(k, None)


def game_from_row(r, hp, ap):
    def i(x):
        return None if pd.isna(x) else int(x)
    mk = HockeyMarketLines(total_line=None if pd.isna(r.get("totals_line_used")) else float(r["totals_line_used"]), puck_line=-1.5,
                           home_ml_odds=i(r.get("home_ml_odds")), away_ml_odds=i(r.get("away_ml_odds")),
                           over_odds=i(r.get("over_odds")), under_odds=i(r.get("under_odds")))
    return HockeyGameFeatures(
        game_pk=f"{r['date']}|{r['home']}", date=str(r["date"]),
        home=HockeyTeamFeatures(name=r["home"], period_goal_lambdas=tuple(hp), goals_per_60=3.1),
        away=HockeyTeamFeatures(name=r["away"], period_goal_lambdas=tuple(ap), goals_per_60=3.1), market=mk)


def raw_game(r):
    """Un-anchored game: shift served period lambdas (total preserved) until the raw run (switches off) = p_home_ml_raw."""
    # the saved period columns are AFTER the game-market regulation_scale; the producer applies it again inside the sim
    from syndicate.features.nhl.sim_engine.hockeysim.adapters import NHL_GAME_MARKET_CALIBRATION as CAL
    sc = float(CAL["regulation_scale"])
    hp = [float(r[f"period{k}_home_proj"]) / sc for k in (1, 2, 3)]
    ap = [float(r[f"period{k}_away_proj"]) / sc for k in (1, 2, 3)]
    th, ta = sum(hp), sum(ap)
    target = float(r["p_home_ml_raw"])
    setenv()

    def p(s):
        g = game_from_row(r, [x * (th + s) / th for x in hp], [x * (ta - s) / ta for x in ap])
        return build_game_prediction(g).p_home_ml, g
    lo, hi = -th + 0.3, ta - 0.3
    for _ in range(16):
        mid = (lo + hi) / 2
        if p(mid)[0] < target:
            lo = mid
        else:
            hi = mid
    pm, g = p((lo + hi) / 2)
    return g, pm


def variants(g, rest_flags, processed=None):
    out = {}
    for name, (rest, tie, ot) in {"off": (0, 0, 0), "rest": (1, 0, 0), "tie": (0, 1, 0), "ot": (0, 0, 1), "all": (1, 1, 1)}.items():
        setenv(bool(rest), bool(tie), bool(ot))
        gg = g
        if rest:
            h, a = rest_flags
            m = (pkg.H_B2B_MARGIN if h else 0.0) + (pkg.A_B2B_MARGIN if a else 0.0)
            if m:
                gg = pkg._shift(g, m / 2.0, -m / 2.0)
        pr = predict_game(gg, anchor_weight=W)
        out[name] = {"served": pr.p_home_ml, "raw": pr.p_home_ml_raw, "total": pr.model_total, "over": pr.p_over, "state": pr.anchor_state}
    setenv()
    return out


def main():
    ap = argparse.ArgumentParser()
    for k in ("games", "pred", "quotes", "box", "out"):
        ap.add_argument("--" + k, required=True, nargs="+" if k == "games" else None)
    ap.add_argument("--today", default="2027-01-01")
    a = ap.parse_args()
    sched = pd.DataFrame(build(*a.games))
    sched = sched[(sched.usable == 1) & (sched.day >= "2026-10-07") & (sched.day <= "2026-12-13")].copy()
    boxes = load_boxes(a.box, "2026-12-13")
    name2ab = {(d, h): v["home"] for (d, h), v in boxes.items()}
    ab2name = {v: k for k, v in name2ab.items()}
    rows = {}
    for p in glob.glob(os.path.join(a.pred, "*.csv")):
        d = pd.read_csv(p)
        if len(d) == 0 or "p_home_ml_raw" not in d or str(d["date"].iloc[0]) > "2026-12-13":
            continue
        for _, r in d.iterrows():
            ab = name2ab.get((str(r["date"]), r["home"]))
            if ab and pd.notna(r["p_home_ml_raw"]) and pd.notna(r.get("home_ml_odds")) and pd.notna(r.get("away_ml_odds")):
                rows[(str(r["date"]), ab)] = r
    close = load_close(a.quotes, name2ab)
    res_rows = []
    for _, g in sched.iterrows():
        k = (g.day, g.home)
        if k not in rows or k not in close:
            continue
        r = rows[k]
        rg, pm = raw_game(r)
        v = variants(rg, (g.h_b2b, g.a_b2b))
        res_rows.append({"day": g.day, "home": g.home, "hs": g.hs, "as": g["as"], "h_b2b": g.h_b2b, "a_b2b": g.a_b2b,
                         "close": float(np.mean(close[k])), "saved_served": float(r["p_home_ml"]), "saved_raw": float(r["p_home_ml_raw"]),
                         "line": rg.market.total_line, "rebuilt_raw": pm,
                         **{f"{n}_{f}": v[n][f] for n in v for f in ("served", "raw", "total", "over")}})
    df = pd.DataFrame(res_rows)
    df["y"] = (df.hs > df["as"]).astype(float)
    df["act_total"] = df.hs + df["as"]
    df.to_csv(a.out, index=False)
    res = {"games": int(len(df)),
           "reconstruction_check": {"raw_abs_err_pp_max": round(float((df.rebuilt_raw - df.saved_raw).abs().max() * 100), 2),
                                    "served_off_vs_saved_mean_abs_pp": round(float((df.off_served - df.saved_served).abs().mean() * 100), 2),
                                    "served_off_vs_saved_max_pp": round(float((df.off_served - df.saved_served).abs().max() * 100), 2)}}
    for basis in ("raw", "served"):
        res[basis] = {}
        for n in ("rest", "tie", "ot", "all"):
            d = (df[f"{n}_{basis}"] - df[f"off_{basis}"]) * 100
            res[basis][n] = {"mean_shift_pp": round(float(d.mean()), 2), "sd_pp": round(float(d.std()), 2),
                             "games_2pp_or_more": int((d.abs() >= 2).sum()), "games_1pp_or_more": int((d.abs() >= 1).sum())}
        br = lambda c: round(float(((df[c] - df.y) ** 2).mean()), 5)
        res[basis]["brier"] = {"off": br(f"off_{basis}"), "all": br(f"all_{basis}"), "close": br("close") if False else round(float(((df.close - df.y) ** 2).mean()), 5)}
        for n, ref in (("all_vs_off", f"off_{basis}"), ("all_vs_close", "close")):
            dd = (df[f"all_{basis}"] - df.y) ** 2 - (df[ref] - df.y) ** 2
            m, ci = boot(dd)
            res[basis][f"d_brier_{n}"] = {"d": round(m, 5), "ci95": [round(ci[0], 5), round(ci[1], 5)]}
        # b2b games only
        bb = df[(df.h_b2b == 1) | (df.a_b2b == 1)]
        dd = (bb[f"all_{basis}"] - bb.y) ** 2 - (bb[f"off_{basis}"] - bb.y) ** 2
        m, ci = boot(dd)
        res[basis]["b2b_games_d_brier_all_vs_off"] = {"games": int(len(bb)), "d": round(m, 5), "ci95": [round(ci[0], 5), round(ci[1], 5)]}
    # totals
    tot = {"actual_mean": round(float(df.act_total.mean()), 3)}
    for n in ("off", "rest", "tie", "ot", "all"):
        tot[f"model_mean_{n}"] = round(float(df[f"{n}_total"].mean()), 3)
    for n in ("off", "all"):
        e = df[f"{n}_total"] - df.act_total
        m, ci = boot(e.values)
        tot[f"bias_{n}"] = {"mean": round(m, 3), "ci95": [round(ci[0], 3), round(ci[1], 3)]}
        ov = (df.act_total > df.line).astype(float)
        nopush = df.act_total != df.line
        p = df[f"{n}_over"].clip(1e-4, 1 - 1e-4)[nopush]
        y = ov[nopush]
        tot[f"over_logloss_{n}"] = round(float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean()), 5)
    res["totals"] = tot
    # today's slate, production path (previous day's predictions file = who played yesterday)
    t = pd.read_csv(os.path.join(a.pred, f"{a.today}.csv"))
    tl = []
    prev = set()
    pf = os.path.join(a.pred, f"{(pd.Timestamp(a.today) - pd.Timedelta(days=1)).date()}.csv")
    if os.path.exists(pf):
        q = pd.read_csv(pf)
        prev = set(q.home) | set(q.away)
    for _, r in t.iterrows():
        if pd.isna(r.get("p_home_ml_raw")) or pd.isna(r.get("home_ml_odds")):
            continue
        rg, _pm = raw_game(r)
        v = variants(rg, (r["home"] in prev, r["away"] in prev))
        tl.append({"game": f"{r['away']} at {r['home']}", "h_b2b": r["home"] in prev, "a_b2b": r["away"] in prev,
                   "served_off": v["off"]["served"], "served_all": v["all"]["served"], "raw_off": v["off"]["raw"], "raw_all": v["all"]["raw"],
                   "total_off": v["off"]["total"], "total_all": v["all"]["total"], "saved_served": float(r["p_home_ml"])})
    td = pd.DataFrame(tl)
    td["d_served_pp"] = (td.served_all - td.served_off) * 100
    td["d_raw_pp"] = (td.raw_all - td.raw_off) * 100
    res["today"] = {"date": a.today, "games": int(len(td)), "served_2pp_or_more": int((td.d_served_pp.abs() >= 2).sum()),
                    "raw_2pp_or_more": int((td.d_raw_pp.abs() >= 2).sum()),
                    "rows": [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in row.items()} for row in td.to_dict("records")]}
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
