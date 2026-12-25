"""NBA walk-forward test of the similar-games window distribution (leave-one-season-out), same method as the NFL script.

Totals only. Per held-out game and clock: lines around the plain-average median (+-12, +-6, 0), P(over) from (a) the plain average at that
clock, (b) a normal around the game's pregame-pace expectation, (c) the similar-games kernel; log loss and calibration. Does NOT test
against market prices (see backtest_scenario_vs_live_market.py for that). LICENCE: an index built from the unlicensed closing-lines
file is offline only; this script only prints fitted settings and scores.
"""
from __future__ import annotations

import argparse
import json
import sys
from math import erf, sqrt
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.scenario import similar as SIM  # noqa: E402
from syndicate.features.scenario.similar import Index, _col, similar, window_target  # noqa: E402

CLOCKS = [360, 720, 1080, 1440, 1800, 2160, 2520]
LENGTH = 2880


def ll(p, y):
    p = min(max(p, 0.02), 0.98)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", required=True); ap.add_argument("--shrink", type=float, default=30.0); ap.add_argument("--beta", type=float, default=0.0)
    ap.add_argument("--bw", default="10,10,10", help="pace,margin,total bandwidths"); ap.add_argument("--every", type=int, default=3)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    p_, m_, t_ = (float(x) for x in a.bw.split(","))
    bw = {"pace": p_, "margin": m_, "total": t_}
    blob = json.loads(Path(a.index).read_text())
    idx = Index.from_json(blob)
    keep = np.array([t is not None for t in idx.total]) if idx.total.dtype == object else ~np.isnan(idx.total)
    idx = idx.subset(keep)
    res = {k: [] for k in ("plain", "pace", "knn")}
    cal = []
    for s in sorted(set(idx.season.tolist())):
        train, test = idx.subset(idx.season != s), idx.subset(idx.season == s)
        for t in CLOCKS:
            for end in (LENGTH, 1440 if t < 1440 else LENGTH):
                if end <= t:
                    continue
                ytr = window_target(train, t, end, "total")
                med = float(np.median(ytr)); sd = float(np.std(ytr))
                ytest = window_target(test, t, end, "total")
                c = _col(t, LENGTH)
                for gi in range(0, len(test.ids), a.every):
                    d = similar(train, t=t, we=end, home_pts=test.h[gi, c], away_pts=test.a[gi, c], pre_total=test.total[gi], shrink=a.shrink, beta=a.beta, bandwidth=bw)
                    mu = test.total[gi] * (end - t) / LENGTH
                    for off in (-12, -6, 0, 6, 12):
                        line = round(med + off) + 0.5
                        yo = 1.0 if ytest[gi] > line else 0.0
                        pp = float((ytr > line).mean())
                        pc = 0.5 * (1 - erf((line - mu) / (sd * sqrt(2))))
                        pk = d.p_over(line)
                        res["plain"].append(ll(pp, yo)); res["pace"].append(ll(pc, yo)); res["knn"].append(ll(pk, yo)); cal.append((pk, yo))
    cal = np.array(cal)
    bins = [{"p_lo": round(float(lo), 1), "n": int(((cal[:, 0] >= lo) & (cal[:, 0] < lo + .1)).sum()), "pred": round(float(cal[(cal[:, 0] >= lo) & (cal[:, 0] < lo + .1), 0].mean()), 3),
             "hit": round(float(cal[(cal[:, 0] >= lo) & (cal[:, 0] < lo + .1), 1].mean()), 3)} for lo in np.arange(0, 1, .1) if ((cal[:, 0] >= lo) & (cal[:, 0] < lo + .1)).sum()]
    out = {"n": len(res["knn"]), "games": int(len(idx.ids)), "log_loss": {k: round(float(np.mean(v)), 4) for k, v in res.items()}, "calibration": bins, "bw": bw, "shrink": a.shrink, "beta": a.beta}
    print(json.dumps(out, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
