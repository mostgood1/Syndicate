"""Walk-forward (leave-one-season-out) test of the similar-spot player distribution.

Lines are drawn around the plain-pool median at each clock (offsets in units of the player's expectation) and
P(over) from (a) the plain pool (rescaled by expectation, no state), (b) a normal around expectation x time
left, (c) the similar-spot kernel is compared by log loss and calibration. Pregame/market-line testing is a
separate step: this tests the in-game distribution only.
"""
from __future__ import annotations

import argparse
import json
import sys
from math import erf, sqrt
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.scenario.props import STATS, similar_spot, load  # noqa: E402
from syndicate.features.scenario.similar import Index  # noqa: E402

CLOCKS = [0, 900, 1800, 2400]
OFFS = [-0.25, -0.1, 0.0, 0.1, 0.25]


def ll(p, y):
    p = min(max(p, 0.02), 0.98)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--player-index", required=True)
    ap.add_argument("--totals-index", required=True)
    ap.add_argument("--every", type=int, default=4)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    tot = Index.from_json(json.loads(Path(a.totals_index).read_text()))
    idx = load(a.player_index, tot)
    res = {}
    cal = []
    for stat in STATS:
        sm = idx.stat == STATS.index(stat)
        for season in sorted(set(idx.season[sm].tolist())):
            train = idx.subset(~(idx.season == season))
            test_ids = np.where(sm & (idx.season == season))[0][:: a.every]
            for t in CLOCKS:
                c = t // 60
                for i in test_ids:
                    e = float(idx.prior[i]); x = float(idx.cum[i, c]); fin = float(idx.cum[i, -1]); mg = float(idx.margin[i, c])
                    d = similar_spot(train, stat=stat, t=t, so_far=x, margin=mg, expect=e)
                    if d is None:
                        continue
                    base_rem = d.values  # rescaled pool; equal weights = plain
                    pool_med = float(np.median(base_rem))
                    sd = float(np.std(base_rem))
                    for off in OFFS:
                        line = np.floor(x + pool_med + off * e) + 0.5
                        need = line - x
                        yo = 1.0 if fin > line else 0.0
                        p_plain = float((base_rem > need).mean())
                        mu = e * (1 - t / 3600.0)
                        p_norm = 0.5 * (1 - erf((need - mu) / (max(sd, 1e-6) * sqrt(2))))
                        p_knn = d.p_over(need)
                        r = res.setdefault(stat, {"plain": [], "normal": [], "similar": []})
                        r["plain"].append(ll(p_plain, yo)); r["normal"].append(ll(p_norm, yo)); r["similar"].append(ll(p_knn, yo))
                        cal.append((p_knn, yo))
    out = {s: {k: round(float(np.mean(v)), 4) for k, v in r.items()} | {"n": len(r["similar"])} for s, r in res.items()}
    cal = np.array(cal)
    bins = []
    for lo in np.arange(0, 1, 0.1):
        m = (cal[:, 0] >= lo) & (cal[:, 0] < lo + 0.1)
        if m.sum():
            bins.append({"p_lo": round(float(lo), 1), "n": int(m.sum()), "mean_pred": round(float(cal[m, 0].mean()), 3), "hit": round(float(cal[m, 1].mean()), 3)})
    out = {"log_loss_by_stat": out, "calibration": bins}
    print(json.dumps(out, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
