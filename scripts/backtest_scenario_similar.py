"""Walk-forward test of the similar-games window distribution (leave-one-season-out).

For each held-out game and clock, reads the real state, builds lines around the plain-average median and
compares P(over) from (a) the plain average at that clock, (b) a pregame-total pace model, (c) the
similar-games kernel, by log loss and calibration. NO market lines: this tests the distribution only.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.scenario.similar import Index, _col, similar, window_target, STEP  # noqa: E402

CLOCKS = [300, 900, 1500, 1800, 2100, 2700, 3000]
WINDOWS = {"rest_of_game": 3600, "rest_of_half": None}


def ll(p, y):
    p = min(max(p, 0.02), 0.98)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def run(idx: Index, shrink: float, beta: float = 0.0, bw_total: float = 4.0):
    from syndicate.features.scenario import similar as SIM
    SIM.BANDWIDTH = {**SIM.BANDWIDTH, "total": bw_total}
    res = {k: [] for k in ("plain", "pace", "knn")}
    cal = []
    seasons = sorted(set(idx.season.tolist()))
    for s in seasons:
        train, test = idx.subset(idx.season != s), idx.subset(idx.season == s)
        for t in CLOCKS:
            for wname, we in WINDOWS.items():
                end = we if we else (1800 if t < 1800 else 3600)
                if end <= t:
                    continue
                ytr = window_target(train, t, end, "total")
                plain_med = float(np.median(ytr))
                for gi in range(len(test.ids)):
                    c = _col(t)
                    hp, ap = test.h[gi, c], test.a[gi, c]
                    y_true = window_target(test, t, end, "total")[gi]
                    d = similar(train, t=t, we=end, home_pts=hp, away_pts=ap, pre_total=test.total[gi], shrink=shrink, beta=beta)
                    mu_pace = test.total[gi] * (end - t) / 3600.0
                    sd = float(np.std(ytr))
                    for off in (-6, -3, 0, 3, 6):
                        line = round(plain_med + off) + 0.5
                        yo = 1.0 if y_true > line else 0.0
                        p_plain = float((ytr > line).mean())
                        # normal approx around pregame pace
                        from math import erf, sqrt
                        p_pace = 0.5 * (1 - erf((line - mu_pace) / (sd * sqrt(2))))
                        p_knn = d.p_over(line)
                        res["plain"].append(ll(p_plain, yo)); res["pace"].append(ll(p_pace, yo)); res["knn"].append(ll(p_knn, yo))
                        cal.append((p_knn, yo))
    return {k: float(np.mean(v)) for k, v in res.items()}, cal, len(res["knn"])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", required=True)
    ap.add_argument("--shrink", type=float, default=30.0)
    ap.add_argument("--beta", type=float, default=0.0)
    ap.add_argument("--bw-total", type=float, default=4.0)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    idx = Index.from_json(json.loads(Path(a.index).read_text()))
    scores, cal, n = run(idx, a.shrink, a.beta, a.bw_total)
    cal = np.array(cal)
    bins = []
    for lo in np.arange(0, 1, 0.1):
        m = (cal[:, 0] >= lo) & (cal[:, 0] < lo + 0.1)
        if m.sum():
            bins.append({"p_lo": round(float(lo), 1), "n": int(m.sum()), "mean_pred": round(float(cal[m, 0].mean()), 3), "hit": round(float(cal[m, 1].mean()), 3)})
    out = {"n_probs": n, "log_loss": scores, "calibration": bins, "shrink": a.shrink, "beta": a.beta, "bw_total": a.bw_total}
    print(json.dumps(out, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
