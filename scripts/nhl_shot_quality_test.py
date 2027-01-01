"""Fit / choose / holdout for the NHL shot-quality test. Plan (frozen before results): .syndicate/findings_2027-01-01_nhl_shot_quality_test_plan.md

    python scripts/nhl_shot_quality_test.py --joined joined.csv --stage choose            # FIT 10-07..11-14, scored on CHOOSE 11-15..12-13
    python scripts/nhl_shot_quality_test.py --joined joined_all.csv --stage holdout --set-json choice.json   # FIT+CHOOSE refit, scored on 12-14 on (run ONCE)
Unit d = Brier(new) - Brier(base), negative = new better; game-clustered bootstrap (2000, seed 7)."""
from __future__ import annotations

import argparse, json, sys

import numpy as np
import pandas as pd
from scipy.optimize import minimize

FIT_END, CHOOSE_START, CHOOSE_END, HOLD_START = "2026-11-14", "2026-11-15", "2026-12-13", "2026-12-14"
PEN = (0.1, 1.0, 10.0, 100.0)
PLAYER_F = ["xg_l10_before", "xg_season_before", "shots_on_goal_n_l10_before", "shots_on_goal_n_season_before", "unblocked_attempts_n_l10_before", "unblocked_attempts_n_season_before",
            "high_danger_attempts_n_l10_before", "high_danger_attempts_n_season_before", "power_play_attempts_n_l10_before", "power_play_attempts_n_season_before",
            "xg_per_unblocked_attempt_l10_before", "xg_per_unblocked_attempt_season_before"]
TEAM_F = ["team_level_xg_for_l10_before", "team_level_xg_for_season_before", "team_level_xg_against_l10_before", "team_level_xg_against_season_before",
          "team_level_unblocked_attempts_for_n_l10_before", "team_level_unblocked_attempts_against_n_l10_before"]


def sets(market: str) -> dict:
    if market == "total":
        return {"B": [f"{s}_{c}" for s in "ha" for c in TEAM_F]}
    a = ["p_" + c for c in PLAYER_F] + ["games_before_n"] + (["line"] if market == "sog" else [])
    b = a + [f"{s}_{c}" for s in ("t", "o") for c in TEAM_F]
    return {"A": a, "B": b}


def logit(p):
    p = np.clip(np.asarray(p, float), 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def fit(Z, off, y, pen):
    def f(b):
        eta = off + Z @ b
        ll = np.logaddexp(0, eta) - y * eta
        g = Z.T @ (1 / (1 + np.exp(-eta)) - y)
        return ll.sum() + 0.5 * pen * (b @ b), g + pen * b
    return minimize(f, np.zeros(Z.shape[1]), jac=True, method="L-BFGS-B").x


def design(df, cols, mu=None, sd=None):
    X = df[cols].astype(float)
    mu = X.mean() if mu is None else mu
    sd = X.std().replace(0, 1).fillna(1) if sd is None else sd
    return ((X - mu) / sd).fillna(0).values, mu, sd


def boot(d, games, n=2000, seed=7):
    g = pd.Series(d).groupby(np.asarray(games)).agg(["sum", "count"])
    s, c = g["sum"].values, g["count"].values
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(s), (n, len(s)))
    m = s[idx].sum(1) / c[idx].sum(1)
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5)), len(s)


def run(df, market, base, cols, pen, tr, te):
    tr = tr[tr[base].notna()]
    te = te[te[base].notna()]
    if len(tr) < 200 or len(te) == 0:
        return None
    Z, mu, sd = design(tr, cols)
    b = fit(Z, logit(tr[base]), tr["y"].values, pen)
    Zt, _, _ = design(te, cols, mu, sd)
    p = 1 / (1 + np.exp(-(logit(te[base]) + Zt @ b)))
    y = te["y"].values
    d = (p - y) ** 2 - (te[base].values - y) ** 2
    ll = -(y * np.log(np.clip(p, 1e-6, 1)) + (1 - y) * np.log(np.clip(1 - p, 1e-6, 1))) + (y * np.log(np.clip(te[base].values, 1e-6, 1)) + (1 - y) * np.log(np.clip(1 - te[base].values, 1e-6, 1)))
    lo, hi, ng = boot(d, te["game_id"].values)
    return {"rows": int(len(te)), "games": ng, "d_brier": float(d.mean()), "ci": [lo, hi], "d_logloss": float(ll.mean()), "p": p, "d": d, "te": te}


def situ(te, d):
    out = {}
    def cell(name, m):
        if m.sum() >= 150 and te.loc[m, "game_id"].nunique() >= 30:
            lo, hi, ng = boot(d[m.values], te.loc[m, "game_id"].values)
            out[name] = {"rows": int(m.sum()), "games": ng, "d_brier": float(d[m.values].mean()), "ci": [lo, hi]}
        else:
            out[name] = "INSUFFICIENT"
    cell("all", pd.Series(True, index=te.index))
    cell("b2b", te["b2b"] == 1); cell("rested", te["b2b"] == 0)
    cell("division", te["division"] == 1); cell("non_division", te["division"] == 0)
    if "is_home" in te and te["t_ppa"].notna().any() if "t_ppa" in te else False:
        cell("home", te["is_home"] == 1); cell("road", te["is_home"] == 0)
        gap = te["t_ppa"] - te["o_ppa"]
        q1, q2 = CUT
        cell("st_gap_high", gap > q2); cell("st_gap_mid", (gap > q1) & (gap <= q2)); cell("st_gap_low", gap <= q1)
    out["goalie_confirmed"] = "not testable (no as-of-row-time goalie state in the tables)"
    return out


CUT = (0.0, 0.0)


def main():
    global CUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--joined", required=True)
    ap.add_argument("--stage", choices=["choose", "holdout"], required=True)
    ap.add_argument("--set-json")
    ap.add_argument("--out")
    a = ap.parse_args()
    df = pd.read_csv(a.joined)
    df = df[(df.date >= "2026-10-07")]
    res = {}
    for market in ("sog", "goals", "points", "total"):
        m = df[df.market == market].copy()
        if market != "total":
            m = m[m.games_before_n >= 5]
        fitw = m[m.date <= FIT_END]
        if "t_ppa" in m:
            g = (fitw["t_ppa"] - fitw["o_ppa"]).dropna()
            CUT = (float(g.quantile(1 / 3)), float(g.quantile(2 / 3))) if len(g) else (0.0, 0.0)
        for base in ("mp", "fp"):
            if a.stage == "choose":
                tr, te = fitw, m[(m.date >= CHOOSE_START) & (m.date <= CHOOSE_END)]
                best = None
                for sname, cols in sets(market).items():
                    for pen in PEN:
                        r = run(m, market, base, cols, pen, tr, te)
                        if r is None:
                            continue
                        res.setdefault(f"{market}/{base}/grid", []).append({"set": sname, "pen": pen, "rows": r["rows"], "d_brier": round(r["d_brier"], 5), "ci": [round(x, 5) for x in r["ci"]]})
                        if best is None or r["d_brier"] < best[0]:
                            best = (r["d_brier"], sname, pen, r)
                if best:
                    res[f"{market}/{base}/pick"] = {"set": best[1], "pen": best[2]}
                    r = best[3]
                    res[f"{market}/{base}/choose_result"] = {k: r[k] for k in ("rows", "games", "d_brier", "ci", "d_logloss")}
                    res[f"{market}/{base}/choose_situations"] = situ(r["te"], r["d"])
            else:
                ch = json.load(open(a.set_json))[f"{market}/{base}/pick"]
                tr = m[m.date <= CHOOSE_END]
                te = m[m.date >= HOLD_START]
                r = run(m, market, base, sets(market)[ch["set"]], ch["pen"], tr, te)
                if r:
                    res[f"{market}/{base}/holdout_result"] = {k: r[k] for k in ("rows", "games", "d_brier", "ci", "d_logloss")}
                    res[f"{market}/{base}/holdout_situations"] = situ(r["te"], r["d"])
    txt = json.dumps(res, indent=1, default=str)
    if a.out:
        open(a.out, "w").write(txt)
    print(txt)


if __name__ == "__main__":
    sys.exit(main())
