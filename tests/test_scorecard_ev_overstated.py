"""Price cells carry an additive realised-minus-predicted EV test (`ev_overstated`); the price verdict is unchanged."""
from __future__ import annotations

import random

from syndicate.features.shared import model_scorecard as msc

bs = msc.load_bucket_search()
CELL = "nfl|totals|full|live"


def _games(claimed_ev: float, roi: float, n_dates=10, per_date=8, seed=3):
    rng = random.Random(seed)
    out = []
    for d in range(n_dates):
        for _ in range(per_date):
            rows = 6
            pnl = sum(roi + rng.uniform(-0.3, 0.3) for _ in range(rows))
            out.append({"date": f"2026-11-{d + 1:02d}", "px": {CELL: [rows, pnl, claimed_ev * rows, 40]}})
    return out


def _cell(games):
    got = msc.evaluate_price(games, bs=bs, select=msc.is_cell, min_games=15, min_dates=3, resamples=400, seed=7, q=0.10)
    return next(r for r in got if r["id"] == CELL)


def test_a_cell_realising_far_under_its_claimed_ev_is_flagged_overstated():
    r = _cell(_games(claimed_ev=0.14, roi=-0.11))
    assert r["ev_gap"] < -0.2 and r["ev_gap_ci95"][1] < 0
    assert r["ev_overstated"] is True
    row = msc.price_row(r)
    assert row["ev_overstated"] is True and row["verdict"] == r["verdict"]


def test_a_cell_realising_its_claimed_ev_is_not_flagged():
    r = _cell(_games(claimed_ev=0.05, roi=0.05))
    assert r["ev_overstated"] is False
    assert msc.price_row(r)["ev_overstated"] is False
