#!/usr/bin/env python3
"""Registered test A4 (rules: .syndicate/signal_scoring_prereg_2026-12-26.md, section A4): do projected minutes add to the market for NBA props?
One feature pair (dmin, rmin) from cards_sim_detail min_mean stamped before 12:00Z on game day (~/a4/minutes.json). Read-only, one job, small memory."""
from __future__ import annotations
import argparse, glob, json, math, os, random, statistics, sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(__file__))
from signal_score_test_nba_props import rows_for_day, load_box, nk, logit, fit_ridge, predict, logloss, SPLIT  # noqa: E402


def ci(rows, fn, B=2000, lo=0.00625, hi=0.99375, seed=11):
    by = defaultdict(list)
    for r in rows:
        by[r["ev"]].append(r)
    keys = list(by); rnd = random.Random(seed); v = []
    for _ in range(B):
        v.append(fn([r for k in (rnd.choice(keys) for _ in keys) for r in by[k]]))
    v.sort()
    return fn(rows), v[int(lo * B)], v[int(hi * B) - 1], v[int(0.025 * B)], v[int(0.975 * B) - 1]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="signal_score_nba_minutes_a4_result.json")
    a = ap.parse_args(); home = os.path.expanduser("~")
    box = load_box(home + "/espn_nba_box")
    mins = json.load(open(home + "/a4/minutes.json"))
    mm = {(d, nk(n)): m for d, rows in mins.items() for _, n, m in rows}  # (date, name) -> min_mean
    rows = []
    for f in sorted(glob.glob(home + "/ledgers/nba_q/q_*.jsonl.gz")):
        rows += rows_for_day(f, box, os.path.basename(f)[2:12])
    base = len(rows); keep = []
    for r in rows:
        m = mm.get((r["date"], r["pl"]))
        if m is None:
            continue
        hist = [h for h in box.get(r["pl"], []) if h["date"] < r["date"]][-10:]
        if len(hist) < 5:
            continue
        avg = statistics.fmean(h["min"] for h in hist)
        if avg <= 0:
            continue
        r2 = dict(r); r2["m"] = m; r2["avg"] = avg; keep.append(r2)
    res = {"a1_lines": base, "with_minutes": len(keep), "dates": len({r["date"] for r in keep})}

    def feats(r, m):
        return r["x"] + [(m - r["avg"]) / 10.0, m / r["avg"] - 1.0]

    fit = [r for r in keep if r["date"] < SPLIT]; test = [r for r in keep if r["date"] >= SPLIT]
    res.update({"fit": len(fit), "test": len(test), "games_test": len({r["ev"] for r in test})})
    if len(fit) < 500 or len(test) < 500:
        res["status"] = "UNREADABLE"; json.dump(res, open(a.out, "w"), indent=1); print(json.dumps(res)); return
    ytr = [r["y"] for r in fit]; off = [logit(r["fair"]) for r in fit]; offt = [logit(r["fair"]) for r in test]

    def run(shuf=None):
        xs = [feats(r, (shuf[i] if shuf else r["m"])) for i, r in enumerate(fit)]
        xt = [feats(r, r["m"]) for r in test]  # placebo shuffles the fit-side values only? no: see below
        return xs, xt

    m1 = fit_ridge([r["x"] for r in fit], ytr, off); p1, _ = predict(m1, [r["x"] for r in test], offt)
    xf = [feats(r, r["m"]) for r in fit]; xt = [feats(r, r["m"]) for r in test]
    m2 = fit_ridge(xf, ytr, off); p2, _ = predict(m2, xt, offt)
    for i, r in enumerate(test):
        r["p1"], r["p2"] = float(p1[i]), float(p2[i])
    ll = lambda f: statistics.fmean(logloss(f(r), r["y"]) for r in test)
    res["logloss"] = {"market": ll(lambda r: r["fair"]), "market_plus_first_signals": ll(lambda r: r["p1"]), "plus_minutes": ll(lambda r: r["p2"])}
    g = lambda rs: statistics.fmean(logloss(r["p1"], r["y"]) - logloss(r["p2"], r["y"]) for r in rs)
    pt, l9875, u9875, l95, u95 = ci(test, g)
    res["gain_minutes_over_first_signals"] = {"point": pt, "ci_9875": [l9875, u9875], "ci_95": [l95, u95]}
    gm = lambda rs: statistics.fmean(logloss(r["fair"], r["y"]) - logloss(r["p2"], r["y"]) for r in rs)
    res["gain_vs_market_with_minutes"] = ci(test, gm)[:3]
    ds = sorted({r["date"] for r in test}); half = ds[len(ds) // 2]
    res["halves"] = {"first": g([r for r in test if r["date"] < half]), "second": g([r for r in test if r["date"] >= half]), "split_date": half}
    res["coef_minutes"] = dict(zip(["dmin", "rmin"], m2["b"][-2:]))
    # sign check on counting stats: dmin coef on OVER chance should be > 0 (stat markets only; all markets here are counting stats)
    # placebo: shuffle min_mean within date among the matched player-dates, in BOTH fit and test; refit
    byd = defaultdict(list)
    for r in fit + test:
        byd[r["date"]].append(r)
    rnd = random.Random(5); pg = []
    for _ in range(200):
        sh = {}
        for d, rs in byd.items():
            vals = [r["m"] for r in rs]; rnd.shuffle(vals)
            for r, v in zip(rs, vals):
                sh[id(r)] = v
        mm2 = fit_ridge([feats(r, sh[id(r)]) for r in fit], ytr, off)
        pp, _ = predict(mm2, [feats(r, sh[id(r)]) for r in test], offt)
        pg.append(statistics.fmean(logloss(r["p1"], r["y"]) - logloss(float(pp[i]), r["y"]) for i, r in enumerate(test)))
    pg.sort(); res["placebo"] = {"n": len(pg), "p95": pg[int(0.95 * len(pg)) - 1], "max": pg[-1], "mean": statistics.fmean(pg)}
    res["verdict_inputs"] = {"lb_9875_above_0": l9875 > 0, "beats_placebo_p95": pt > res["placebo"]["p95"],
                              "same_sign_both_halves": res["halves"]["first"] > 0 and res["halves"]["second"] > 0,
                              "coef_dmin_positive": m2["b"][-2] > 0}
    res["pass_candidate"] = all(res["verdict_inputs"].values())
    json.dump(res, open(a.out, "w"), indent=1, default=str); print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
