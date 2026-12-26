#!/usr/bin/env python3
"""Fit the small next-drive model behind syndicate/features/live_reader/reader.py and write data/nfl_drive_model.json.

  cd <scratch dir>; NFL_STUDY_OUT=. python <repo>/scripts/nfl_drive_study/build.py     # drive table (needs the nflverse pack)
  NFL_STUDY_OUT=. python <repo>/scripts/nfl_drive_study/feat.py                       # pregame + in-game features
  python <repo>/scripts/build_nfl_drive_model.py --feat feat.pkl

Multinomial logit (nothing / field goal / touchdown) on what the chat knows live: yards to the goal, score margin, seconds left in the half, half, timeouts,
home, pregame total and spread. Trained 2021-2024, tested on 2025-26. The `study` block records the held-out comparison of the in-game form features
(success rate, EPA, pass/run split, stalls, sacks, pace) against pregame-only: they add nothing, so the model does not use them.
"""
import argparse, json
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss

OUT = Path(__file__).resolve().parents[1] / "syndicate/features/live_reader/data/nfl_drive_model.json"
FEATS = ["yl", "yl2", "margin", "lhsr", "half1", "to_pos", "to_def", "home", "ptotal", "pspread"]


def feats(d: pd.DataFrame) -> pd.DataFrame:
    x = pd.DataFrame(index=d.index)
    x["yl"] = d.yl; x["yl2"] = d.yl ** 2 / 100.0
    x["margin"] = d.score_diff.clip(-21, 21); x["lhsr"] = np.log1p(d.hsr.clip(lower=0))
    x["half1"] = d.half1; x["to_pos"] = d.to_pos.fillna(3); x["to_def"] = d.to_def.fillna(3)
    x["home"] = d.home; x["ptotal"] = d.ptotal.fillna(46.0); x["pspread"] = d.pspread.fillna(0.0).clip(-14, 14)
    return x[FEATS]


def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--feat", default="feat.pkl"); ap.add_argument("--out", default=str(OUT)); a = ap.parse_args()
    D = pd.read_pickle(a.feat); D = D[D.season >= 2021]
    tr, te = D[D.season <= 2024], D[D.season >= 2025]
    X = feats(tr); mu, sd = X.mean(), X.std().replace(0, 1)
    m = LogisticRegression(C=0.5, max_iter=1000).fit((X - mu) / sd, tr.cls)
    def pred(d): return m.predict_proba((feats(d) - mu) / sd)
    base = np.tile(tr.cls.value_counts(normalize=True).sort_index().values, (len(te), 1))
    # yardage-only table = what live_totals.drive_row does
    yo = LogisticRegression(max_iter=500).fit(tr[["yl"]].assign(y2=tr.yl ** 2), tr.cls)
    p_y = yo.predict_proba(te[["yl"]].assign(y2=te.yl ** 2))
    res = {"n_train": int(len(tr)), "n_test": int(len(te)), "test_seasons": [2025, 2026],
           "logloss_league": round(log_loss(te.cls, base), 4), "logloss_yardage_only": round(log_loss(te.cls, p_y), 4), "logloss_model": round(log_loss(te.cls, pred(te)), 4)}
    h = te[te.half1 == 1]; res["logloss_model_first_half"] = round(log_loss(h.cls, pred(h)), 4); res["logloss_yardage_only_first_half"] = round(log_loss(h.cls, yo.predict_proba(h[["yl"]].assign(y2=h.yl ** 2))), 4)
    # seconds a drive uses: ridge-free mean by yard bucket handled by live_totals.drive_row; keep the model's own mean here
    ok = tr[tr.used > 0]
    from sklearn.linear_model import Ridge
    t = Ridge(alpha=10).fit((feats(ok) - mu) / sd, ok.used)
    pt = t.predict((feats(te[te.used > 0]) - mu) / sd)
    res["seconds_rmse"] = round(float(np.sqrt(((te[te.used > 0].used - pt) ** 2).mean())), 1); res["seconds_sd"] = round(float(te[te.used > 0].used.std()), 1)
    doc = {"features": FEATS, "mu": mu.round(6).tolist(), "sd": sd.round(6).tolist(), "classes": ["empty", "fg", "td"],
           "coef": m.coef_.round(6).tolist(), "intercept": m.intercept_.round(6).tolist(),
           "secs_coef": t.coef_.round(4).tolist(), "secs_intercept": round(float(t.intercept_), 3), "check": res,
           "study": {"ingame_added_logloss": "see scripts/nfl_drive_study: pregame GBM 0.9045 vs +in-game 0.9061 (all drives); first half 0.9257 vs 0.9284; rest-of-half points rmse 6.011 vs 6.016",
                     "empty_after_empty": "P(next drive scores) after 0/1/2/3+ empty drives in a row: .434/.436/.395/.427 (first-half drives, 2025-26)"}}
    Path(a.out).write_text(json.dumps(doc, indent=1)); print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
