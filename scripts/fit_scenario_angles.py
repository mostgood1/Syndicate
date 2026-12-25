"""Fit ONE ridge model of (final total - closing total line) on pregame angles; test each angle's added value.

Training/test: every completed NFL regular-season game with a total line, 2006..2026, leave-one-season-out. The only target
is how far the real total landed from the market's own number, so an angle only counts if it moves the total BEYOND the
line. Counts: features tried, penalties tried, seasons. Per angle: change in held-out squared error when it is dropped,
seasons in which it helped, the record of games where it is on (over/under vs the line), tag.

    ~/venv/bin/python scripts/fit_scenario_angles.py --schedule schedules_games.csv.gz --out nfl_angles_model.json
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

PENALTIES = [30.0, 100.0, 300.0, 1000.0, 3000.0, 10000.0]
FIRST_SEASON = 2006


def ridge(X, y, lam):
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = (X - mu) / sd
    ym = y.mean()
    w = np.linalg.solve(Z.T @ Z + lam * np.eye(Z.shape[1]), Z.T @ (y - ym))
    return mu, sd, ym, w


def predict(m, X):
    mu, sd, ym, w = m
    return ym + ((X - mu) / sd) @ w


def cv_mse(df, cols, lam, seasons):
    se, n = 0.0, 0
    per = {}
    for s in seasons:
        tr, te = df[df.season != s], df[df.season == s]
        m = ridge(tr[cols].to_numpy(float), tr["resid"].to_numpy(float), lam)
        e = (te["resid"].to_numpy(float) - predict(m, te[cols].to_numpy(float))) ** 2
        per[s] = float(e.mean()); se += e.sum(); n += len(e)
    return se / n, per


def _n(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), 2)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--schedule", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--current-out", help="write per-game angle lines for the latest season in the schedule")
    ap.add_argument("--season", type=int, default=2026)
    a = ap.parse_args(argv)
    sched = pd.read_csv(a.schedule)
    f = features(sched)
    d = f[f.done & f.total_line.notna() & (f.season >= FIRST_SEASON)].reset_index(drop=True)
    seasons = sorted(d.season.unique())
    base_mse = float((d["resid"] ** 2).mean())  # market only: predict residual = 0
    tried = 0
    best = None
    for lam in PENALTIES:
        mse, per = cv_mse(d, FEATURES, lam, seasons); tried += 1
        if best is None or mse < best[0]:
            best = (mse, lam, per)
    mse_all, lam, per_all = best
    out = {"n_games": int(len(d)), "seasons": [int(s) for s in seasons], "market_only_mse": round(base_mse, 3),
           "full_model_mse": round(mse_all, 3), "penalty": lam, "features_tried": len(FEATURES), "penalties_tried": len(PENALTIES),
           "models_fitted": tried, "angles": {}}
    # per-angle drop-one added value
    for feat in FEATURES:
        cols = [c for c in FEATURES if c != feat]
        mse_wo, per_wo = cv_mse(d, cols, lam, seasons); tried += 1
        helped = sum(1 for s in seasons if per_all[s] < per_wo[s])
        group = next(g for g, fs in GROUPS.items() if feat in fs)
        on = d[d[feat] > 0.0] if feat not in ("referee_tendency", "coach_tendency", "teams_vs_line", "team_over_tendency", "line_level") else None
        rec = None
        if on is not None and len(on):
            ov = int((on.resid > 0).sum()); un = int((on.resid < 0).sum()); push = int((on.resid == 0).sum())
            rec = {"games": int(len(on)), "over": ov, "under": un, "push": push, "mean_resid": round(float(on.resid.mean()), 2)}
        out["angles"][feat] = {"group": group, "mse_without": round(mse_wo, 4), "added_value_mse": round(mse_wo - mse_all, 4),
                               "seasons_helped": helped, "seasons": len(seasons), "record": rec}
    m = ridge(d[FEATURES].to_numpy(float), d["resid"].to_numpy(float), lam)
    mu, sd, ym, w = m
    out["intercept"] = float(ym)
    for i, feat in enumerate(FEATURES):
        out["angles"][feat].update(mean=float(mu[i]), std=float(sd[i]), coef_points_per_sd=float(w[i]))
        ad = out["angles"][feat]
        # tag: decided by held-out value and consistency, not by the size of a coefficient
        if ad["added_value_mse"] > 0.05 and ad["seasons_helped"] >= 0.6 * ad["seasons"]:
            ad["tag"] = "matters"
        elif ad["added_value_mse"] > 0.0 and (ad["record"] is None or ad["record"]["games"] >= 150):
            ad["tag"] = "small effect"
        else:
            ad["tag"] = "too few games to tell" if (ad["record"] and ad["record"]["games"] < 150) else "no effect beyond the line"
    out["models_fitted"] = tried
    out["note"] = ("Held-out squared error of (total - line): market only vs ridge on angles. Angles are judged only by whether they move the total beyond the line. "
                   "Live drive efficiency, pass rate over expected, pressure and in-game field position are NOT in this model: no live play-level feed exists in the snapshot.")
    Path(a.out).write_text(json.dumps(out, indent=1))
    if a.current_out:
        cur = f[(f.season == a.season) & f.total_line.notna()]
        games = {}
        for _, r in cur.iterrows():
            lines = []
            tot = out["intercept"] * 0.0
            for feat in FEATURES:
                ad = out["angles"][feat]
                z = (float(r[feat]) - ad["mean"]) / ad["std"]
                shift = ad["coef_points_per_sd"] * z
                tot += shift
                lines.append({"angle": feat, "group": ad["group"], "value": round(float(r[feat]), 3), "shift_points": round(float(shift), 2),
                              "tag": ad["tag"], "added_value": ad["added_value_mse"], "seasons_helped": ad["seasons_helped"],
                              "seasons": ad["seasons"], "record": ad["record"]})
            key = f'{r["_gameday"].strftime("%Y-%m-%d")}|{r["_away_team"]}|{r["_home_team"]}'
            games[key] = {"total_line": float(r["total_line"]), "total_shift": round(float(tot + out["intercept"]), 2), "angles": lines,
                          "teams": {"home_for": _n(r["_home_for"]), "home_against": _n(r["_home_against"]), "away_for": _n(r["_away_for"]),
                                    "away_against": _n(r["_away_against"]), "games_used": int(r["_team_games"])},
                          "setting": {"weekday": r["_weekday"], "kickoff": r["_gametime"], "roof": r["_roof"], "surface": r["_surface"],
                                      "referee": r["_referee"], "home_coach": r["_home_coach"], "away_coach": r["_away_coach"]}}
        Path(a.current_out).write_text(json.dumps({"model": {k: out[k] for k in ("n_games", "market_only_mse", "full_model_mse", "features_tried", "penalties_tried", "models_fitted", "seasons")},
                                                  "games": games}, separators=(",", ":"), default=str))
    print(json.dumps({k: out[k] for k in ("n_games", "market_only_mse", "full_model_mse", "penalty", "models_fitted")}, indent=1))
    for k, v in sorted(out["angles"].items(), key=lambda kv: -kv[1]["added_value_mse"]):
        print(f'{k:20s} added {v["added_value_mse"]:+.4f} seasons {v["seasons_helped"]}/{v["seasons"]} coef/sd {v["coef_points_per_sd"]:+.2f} pts  {v["tag"]:24s} {v["record"]}')


if __name__ == "__main__":
    main()
