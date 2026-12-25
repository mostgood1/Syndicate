"""Main-line legs: where is our price-free chance right, and how does it compare with the book price? NBA props, read-only.

Rows come from study_prop_inputs.build (sheet pool, graded from box scores). New features here are rebuilt from games BEFORE the row's date:
mean/sd of the stat over the last 15 and last 5 games, per-minute rate x recent minutes, own hit rate at this line (last 15 / all prior).
Model A = logistic on those (no price). Model B = A + logit(no-vig price). Fit on the earlier 70% of dates, scored on the later 30%.
Usage: python fit_main_line.py SHEET_DIR RECON_DIR [--json out.json]
"""
import argparse, json, math, sys
from collections import defaultdict
import numpy as np
import study_prop_inputs as sp


def logit(p): p = min(max(p, 1e-4), 1 - 1e-4); return math.log(p / (1 - p))


def feats(r, logs):
    prior = [g for g in logs.get(r["who"], []) if g[0] < r["date"] and g[3]["min"] > 0]
    if len(prior) < 10: return None
    st, line, sg = r["stat"], r["line"], (1 if r["side"] == "over" else -1)
    v = np.array([g[3][st] for g in prior]); m = np.array([g[3]["min"] for g in prior])
    l15, l5 = v[-15:], v[-5:]
    sd = max(float(l15.std()), 0.75 * math.sqrt(max(float(l15.mean()), 0.5)))  # floor: count stats are at least Poisson-ish
    z15 = sg * (l15.mean() - line) / sd
    z5 = sg * (l5.mean() - line) / sd
    rate = float(v[-15:].sum() / max(m[-15:].sum(), 1)) * float(m[-5:].mean())
    zr = sg * (rate - line) / sd
    hit15 = float(np.mean(sg * (l15 - line) > 0)) - float(np.mean(l15 == line)) * 0.5 * 0 
    hita = float(np.mean(sg * (v - line) > 0))
    mcv = float(m[-10:].std() / max(m[-10:].mean(), 1))
    f = r["feats"]
    return {"z15": z15, "z5": z5, "zr": zr, "hit15": hit15 - 0.5, "hita": hita - 0.5, "mcv": mcv, "min5": float(m[-5:].mean()),
            "proj": f.get("projection", 0.0), "opp": f.get("opp_allows", 0.0), "vso": f.get("vs_opponent", 0.0),
            "form10": f.get("form10", 0.0), "rest": f.get("rest_days", 0.0)}


NAMES = ["z15", "z5", "zr", "hit15", "hita", "proj", "opp", "vso", "form10", "rest"]


def fit(X, y, off, l2=3.0, it=60):
    X = np.c_[np.ones(len(X)), X]; b = np.zeros(X.shape[1])
    for _ in range(it):
        z = X @ b + off; p = 1 / (1 + np.exp(-z)); W = p * (1 - p)
        g = X.T @ (p - y) + l2 * np.r_[0, b[1:]]; H = (X * W[:, None]).T @ X + l2 * np.diag(np.r_[0, np.ones(len(b) - 1)])
        b -= np.linalg.solve(H, g)
    return b


def pred(b, X, off): return 1 / (1 + np.exp(-(np.c_[np.ones(len(X)), X] @ b + off)))


def boot_ci(hit, n=2000, seed=1):
    rng = np.random.default_rng(seed); h = np.asarray(hit, float)
    if len(h) < 5: return (None, None)
    m = [h[rng.integers(0, len(h), len(h))].mean() for _ in range(n)]
    return (float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5)))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("sheets"); ap.add_argument("recon"); ap.add_argument("--json")
    a = ap.parse_args()
    rows = sp.build(a.sheets, a.recon); logs, _ = sp.load_recon(a.recon)
    D = []
    for r in rows:
        f = feats(r, logs)
        if f: D.append((r, f))
    dates = sorted({r["date"] for r, _ in D}); cut = dates[int(len(dates) * 0.7)]
    tr = [(r, f) for r, f in D if r["date"] < cut]; te = [(r, f) for r, f in D if r["date"] >= cut]
    Xf = lambda S: np.array([[f[n] for n in NAMES] for _, f in S]); y = lambda S: np.array([r["y"] for r, _ in S])
    mu, sdv = Xf(tr).mean(0), Xf(tr).std(0) + 1e-9
    Z = lambda S: (Xf(S) - mu) / sdv
    off = lambda S: np.array([logit(r["pm"]) for r, _ in S])
    A = fit(Z(tr), y(tr), 0 * off(tr)); B = fit(Z(tr), y(tr), off(tr))
    pA, pB, pM = pred(A, Z(te), 0 * off(te)), pred(B, Z(te), off(te)), np.array([r["pm"] for r, _ in te]); yt = y(te)
    br = lambda p: float(np.mean((p - yt) ** 2))
    out = {"cut": cut, "n_train": len(tr), "n_test": len(te), "train_dates": len([d for d in dates if d < cut]), "test_dates": len([d for d in dates if d >= cut]),
           "brier": {"ours_price_free": br(pA), "price": br(pM), "price_plus_ours": br(pB), "coin": 0.25}, "coef_A": dict(zip(["b0"] + NAMES, map(float, A))), "coef_B": dict(zip(["b0", *NAMES], map(float, B)))}
    # calibration of price-free chance, test rows
    cal = []
    for lo, hi in [(0.5, .6), (.6, .65), (.65, .7), (.7, .75), (.75, .8), (.8, .85), (.85, .9), (.9, 1.01)]:
        for nm, p in (("ours", pA), ("price", pM), ("price+ours", pB)):
            m = (p >= lo) & (p < hi)
            if m.sum(): cal.append({"who": nm, "band": f"{lo:.2f}-{min(hi,1):.2f}", "n": int(m.sum()), "stated": float(p[m].mean()), "hit": float(yt[m].mean()), "ci": boot_ci(yt[m])})
    out["calibration"] = cal
    # segments: stat x side, price-lopsided; choose on train (hit-rate of price+ours >= .70), check on test
    seg = defaultdict(lambda: [[], [], []])
    def key(r): return f'{r["stat"]}|{r["side"]}'
    for (r, f), p in zip(te, pB): seg[key(r)][0].append(r["y"]); seg[key(r)][1].append(p); seg[key(r)][2].append(r["pm"])
    out["segments_test"] = [{"seg": k, "n": len(v[0]), "hit": float(np.mean(v[0])), "stated_b": float(np.mean(v[1])), "price": float(np.mean(v[2]))} for k, v in sorted(seg.items()) if len(v[0]) >= 40]
    # agreement: price >= .65 and our price-free chance also >= .65
    for thr in (.60, .65, .70):
        m = (pM >= thr) & (pA >= thr); m2 = (pM >= thr)
        out[f"both_ge_{int(thr*100)}"] = {"n": int(m.sum()), "hit": float(yt[m].mean()) if m.sum() else None, "ci": boot_ci(yt[m]), "price_only_n": int(m2.sum()), "price_only_hit": float(yt[m2].mean()) if m2.sum() else None, "price_stated": float(pM[m2].mean()) if m2.sum() else None}
    out["spread_ours_ge60"] = float((pA >= .6).mean())
    json.dump(out, open(a.json, "w"), indent=1) if a.json else None
    print(json.dumps(out, indent=1))

if __name__ == "__main__": main()
