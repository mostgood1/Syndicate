"""Pregame puck line with a higher empty-net rate (plan: .syndicate/findings_2027-01-02_nhl_empty_net_price_test.md).
459 games 2026-10-07..12-13; raw lambdas rebuilt from the saved rows (ratings leak is the same in every variant, so the comparison is paired).
Compares P(home -1.5) at empty_net_p 0.3006 (today) and 0.42 (observed) against the no-vig pregame close -1.5 and the result."""
from __future__ import annotations
import argparse, glob, json, os, sys
from datetime import datetime
import numpy as np, pandas as pd
HERE = os.path.dirname(__file__)
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import nhl_package_combined_test as T  # noqa: E402
from nhl_rest_travel_features import build  # noqa: E402
from nhl_shot_quality_build import load_boxes  # noqa: E402
from nhl_rest_travel_stage_bc import boot, dec, ET  # noqa: E402
from syndicate.features.nhl.sim_engine.hockeysim import build_game_prediction  # noqa: E402
from syndicate.features.nhl.sim_engine.hockeysim.adapters import NHL_GAME_MARKET_CALIBRATION  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    for k in ("games", "pred", "quotes", "box", "out"):
        ap.add_argument("--" + k, required=True, nargs="+" if k == "games" else None)
    a = ap.parse_args()
    sched = pd.DataFrame(build(*a.games))
    sched = sched[(sched.usable == 1) & (sched.day >= "2026-10-07") & (sched.day <= "2026-12-13")].copy()
    boxes = load_boxes(a.box, "2026-12-13")
    name2ab = {(d, h): v["home"] for (d, h), v in boxes.items()}
    rows = {}
    for p in glob.glob(os.path.join(a.pred, "*.csv")):
        d = pd.read_csv(p)
        if len(d) == 0 or "p_home_ml_raw" not in d or str(d["date"].iloc[0]) > "2026-12-13":
            continue
        for _, r in d.iterrows():
            ab = name2ab.get((str(r["date"]), r["home"]))
            if ab and pd.notna(r["p_home_ml_raw"]) and pd.notna(r.get("home_ml_odds")) and pd.notna(r.get("away_ml_odds")):
                rows[(str(r["date"]), ab)] = r
    last = {}
    for p in sorted(glob.glob(os.path.join(a.quotes, "*.jsonl"))):
        for l in open(p):
            if '"spreads"' not in l:
                continue
            r = json.loads(l)
            if r["market"] != "spreads" or r["bookmaker"] not in ("fanatics", "draftkings") or r["selection"] not in ("home", "away") or abs(r["line"]) != 1.5:
                continue
            t, ct = datetime.fromisoformat(r["captured_at"].replace("Z", "+00:00")), datetime.fromisoformat(r["commence_time"].replace("Z", "+00:00"))
            if t > ct:
                continue
            day = str(ct.astimezone(ET).date())
            ab = name2ab.get((day, r["home_team"]))
            if ab:
                k = (day, ab, r["bookmaker"], r["selection"])
                if k not in last or t > last[k][0]:
                    last[k] = (t, r["price"], r["line"])
    close = {}
    for (day, ab, bk, sel), (t, pr, ln) in last.items():
        o = last.get((day, ab, bk, "away"))
        if sel == "home" and o and ln == -1.5 and o[2] == 1.5:
            ph, pa = 1 / dec(pr), 1 / dec(o[1])
            close.setdefault((day, ab), []).append(ph / (ph + pa))
    T.setenv()
    out = []
    for _, g in sched.iterrows():
        k = (g.day, g.home)
        if k not in rows or k not in close:
            continue
        rg, _ = T.raw_game(rows[k])
        res = {"day": g.day, "y": float(g.hs - g["as"] >= 2), "close": float(np.mean(close[k])), "total_act": float(g.hs + g["as"])}
        for nm, en in (("p30", 0.3006), ("p42", 0.42)):
            pr = build_game_prediction(rg, calibration={**NHL_GAME_MARKET_CALIBRATION, "empty_net_p": en})
            res[nm], res["tot_" + nm] = pr.p_home_pl_minus_1_5, pr.model_total
        out.append(res)
    df = pd.DataFrame(out)
    df.to_csv(a.out, index=False)
    res = {"games": int(len(df)), "mean_home_-1.5_chance": {c: round(float(df[c].mean()), 4) for c in ("p30", "p42", "close", "y")},
           "mean_abs_gap_to_close_pp": {c: round(float((df[c] - df.close).abs().mean() * 100), 2) for c in ("p30", "p42")},
           "mean_signed_gap_to_close_pp": {c: round(float((df[c] - df.close).mean() * 100), 2) for c in ("p30", "p42")},
           "brier_vs_result": {c: round(float(((df[c] - df.y) ** 2).mean()), 5) for c in ("p30", "p42", "close")},
           "d_brier_p42_minus_p30": dict(zip(("d", "lo", "hi"), [round(x, 5) for x in (lambda m, ci: (m, ci[0], ci[1]))(*boot((df.p42 - df.y) ** 2 - (df.p30 - df.y) ** 2))])),
           "model_total_mean": {"p30": round(float(df.tot_p30.mean()), 3), "p42": round(float(df.tot_p42.mean()), 3), "actual": round(float(df.total_act.mean()), 3)}}
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
