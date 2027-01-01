"""NHL overtime step (plan: .syndicate/findings_2027-01-01_nhl_rebuild_2_overtime.md). FIT 2021-22..2025-26, CHECK 2026-27 to 12-13; 12-14 onward never read.
T1 tie rate vs pace and mismatch, against the model's own tie formula; T2 overtime/shootout winner vs strength."""
from __future__ import annotations

import argparse, json, os, sys

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import gammaln

sys.path.insert(0, os.path.dirname(__file__))
from nhl_rest_travel_stage_a import frame, logit_fit  # noqa: E402

W = 0.7539          # hockeysim game_market_sim tie_weight (adapters.py)


def skellam_tie(lh, la, kmax=25):
    k = np.arange(0, kmax)[:, None]
    lh, la = np.asarray(lh)[None, :], np.asarray(la)[None, :]
    lp = -lh - la + k * np.log(lh) + k * np.log(la) - 2 * gammaln(k + 1)
    return np.exp(lp).sum(0)


def model_tie(pace, str_diff, margin_per_str=1.014, home_edge=0.2):
    m = margin_per_str * str_diff + home_edge
    lh, la = np.clip((pace + m) / 2, 0.3, None), np.clip((pace - m) / 2, 0.3, None)
    T = skellam_tie(lh, la)
    return (1 + W) * T / (1 + W * T)


def boot_coef(X, y, n=1000, seed=7):
    rng = np.random.default_rng(seed)
    b = logit_fit(X, y)
    bs = np.array([logit_fit(X[i], y[i]) for i in (rng.integers(0, len(y), len(y)) for _ in range(n))])
    return b, np.percentile(bs, 2.5, axis=0), np.percentile(bs, 97.5, axis=0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", nargs="+", required=True)
    a = ap.parse_args()
    df = frame(*a.games)
    df["pace"] = (df.h_gt + df.a_gt) / 2
    df["mis"] = df.str_diff.abs()
    df["ext"] = df["last"].isin(["OT", "SO"]).astype(float)
    fit, chk = df[df.season <= 2025], df[df.season == 2026]
    out = {"fit_games": int(len(fit)), "check_games": int(len(chk)), "ext_rate_fit": round(float(fit.ext.mean()), 4), "ext_rate_check": round(float(chk.ext.mean()), 4)}
    # T1
    for nm, d in (("fit", fit), ("check", chk)):
        X = np.column_stack([np.ones(len(d)), d.pace - 6.2, d.mis])
        b, lo, hi = boot_coef(X, d.ext.values)
        mt = model_tie(d.pace.values, d.str_diff.values)
        Xm = X
        # slopes of the model's own tie curve: fit the same logistic to the model's probabilities (soft labels)
        def f(bb):
            e = Xm @ bb
            return (np.logaddexp(0, e) - mt * e).sum(), Xm.T @ (1 / (1 + np.exp(-e)) - mt)
        bm = minimize(f, np.zeros(3), jac=True, method="L-BFGS-B").x
        out[f"T1_{nm}"] = {"actual": {k: [round(float(b[j]), 3), round(float(lo[j]), 3), round(float(hi[j]), 3)] for j, k in enumerate(["intercept", "pace_per_goal", "mismatch_per_goal"])},
                            "model_slopes": {k: round(float(bm[j]), 3) for j, k in enumerate(["intercept", "pace_per_goal", "mismatch_per_goal"])},
                            "mean_actual": round(float(d.ext.mean()), 4), "mean_model": round(float(mt.mean()), 4)}
        d = d.assign(model=mt)
        d["pace_b"] = pd.qcut(d.pace, 3, labels=["low", "mid", "high"]); d["mis_b"] = pd.qcut(d.mis, 3, labels=["even", "mid", "mismatched"])
        g = d.groupby(["pace_b", "mis_b"], observed=True).agg(n=("ext", "size"), actual=("ext", "mean"), model=("model", "mean")).round(3)
        out[f"T1_{nm}_cells"] = {f"{i[0]}/{i[1]}": v for i, v in g.to_dict("index").items()}
    # T2
    for nm, d in (("fit", fit), ("check", chk)):
        e = d[d.ext == 1]
        X = np.column_stack([np.ones(len(e)), e.str_diff])
        b, lo, hi = boot_coef(X, e.home_win.values)
        r = {"games": int(len(e)), "home_win_rate": round(float(e.home_win.mean()), 4), "intercept": [round(float(b[0]), 3), round(float(lo[0]), 3), round(float(hi[0]), 3)], "strength_slope_per_goal": [round(float(b[1]), 3), round(float(lo[1]), 3), round(float(hi[1]), 3)]}
        for tag, sub in (("overtime", e[e.so == 0]), ("shootout", e[e.so == 1])):
            Xs = np.column_stack([np.ones(len(sub)), sub.str_diff])
            bb, l2, h2 = boot_coef(Xs, sub.home_win.values, n=500)
            r[tag] = {"games": int(len(sub)), "home_win_rate": round(float(sub.home_win.mean()), 4), "intercept": [round(float(bb[0]), 3), round(float(l2[0]), 3), round(float(h2[0]), 3)], "slope": [round(float(bb[1]), 3), round(float(l2[1]), 3), round(float(h2[1]), 3)]}
        out[f"T2_{nm}"] = r
    e, f0 = chk[chk.ext == 1], fit[fit.ext == 1]
    bfit = logit_fit(np.column_stack([np.ones(len(f0)), f0.str_diff]), f0.home_win.values)
    p = 1 / (1 + np.exp(-(bfit[0] + bfit[1] * e.str_diff.values)))
    y = e.home_win.values
    ll = lambda q: float(-(y * np.log(q) + (1 - y) * np.log(1 - q)).mean())
    out["T2_check_logloss"] = {"fitted_from_fit": round(ll(p), 4), "flat_0.5": round(ll(np.full(len(y), 0.5)), 4), "games": int(len(y))}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
