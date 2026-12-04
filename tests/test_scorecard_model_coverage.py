"""A report cell's skill verdict is held at parity when its model-graded games are a small, selected share.

Evaluation owner, 2026-12-04: ncaaf|h2h|full|pregame graded `me` on 40 of 275 games because the grader keeps the
EARLIEST sighting and most earliest sightings predate the sim (`REPORT_MIN_MODEL_COVERAGE`).
"""
from __future__ import annotations

from syndicate.features.shared import model_scorecard as msc
from tests.test_model_scorecard import FAST, _games_from, _graded_rows, bs

CELL = "mlb|totals|full|pregame"


def _rows_with_unmodelled(extra_per_date: int):
    rows = _graded_rows(planted=3.0, dates=8, games_per_date=30)
    for d in range(8):
        for g in range(extra_per_date):  # graded games the model never priced: market-only rows
            rows.append({"date": f"2026-09-{d + 1:02d}", "sport": "mlb", "game": f"mlb|unmodelled-{d}-{g}",
                         "buckets": [CELL], "y": 1.0, "p_market": 0.5, "p_model": None, "model_edge_pct": None,
                         "pnl": None})
    return [dict(r, buckets=["|".join(r["buckets"][0].split("|")[:4])]) for r in rows]


def _cell(rows, min_model_coverage):
    got = msc.evaluate_ids(_games_from(rows), bs=bs, select=msc.is_cell, min_games=20, min_dates=5,
                           resamples=FAST["resamples"], seed=FAST["seed"], q=FAST["q"],
                           min_model_coverage=min_model_coverage)
    return next(r for r in got if r["bucket_id"] == CELL)


def test_the_planted_cell_is_a_skill_verdict_without_the_guard():
    cell = _cell(_rows_with_unmodelled(0), None)
    assert cell["verdict"] == msc.mbs.VERDICT_SKILL_POCKET
    assert cell["model_coverage"] == 1.0 and not cell["coverage_limited"]


def test_full_coverage_keeps_the_verdict_with_the_guard_on():
    assert _cell(_rows_with_unmodelled(0), 0.5)["verdict"] == msc.mbs.VERDICT_SKILL_POCKET


def test_a_selected_subset_is_held_at_parity_and_says_so():
    rows = _rows_with_unmodelled(200)
    off, on = _cell(rows, None), _cell(rows, 0.5)
    assert off["verdict"] == msc.mbs.VERDICT_SKILL_POCKET, "reachability: off != on"
    assert on["model_coverage"] < 0.5 and on["coverage_limited"]
    assert on["verdict"] == msc.mbs.VERDICT_PARITY
    assert on["verdict_uncapped"] == msc.mbs.VERDICT_SKILL_POCKET
    assert on["brier_diff"] == off["brier_diff"], "the reading itself is unchanged"
    row = msc.cell_row(on)
    assert row["coverage_limited"] is True and row["verdict"] == "parity" and row["verdict_uncapped"] == "beats_market"
    assert row["graded_games"] == on["graded_games"]
