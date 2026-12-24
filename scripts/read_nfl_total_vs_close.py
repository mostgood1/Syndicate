"""Graded read of the NFL pregame total vs the close (prereg `.syndicate/prereg_2026-12-22_nfl_total_vs_close.md`).

Inputs are COPIES of fleet artifacts (read-only ssh): `schedules_games.csv` (nflverse, final scores + closing
`total_line`) and `smartsim2_projections_<season>_wk<N>.csv`. Usage:
    python scripts/read_nfl_total_vs_close.py --sched sched.csv --proj-dir DIR --season 2026
Prints step-0 coverage, then A-B MAE, w* (final = close + w*(sim - close)) with game-bootstrap CI95 (2000), Brier
of P(over close) under Normal(total_mean, total_stdev), and the non-decision splits.
"""
from __future__ import annotations

import argparse
import re
from math import erf, sqrt
from pathlib import Path

import numpy as np
import pandas as pd


def load(sched: Path, proj_dir: Path, season: int) -> pd.DataFrame:
    s = pd.read_csv(sched)
    s = s[(s.season == season) & s.home_score.notna()]
    parts = []
    for f in sorted(proj_dir.glob(f"smartsim2_projections_{season}_wk*.csv")):
        wk = int(re.search(r"_wk(\d+)\.csv$", f.name).group(1))
        parts.append(pd.read_csv(f).assign(wk=wk))
    p = pd.concat(parts)
    m = p.merge(s[["game_id", "total_line", "home_score", "away_score", "roof"]], on="game_id")
    m = m[m.total_line.notna()].copy()
    m["fin"] = m.home_score + m.away_score
    print(f"coverage: proj games {p.game_id.nunique()} (wk {sorted(p.wk.unique())}); finals {len(s)}; "
          f"with close {int(s.total_line.notna().sum())}; intersection n={len(m)} (wk {sorted(m.wk.unique())})")
    return m


def stats(d: pd.DataFrame, label: str, rng: np.random.Generator, boots: int = 2000) -> None:
    n = len(d)
    sim, c, f = (d[k].values.astype(float) for k in ("total_mean", "total_line", "fin"))

    def one(ix):
        a, b, y = sim[ix], c[ix], f[ix]
        x, z = a - b, y - b
        return np.mean(abs(a - y) - abs(b - y)), (x * z).sum() / (x * x).sum()

    base = one(np.arange(n))
    bs = np.array([one(rng.integers(0, n, n)) for _ in range(boots)])
    ci = lambda col: tuple(round(float(v), 3) for v in np.percentile(bs[:, col], [2.5, 97.5]))
    zs = (c - sim) / d.total_stdev.values
    p = np.array([0.5 * (1 - erf(v / sqrt(2))) for v in zs])
    keep = f != c
    brier = float(np.mean((p[keep] - (f[keep] > c[keep]))**2))
    print(f"{label}: n={n} MAE sim={np.mean(abs(sim-f)):.2f} close={np.mean(abs(c-f)):.2f} A-B={base[0]:+.2f} CI{ci(0)} "
          f"w*={base[1]:+.3f} CI{ci(1)} bias sim={np.mean(sim-f):+.2f} close={np.mean(c-f):+.2f} brier={brier:.4f} (0.25=no skill)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sched", type=Path, required=True)
    ap.add_argument("--proj-dir", type=Path, required=True)
    ap.add_argument("--season", type=int, default=2026)
    a = ap.parse_args()
    m = load(a.sched, a.proj_dir, a.season)
    if len(m) < 120:
        print(f"n={len(m)} < 120: coverage only, no result (prereg step 0)")
        return
    rng = np.random.default_rng(7)
    stats(m, "ALL", rng)
    stats(m[m.wk >= 4], "wk4+ (in-season ratings only)", rng)
    stats(m[m.wk <= 8], "wk1-8", rng)
    stats(m[m.wk >= 9], "wk9+", rng)
    dome = m.roof.isin(["dome", "closed"])
    stats(m[dome], "dome", rng)
    stats(m[~dome], "outdoor", rng)


if __name__ == "__main__":
    main()
