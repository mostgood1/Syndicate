"""Cross-season selection: pick each config on the OTHER season, read it on this one.

    PYTHONPATH=. python scripts/ncaaf_rating_crossseason.py --data DIR --polls FILE
"""
from __future__ import annotations

import argparse
import itertools
from pathlib import Path

from scripts.ncaaf_rating_grade import Lab, abs_mae, report, run_b0, run_b1, run_ridge, slices

STEP1 = [dict(kind=k, mix=m, lam=l, rho=0.5) for (k, m), l in itertools.product((("pts", 0), ("mix", 0.5), ("drv", 0)), (3, 5, 10))]
STEP2 = [dict(kind=k, mix=m, lam=l, rho=0.5, fade=f, pscale=1.0, conf=c, lam_conf=30)
         for (k, m), l, f, c in itertools.product((("pts", 0), ("mix", 0.5)), (3, 5, 10), (12, 16), (False, True))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--polls")
    a = ap.parse_args()
    lab = Lab(Path(a.data), [2023, 2024, 2025], polls=a.polls)
    tags = slices(lab)
    years = (2024, 2025)
    res = {}
    for name, grid in (("step1", STEP1), ("step2", STEP2)):
        res[name] = []
        for cfg in grid:
            p = {Y: run_ridge(lab, Y, cfg) for Y in years}
            res[name].append((cfg, p))
    preds = {"elo": {}, "step1": {}, "step2": {}}
    for Y in years:
        preds["elo"].update(run_b1(lab, Y))
        other = [y for y in years if y != Y][0]
        for name in ("step1", "step2"):
            cfg, p = min(res[name], key=lambda cp: abs_mae(lab, cp[1][other], list(cp[1][other]), "margin"))
            print(f"{name} for {Y}: chosen on {other}: {cfg}")
            preds[name].update(p[Y])
    preds["avg"] = {i: (0.5 * preds["elo"][i][0] + 0.5 * preds["step2"][i][0], preds["step2"][i][1]) for i in preds["step2"]}
    report(lab, preds, [("step1", "elo"), ("step2", "step1"), ("step2", "elo"), ("avg", "elo")], tags, set(years), what=("margin",))
    report(lab, {"b0": {**run_b0(lab, 2024), **run_b0(lab, 2025)}, "step2": preds["step2"], "step1": preds["step1"]},
           [("step1", "b0"), ("step2", "b0"), ("step2", "step1")], tags, set(years), what=("total",))


if __name__ == "__main__":
    main()
