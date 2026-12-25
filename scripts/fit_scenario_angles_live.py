"""Live version of the angle fit: do the pregame angles move the points STILL TO COME, given score and clock?

Rows: every regulation NFL game 2016..2026 (from the similar-games index built on pbp 2016+) at five clock checkpoints
(10, 20, 30, 40, 50 minutes played). Target: points scored from that moment to the end of regulation. Baseline model: pregame
total x time left, pace so far, and margin x time left (garbage time). Angle block: each pregame angle x time left, ridge-shrunk.
Leave-one-season-out. Reports held-out error of baseline vs baseline+angles, per-angle drop-one, and the count of models tried.

    ~/venv/bin/python scripts/fit_scenario_angles_live.py --index nfl_idx_long.json --schedule schedules_games.csv.gz --out live_angles.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.scenario.angle_features import FEATURES, GROUPS, features  # noqa: E402

CHECK = [20, 40, 60, 80, 100]
PENALTIES = [30.0, 100.0, 300.0, 1000.0, 3000.0, 10000.0]


def build(idx_games, f):
    fm = f.set_index("game_id")
    rows = []
    for g in idx_games:
        if g["id"] not in fm.index or not g.get("total"):
            continue
        fr = fm.loc[g["id"]]
        if isinstance(fr, pd.DataFrame):
            fr = fr.iloc[0]
        h, a = g["h"], g["a"]
        if len(h) < 121:
            continue
        tot_end = h[120] + a[120]
        for k in CHECK:
            sofar = h[k] + a[k]
            frac = 1 - k / 120.0
            tl = float(g["total"])
            rows.append([g["season"], g["id"], k, tot_end - sofar, frac, tl, sofar - tl * (1 - frac), abs(h[k] - a[k])] + [float(fr[c]) for c in FEATURES])
    cols = ["season", "gid", "k", "y", "frac", "total", "dev", "absm"] + FEATURES
    return pd.DataFrame(rows, columns=cols)


def design(d, angle_cols, base_only=False):
    base = np.column_stack([np.ones(len(d)), d.frac * d.total, d.dev, d.absm * d.frac, d.absm])
    if base_only or not angle_cols:
        return base, base.shape[1]
    ang = np.column_stack([d[c].to_numpy(float) * d.frac.to_numpy(float) for c in angle_cols])
    return np.column_stack([base, ang]), base.shape[1]


def fit(X, y, nb, lam):
    mu = X.mean(0); sd = X.std(0); mu[:nb] = 0; sd[:nb] = 1
    sd[sd < 1e-9] = 1
    Z = (X - mu) / sd
    P = np.eye(X.shape[1]) * lam; P[:nb, :nb] = 0
    w = np.linalg.solve(Z.T @ Z + P, Z.T @ y)
    return mu, sd, w


def cv(d, cols, lam, seasons, base_only=False):
    se = 0.0; n = 0; per = {}
    for s in seasons:
        tr, te = d[d.season != s], d[d.season == s]
        Xtr, nb = design(tr, cols, base_only); Xte, _ = design(te, cols, base_only)
        mu, sd, w = fit(Xtr, tr.y.to_numpy(float), nb, lam)
        e = (te.y.to_numpy(float) - ((Xte - mu) / sd) @ w) ** 2
        per[s] = float(e.mean()); se += e.sum(); n += len(e)
    return se / n, per


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--index", required=True); ap.add_argument("--schedule", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    f = features(pd.read_csv(a.schedule))
    games = [g for g in json.load(open(a.index))["games"] if g["season"] <= 2025]
    d = build(games, f)
    seasons = sorted(d.season.unique())
    tried = 0
    base, per_base = cv(d, [], 0.0, seasons, base_only=True); tried += 1
    best = None
    for lam in PENALTIES:
        m, per = cv(d, FEATURES, lam, seasons); tried += 1
        if best is None or m < best[0]:
            best = (m, lam, per)
    mse, lam, per_all = best
    out = {"games": int(d.gid.nunique()), "rows": int(len(d)), "seasons": [int(s) for s in seasons], "baseline_mse": round(base, 3), "with_angles_mse": round(mse, 3),
           "penalty": lam, "angles": {}}
    for feat in FEATURES:
        m2, per2 = cv(d, [c for c in FEATURES if c != feat], lam, seasons); tried += 1
        helped = sum(1 for s in seasons if per_all[s] < per2[s])
        out["angles"][feat] = {"group": next(g for g, fs in GROUPS.items() if feat in fs), "added_value_mse": round(m2 - mse, 4), "seasons_helped": helped, "seasons": len(seasons)}
    out["models_fitted"] = tried
    Path(a.out).write_text(json.dumps(out, indent=1))
    print(json.dumps({k: out[k] for k in ("games", "rows", "baseline_mse", "with_angles_mse", "penalty", "models_fitted")}))
    for k, v in sorted(out["angles"].items(), key=lambda kv: -kv[1]["added_value_mse"]):
        print(f'{k:20s} {v["added_value_mse"]:+.4f} {v["seasons_helped"]}/{v["seasons"]}')


if __name__ == "__main__":
    main()
