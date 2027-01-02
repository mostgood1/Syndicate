"""Stages B and C of the NHL rest/travel test (CHECK window 2026-10-07..2026-12-13; the 12-14 holdout is never read). Plan: .syndicate/findings_2027-01-01_nhl_rebuild_1_rest_travel.md
Frozen coefficients come from Stage A-extended (coefA5.json); nothing is refit here.
  B: logit(raw) - logit(close) regressed on the rest terms (does the market price rest and we do not?)
  C: p_new = expit(logit(raw) + b . rest terms); paired Brier vs raw and vs the close, game bootstrap."""
from __future__ import annotations

import argparse, glob, json, os, sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from nhl_rest_travel_features import build  # noqa: E402
from nhl_shot_quality_build import load_boxes  # noqa: E402

ET = ZoneInfo("America/New_York")
TERMS = ["h_b2b", "a_b2b", "h_3in4", "a_3in4", "rest_diff", "miles_diff_k", "tz_diff"]
COLS = ["str_diff", "h_b2b", "a_b2b", "h_3in4", "a_3in4", "rest_diff", "miles_diff_k", "tz_diff"]


def dec(p):
    return 1 + p / 100 if p > 0 else 1 + 100 / -p


def logit(p):
    p = np.clip(np.asarray(p, float), 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def boot(d, n=2000, seed=7):
    d = np.asarray(d)
    rng = np.random.default_rng(seed)
    m = d[rng.integers(0, len(d), (n, len(d)))].mean(1)
    return float(d.mean()), [float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))]


def load_close(quotes, name2ab):
    # close: last pre-commence h2h per book
    last = {}
    for p in sorted(glob.glob(os.path.join(quotes, "*.jsonl"))):
        for l in open(p):
            if not l.strip():
                continue
            r = json.loads(l)
            if r["market"] != "h2h" or r["bookmaker"] not in ("fanatics", "draftkings") or r["selection"] not in ("home", "away"):
                continue
            t, ct = datetime.fromisoformat(r["captured_at"].replace("Z", "+00:00")), datetime.fromisoformat(r["commence_time"].replace("Z", "+00:00"))
            if t > ct:
                continue
            day = str(ct.astimezone(ET).date())
            ab = name2ab.get((day, r["home_team"]))
            if not ab:
                continue
            k = (day, ab, r["bookmaker"], r["selection"])
            if k not in last or t > last[k][0]:
                last[k] = (t, r["price"])
    close = {}
    for (day, ab, bk, sel), (t, pr) in last.items():
        o = last.get((day, ab, bk, "away" if sel == "home" else "home"))
        if sel == "home" and o:
            ph, pa = 1 / dec(pr), 1 / dec(o[1])
            close.setdefault((day, ab), []).append(ph / (ph + pa))
    return close


def main():
    ap = argparse.ArgumentParser()
    for k in ("games", "coef", "pred", "quotes", "box"):
        ap.add_argument("--" + k, required=True, nargs="+" if k == "games" else None)
    a = ap.parse_args()
    sched = pd.DataFrame(build(*a.games))
    sched = sched[(sched.usable == 1) & (sched.day >= "2026-10-07") & (sched.day <= "2026-12-13")].copy()
    sched["rest_diff"] = sched.a_rest - sched.h_rest
    sched["miles_diff_k"] = (sched.a_miles - sched.h_miles) / 1000.0
    sched["tz_diff"] = sched.a_tz.abs() - sched.h_tz.abs()
    boxes = load_boxes(a.box, "2026-12-13")
    name2ab = {(d, h): v["home"] for (d, h), v in boxes.items()}
    # raw model
    raw = {}
    for p in glob.glob(os.path.join(a.pred, "*.csv")):
        try:
            d = pd.read_csv(p)
        except Exception:
            continue
        if len(d) == 0 or "p_home_ml_raw" not in d:
            continue
        for _, r in d.iterrows():
            ab = name2ab.get((str(r["date"]), r["home"]))
            if ab and pd.notna(r["p_home_ml_raw"]):
                raw[(str(r["date"]), ab)] = float(r["p_home_ml_raw"])
    close = load_close(a.quotes, name2ab)
    rows = []
    for _, g in sched.iterrows():
        k = (g.day, g.home)
        if k in raw and k in close:
            rows.append({**g.to_dict(), "raw": raw[k], "close": float(np.mean(close[k]))})
    df = pd.DataFrame(rows)
    df["y"] = (df.hs > df["as"]).astype(float)
    print("games", len(df), "of", len(sched), flush=True)
    co = json.load(open(a.coef))["frozen_b"]
    b = dict(zip(["intercept"] + COLS, co))
    shift = sum(b[t] * df[t] for t in TERMS)
    df["new"] = 1 / (1 + np.exp(-(logit(df.raw) + shift)))
    res = {"games": int(len(df)), "brier": {c: round(float(((df[c] - df.y) ** 2).mean()), 5) for c in ("raw", "new", "close")}}
    # Stage B
    gap = pd.Series(logit(df.raw) - logit(df.close))
    X = np.column_stack([np.ones(len(df))] + [df[t].values for t in TERMS])
    rng = np.random.default_rng(7)
    bb = np.linalg.lstsq(X, gap.values, rcond=None)[0]
    bs = np.array([np.linalg.lstsq(X[i], gap.values[i], rcond=None)[0] for i in (rng.integers(0, len(df), len(df)) for _ in range(1000))])
    res["stage_b_gap_on_terms"] = {n: {"coef": round(float(bb[j]), 4), "ci95": [round(float(np.percentile(bs[:, j], 2.5)), 4), round(float(np.percentile(bs[:, j], 97.5)), 4)]} for j, n in enumerate(["intercept"] + TERMS)}
    res["stage_b_frozen_shift_sd_pp"] = round(float(((df.new - df.raw) * 100).std()), 2)
    # Stage C
    for nm, x, y in (("new_vs_raw", "new", "raw"), ("new_vs_close", "new", "close"), ("raw_vs_close", "raw", "close")):
        d = (df[x] - df.y) ** 2 - (df[y] - df.y) ** 2
        m, ci = boot(d)
        res[f"stage_c_{nm}"] = {"d_brier": round(m, 5), "ci95": [round(ci[0], 5), round(ci[1], 5)]}
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
