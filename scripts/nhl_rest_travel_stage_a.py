"""Stage A of the NHL rest/travel test: does rest matter at all? FIT on 2025-26 only, no model, no market. Plan: .syndicate/findings_2027-01-01_nhl_rebuild_1_rest_travel.md
    python scripts/nhl_rest_travel_stage_a.py --games games.json [--out coef.json]
Home win (shootout included) on shrunk season-to-date goal-difference strength plus rest features; game-bootstrap CI95 (2000, seed 7). Frozen coefficients go to --out for Stage C."""
from __future__ import annotations

import argparse, json, os, sys

import numpy as np
import pandas as pd
from scipy.optimize import minimize

sys.path.insert(0, os.path.dirname(__file__))
from nhl_rest_travel_features import build  # noqa: E402

COLS = ["str_diff", "h_b2b", "a_b2b", "h_3in4", "a_3in4", "rest_diff", "miles_diff_k", "tz_diff"]
MIN_N, SHRINK = 10, 20.0


def frame(*games_json: str) -> pd.DataFrame:
    df = pd.DataFrame(build(*games_json))
    df = df[df.usable == 1].copy()
    df = df[(df.h_n >= MIN_N) & (df.a_n >= MIN_N)]
    df["str_diff"] = df.h_gd * df.h_n / (df.h_n + SHRINK) - df.a_gd * df.a_n / (df.a_n + SHRINK)
    df["rest_diff"] = df.a_rest - df.h_rest          # positive = away rested more
    df["miles_diff_k"] = (df.a_miles - df.h_miles) / 1000.0
    df["tz_diff"] = df.a_tz.abs() - df.h_tz.abs()
    df["home_win"] = (df.hs > df["as"]).astype(float)
    df["margin"] = (df.hs - df["as"]).astype(float)
    return df


def logit_fit(X, y, ridge=1e-3):
    def f(b):
        e = X @ b
        return (np.logaddexp(0, e) - y * e).sum() + 0.5 * ridge * (b[1:] @ b[1:]), X.T @ (1 / (1 + np.exp(-e)) - y) + ridge * np.r_[0, b[1:]]
    return minimize(f, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B").x


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", required=True, nargs="+")
    ap.add_argument("--seasons", nargs="+", type=int, default=[2025], help="start years to FIT on (2025 = 2025-26)")
    ap.add_argument("--out")
    a = ap.parse_args()
    df = frame(*a.games)
    fit = df[df.season.isin(a.seasons)]
    X = np.column_stack([np.ones(len(fit))] + [fit[c].values for c in COLS])
    y = fit.home_win.values
    b = logit_fit(X, y)
    rng = np.random.default_rng(7)
    bs = np.array([logit_fit(X[i], y[i]) for i in (rng.integers(0, len(fit), len(fit)) for _ in range(1000))])
    # margin OLS
    ym = fit.margin.values
    bm = np.linalg.lstsq(X, ym, rcond=None)[0]
    bms = np.array([np.linalg.lstsq(X[i], ym[i], rcond=None)[0] for i in (rng.integers(0, len(fit), len(fit)) for _ in range(1000))])
    names = ["intercept(home ice)"] + COLS
    res = {"games": int(len(fit)), "home_win_rate": round(float(y.mean()), 4), "coef": {}}
    for j, n in enumerate(names):
        lo, hi = np.percentile(bs[:, j], [2.5, 97.5])
        mlo, mhi = np.percentile(bms[:, j], [2.5, 97.5])
        res["coef"][n] = {"logit": round(float(b[j]), 4), "ci95": [round(float(lo), 4), round(float(hi), 4)], "goals_margin": round(float(bm[j]), 4), "margin_ci95": [round(float(mlo), 4), round(float(mhi), 4)]}
    res["prevalence"] = {c: round(float(fit[c].mean()), 3) for c in ("h_b2b", "a_b2b", "h_3in4", "a_3in4")}
    res["frozen_b"] = [float(x) for x in b]
    print(json.dumps(res, indent=1))
    if a.out:
        json.dump(res, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
