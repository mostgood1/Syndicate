"""NCAAF Anytime TD on the layer-2 board: default off, as-of, reachable.

Reachability first (off != on), then the as-of guarantee: the game being
priced and every later week never feed its own probability.
"""
from __future__ import annotations

import pytest

from syndicate.features.ncaaf import prop_model, prop_projections as pp


def _log(name, week, td, season="2026"):
    return {"season": season, "week": str(week), "player_name": name, "anytime_td": str(td)}


def _rows():
    rows = []
    for w in range(1, 17):  # a scorer who scores every game through week 16
        rows.append(_log("Hot Back", w, 1))
    for w in range(1, 17):
        rows.append(_log("Cold Back", w, 0))
    for p in ("A", "B", "C"):  # a league rate that is not zero
        for w in range(1, 17):
            rows.append(_log(f"Filler {p}", w, 1 if w % 4 == 0 else 0))
    return rows


@pytest.fixture(autouse=True)
def _fixture(monkeypatch):
    monkeypatch.setattr(prop_model, "_read_rows", _rows)
    for fn in (prop_model._rates, prop_model.resolve_history_season, prop_model.available_seasons):
        fn.cache_clear()
    monkeypatch.setattr(pp, "week_for_kickoff", lambda season, kickoff, **kw: (9, "test"))
    yield
    for fn in (prop_model._rates, prop_model.resolve_history_season, prop_model.available_seasons):
        fn.cache_clear()


def _row(name="Hot Back"):
    return {
        "sport": "ncaaf", "kind": "prop", "market": "Anytime TD", "player_name": name, "line": None,
        "home_team": "Washington Huskies", "away_team": "Arizona State Sun Devils",
        "commence_time": "2026-10-24T23:30:00Z", "sides": ["yes"],
        "best": {"yes": {"price": 150}}, "consensus": {"yes": 140},
    }


def test_default_off_prices_nothing(monkeypatch):
    monkeypatch.delenv(pp.ANYTIME_TD_ENV, raising=False)
    grid = [_row()]
    cov = pp.attach_ncaaf_prop_projections(grid)
    assert "projection" not in grid[0]
    assert cov["unsupported_market_rows"] == 1


def test_on_differs_from_off_and_is_as_of_the_game_week(monkeypatch):
    monkeypatch.setenv(pp.ANYTIME_TD_ENV, "1")
    grid = [_row()]
    cov = pp.attach_ncaaf_prop_projections(grid)
    proj = grid[0]["projection"]
    assert cov["atd_rows_with_projection"] == 1 and cov["rows_with_projection"] == 1
    assert proj["as_of_week"] == 9 and proj["game_week"] == 9
    # Only weeks 1..8 count: 8 games, 8 TDs.
    assert proj["sample_games"] == 8 and proj["prior_tds"] == 8.0
    assert proj["model_prob_over"] == pytest.approx(proj["projected"], abs=1e-4)


def test_no_history_is_counted_not_defaulted(monkeypatch):
    monkeypatch.setenv(pp.ANYTIME_TD_ENV, "1")
    grid = [_row("Nobody Known")]
    cov = pp.attach_ncaaf_prop_projections(grid)
    assert "projection" not in grid[0]
    assert cov["atd_no_history_rows"] == 1


def test_as_of_week_excludes_the_priced_week_and_later():
    early = prop_model.anytime_td_probability("Hot Back", 2026, as_of_week=4)
    late = prop_model.anytime_td_probability("Hot Back", 2026, as_of_week=12)
    assert early["prior_games"] == 3 and late["prior_games"] == 11
    unbounded = prop_model.anytime_td_probability("Hot Back", 2026)
    assert unbounded["prior_games"] == 16 and unbounded["as_of_week"] is None
