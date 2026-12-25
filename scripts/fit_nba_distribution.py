"""Fit the NBA player-stat distribution model on box scores and score it on priced sheet rows. Splits are fixed in writing
(.syndicate/findings_2026-12-25_nba_data_model_plan.md): TRAIN < 2026-12-01 (spread bins from its last 6 weeks), CHOOSE 2026-12-01..10, FINAL TEST 2026-12-11..24.
Usage: python -W ignore fit_nba_distribution.py BOX_DIR SHEET_DIR RECON_DIR OUT.csv [--no-leak-cols] [--drop sim,...]
Writes one row per priced sheet leg with our P(clear) under several feature sets and the no-vig price. Analysis is a separate step.
"""
import argparse, sys, json
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
import nba_leg_model as m
import study_prop_inputs as sp

TRAIN_END, VAL_END = "2026-12-01", "2026-12-11"
ID = {"game_id", "date", "key", "team", "opp", "starter_now", "min_now"}
STATS = m.BASE + list(m.COMBO)


def featcols(df, leak, target):
    cols = [c for c in df.columns if c not in ID and not c.startswith("y_") and (leak or not c.startswith("leak_"))]
    return cols


def fit_stat(F, s, cols, seed=0):
    tr = F[(F["date"] < TRAIN_END) & F[f"min10"].notna()]
    cut = sorted(tr["date"].unique())[-42]           # last ~6 weeks of train: residual bins
    a, b = tr[tr["date"] < cut], tr[tr["date"] >= cut]
    mk = lambda: HistGradientBoostingRegressor(loss="squared_error", max_depth=4, learning_rate=0.05, max_iter=400, min_samples_leaf=60, l2_regularization=2.0,
                                               early_stopping=True, validation_fraction=0.12, n_iter_no_change=25, random_state=seed)
    g = mk().fit(a[cols], a[f"y_{s}"])
    mu_b = g.predict(b[cols]); res = b[f"y_{s}"].values - mu_b
    qs = np.quantile(mu_b, np.linspace(0, 1, 9)[1:-1])
    bins = np.digitize(mu_b, qs)
    resid = {i: res[bins == i] for i in range(len(qs) + 1)}
    full = mk().fit(tr[cols], tr[f"y_{s}"])
    return full, qs, resid


def p_over(model, qs, resid, X, line):
    mu = model.predict(X); b = np.digitize(mu, qs); out = np.empty(len(mu))
    for i, (m_, bi, l) in enumerate(zip(mu, b, line)):
        r = resid[bi]; out[i] = float(np.mean(np.maximum(m_ + r, 0) > l))
    return out, mu


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("box"); ap.add_argument("sheets"); ap.add_argument("recon"); ap.add_argument("out")
    a = ap.parse_args()
    F = m.features(m.load_box(a.box))
    rows = [r for r in sp.build(a.sheets, a.recon) if r["date"] >= "2026-10-25"]
    print("priced rows", len(rows), "features", F.shape, flush=True)
    S = pd.DataFrame([{"date": r["date"], "key": r["who"], "stat": r["stat"], "side": r["side"], "line": r["line"], "y": r["y"], "pm": r["pm"], "event": r["event"],
                       "sim_vs_price": r["feats"].get("sim_vs_price"), "proj": r["feats"].get("projection")} for r in rows])
    J = S.merge(F, on=["date", "key"], how="inner")
    J = J[J["min10"].notna()].copy()
    print("joined", len(J), flush=True)
    variants = {"clean": featcols(F, False, None), "leaky": featcols(F, True, None)}
    for vname, cols in variants.items():
        J[f"p_{vname}"] = np.nan
    for s in sorted(J["stat"].unique()):
        sel = J["stat"] == s
        for vname, cols in variants.items():
            mdl, qs, resid = fit_stat(F, s, cols)
            po, mu = p_over(mdl, qs, resid, J.loc[sel, cols], J.loc[sel, "line"].values)
            J.loc[sel, f"p_{vname}"] = np.where(J.loc[sel, "side"] == "over", po, 1 - po)
            J.loc[sel, f"mu_{vname}"] = mu
        print("done", s, flush=True)
    J["split"] = np.where(J["date"] < "2026-12-01", "train", np.where(J["date"] < VAL_END, "choose", "test"))
    keep = ["date", "key", "stat", "side", "line", "y", "pm", "event", "split", "sim_vs_price", "proj", "p_clean", "p_leaky", "mu_clean", "mu_leaky", "min10", "starts5", "n_prior"]
    J[keep].to_csv(a.out, index=False)
    print("saved", a.out)

if __name__ == "__main__": main()
