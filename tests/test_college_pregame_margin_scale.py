"""Pregame college margin width (lane college-pregame-margin-width): absent = today; a scale compresses the full-game
margin histogram about its mean for spreads and moneylines only."""
from __future__ import annotations

import pytest

from syndicate.features.shared import college_game_projections as cgp
from syndicate.features.shared.team_aliases import chip_join_key

HOME, AWAY = "Tennessee Volunteers", "Wofford Terriers"
MARGIN = {"-10": 1, "0": 1, "4": 2, "10": 3, "20": 2, "32": 1}  # mean 10
TOTAL = {"140": 1, "150": 1}


def _index():
    dist = {"segments": {"full": {"margin": MARGIN, "total": TOTAL}, "h1": {"margin": MARGIN, "total": TOTAL}}}
    return cgp.CollegeGameProjectionIndex(league="ncaab", entries=[cgp.CollegeGameEntry(
        league="ncaab", slate_date="2026-11-03", event_id="1", home_key=chip_join_key("ncaab", HOME),
        away_key=chip_join_key("ncaab", AWAY), home_name=HOME, away_name=AWAY, dist=dist, sims=10)])


def _row(market, line=None, segment="full_game", sides=("home", "away")):
    return {"kind": "game", "sport": "ncaab", "market": market, "segment": segment, "line": line, "home_team": HOME,
            "away_team": AWAY, "commence_time": "2026-11-04 00:00:00+00:00", "sides": list(sides),
            "consensus": dict(zip(sides, (-110, -110)))}


def _grid():
    return [_row("spreads", 6.5), _row("h2h"), _row("totals", 145.5, sides=("over", "under")),
            _row("spreads", 6.5, segment="h1")]


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv(cgp.MARGIN_SCALE_ENV, raising=False)


def _attach():
    grid = _grid()
    cgp.attach_college_game_projections(grid, _index())
    return [row["projection"] for row in grid]


def test_absent_is_today():
    assert all("margin_scale" not in p for p in _attach())


@pytest.mark.parametrize("raw", ["", "abc", "0", "0.2", "2.0"])
def test_unreadable_or_out_of_range_is_one(monkeypatch, raw):
    monkeypatch.setenv(cgp.MARGIN_SCALE_ENV, raw)
    assert cgp.pregame_margin_scale() == 1.0


def test_scale_tightens_full_game_margin_only(monkeypatch):
    off = _attach()
    monkeypatch.setenv(cgp.MARGIN_SCALE_ENV, "0.5")
    on = _attach()
    # Reachability: on != off for the full-game spread, and the long-shot side loses probability.
    assert on[0]["p_model_raw"] != off[0]["p_model_raw"]
    assert (off[0]["p_model_raw"], on[0]["p_model_raw"]) == (0.6, 0.8)  # 4 -> 7 crosses the line
    assert on[0]["margin_scale"] == 0.5 and on[1]["margin_scale"] == 0.5
    assert on[0]["projected"] == off[0]["projected"] == 10.0  # the mean is kept
    # Totals and halves untouched.
    assert "margin_scale" not in on[2] and on[2] == off[2]
    assert "margin_scale" not in on[3] and on[3] == off[3]


def test_scaled_histogram_is_exact():
    scaled = cgp._scaled_margin(MARGIN, 0.5)
    assert scaled == {"0.0000": 1.0, "5.0000": 1.0, "7.0000": 2.0, "10.0000": 3.0, "15.0000": 2.0, "21.0000": 1.0}
