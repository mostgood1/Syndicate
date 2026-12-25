"""Our-data chance for NBA player props, built WITHOUT the price, and how it compares with the market's chance on the same games.

`[2026-12-25, Amyn: "I don't want the odds to dictate if we select it. Our data should lead us."]` Inputs are only what the cheat-sheet row carries
that does not come from a price: the last-10 hit rate against THIS line, the sim's projection against the line, and the record against this
opponent (signed so + favours the side taken). No odds, no consensus probability, no sim win-probability (the sheet's `p_model` may lean on the market, so it
is not used). Logistic regression fitted on the earlier 70% of dates; everything below is read on the later 30%.
Output: `syndicate/features/shared/our_chance_model.json` (coefficients + the held-out accuracy tables the page shows).
Usage: python scripts/fit_our_chance.py SHEET_DIR RECON_DIR [--out path]
"""
from __future__ import annotations

import argparse
import json
import math
import random
from collections import defaultdict
from pathlib import Path

import numpy as np

import study_prop_inputs as sp  # same directory

FEATURES = ["form10", "projection", "vs_opponent"]
BANDS = [(0.0, 0.4), (0.4, 0.5), (0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 1.01)]


def _fit(X, y, l2=2.0):
    A = np.hstack([np.ones((len(X), 1)), X])
    b = np.zeros(A.shape[1])
    pen = np.eye(len(b)) * l2
    pen[0, 0] = 0
    for _ in range(60):
        p = 1 / (1 + np.exp(-(A @ b)))
        g = A.T @ (p - y) + pen @ b
        H = (A * (p * (1 - p))[:, None]).T @ A + pen
        step = np.linalg.solve(H, g)
        b -= step
        if np.abs(step).max() < 1e-9:
            break
    return b


def predict(b, mu, sd, feats):
    """feats: dict name->value (missing -> 0 after standardising = the training mean)."""
    z = b[0]
    for i, n in enumerate(FEATURES):
        if n in feats:
            z += b[1 + i] * (feats[n] - mu[i]) / sd[i]
    return 1 / (1 + math.exp(-z))


def band_table(pairs, ys, label):
    out = []
    for lo, hi in BANDS:
        idx = [i for i, p in enumerate(pairs) if lo <= p < hi]
        if len(idx) < 30:
            continue
        out.append({"lo": lo, "hi": min(hi, 1.0), "n": len(idx), "stated": round(float(np.mean([pairs[i] for i in idx])), 4),
                    "hit": round(float(np.mean([ys[i] for i in idx])), 4)})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sheets"); ap.add_argument("recon")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "syndicate/features/shared/our_chance_model.json"))
    a = ap.parse_args()
    rows = [r for r in sp.build(a.sheets, a.recon)]
    rows = [r for r in rows if r["feats"].get("form10") is not None and r["feats"].get("projection") is not None]
    dates = sorted({r["date"] for r in rows})
    cut = dates[int(len(dates) * 0.7)]
    tr = [r for r in rows if r["date"] < cut]; te = [r for r in rows if r["date"] >= cut]
    def mat(rs):
        return np.array([[r["feats"].get(n, np.nan) for n in FEATURES] for r in rs])
    Xtr = mat(tr); mu = np.nanmean(Xtr, 0); sd = np.nanstd(Xtr, 0) + 1e-9
    def prep(X):
        Z = (X - mu) / sd
        return np.nan_to_num(Z, nan=0.0)
    b = _fit(prep(Xtr), np.array([r["y"] for r in tr]))
    Xte = prep(mat(te)); yte = np.array([r["y"] for r in te])
    ours = 1 / (1 + np.exp(-(b[0] + Xte @ b[1:])))
    mkt = np.array([r["pm"] for r in te])
    brier = lambda p: float(((p - yte) ** 2).mean())
    by = defaultdict(list)
    for r, o, m in zip(te, ours, mkt):
        by[r["date"]].append(((o - r["y"]) ** 2) - ((m - r["y"]) ** 2))
    ks = list(by); rng = random.Random(7); means = []
    for _ in range(4000):
        t = c = 0
        for k in rng.choices(ks, k=len(ks)):
            t += sum(by[k]); c += len(by[k])
        means.append(t / c)
    means.sort()
    res = {
        "sport_market": "nba|player_props", "features": FEATURES, "coef": [round(float(x), 5) for x in b], "mu": [round(float(x), 5) for x in mu],
        "sd": [round(float(x), 5) for x in sd], "train_rows": len(tr), "test_rows": len(te), "train_before": cut, "dates": [dates[0], dates[-1]],
        "test_brier_ours": round(brier(ours), 4), "test_brier_market": round(brier(mkt), 4), "test_brier_coin": 0.25,
        "ours_minus_market_brier": round(float((ours - yte) @ (ours - yte) / len(yte) - (mkt - yte) @ (mkt - yte) / len(yte)), 5),
        "ours_minus_market_ci95": [round(means[100], 5), round(means[3900], 5)],
        "bands_ours": band_table(list(ours), list(yte), "ours"), "bands_market": band_table(list(mkt), list(yte), "market"),
        "spread_of_ours": {"min": round(float(ours.min()), 3), "max": round(float(ours.max()), 3), "share_above_60": round(float((ours >= 0.6).mean()), 4)},
    }
    # same-games comparison: rows where OUR chance is in a band vs what the market said about those same rows
    sel = []
    for lo, hi in BANDS[3:]:
        idx = np.where((ours >= lo) & (ours < hi))[0]
        if len(idx) >= 20:
            sel.append({"ours_band": [lo, min(hi, 1.0)], "n": int(len(idx)), "our_stated": round(float(ours[idx].mean()), 4),
                        "market_said_same_rows": round(float(mkt[idx].mean()), 4), "hit": round(float(yte[idx].mean()), 4)})
    res["same_rows_when_ours_is_high"] = sel
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps({k: v for k, v in res.items() if k not in ("sd", "mu")}, indent=1))


if __name__ == "__main__":
    main()
