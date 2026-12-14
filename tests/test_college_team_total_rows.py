"""College team-total rows (lane college-team-total-rows): absent = off; on adds per-club team_totals rows around the
main lines split per team, sd from the pregame sim, edge withheld."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from syndicate.features.shared import college_game_projections as cgp
from syndicate.features.shared.team_aliases import chip_join_key

HOME, AWAY = "Tennessee Volunteers", "Wofford Terriers"
NOW = datetime(2026, 11, 3, 18, 0, tzinfo=timezone.utc)
# var(margin) = 50 (values 0, 10, 20 weighted 1/2/1), var(total) = 50 -> team sd sqrt(100/4) = 5
MARGIN = {"0": 1, "10": 2, "20": 1}
TOTAL = {"130": 1, "140": 2, "150": 1}


def _index():
    dist = {"segments": {"full": {"margin": MARGIN, "total": TOTAL}}}
    return cgp.CollegeGameProjectionIndex(league="ncaab", entries=[cgp.CollegeGameEntry(
        league="ncaab", slate_date="2026-11-03", event_id="1", home_key=chip_join_key("ncaab", HOME),
        away_key=chip_join_key("ncaab", AWAY), home_name=HOME, away_name=AWAY, dist=dist, sims=4)])


def _row(market, line, books, sides):
    return {"kind": "game", "sport": "ncaab", "league": "ncaab", "event_id": "ev1", "market": market, "segment": "full_game",
            "line": line, "home_team": HOME, "away_team": AWAY, "commence_time": "2026-11-04 00:00:00+00:00",
            "sides": list(sides), "consensus": dict(zip(sides, (-110, -110))), "books": ["b"] * books,
            "books_quoting": books}


def _grid():
    return [_row("spreads", 10.5, 9, ("home", "away")), _row("spreads", 4.5, 2, ("home", "away")),
            _row("totals", 145.5, 9, ("over", "under")), _row("h2h", None, 9, ("home", "away"))]


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    for key in (cgp.TEAM_TOTAL_ROWS_ENV, cgp.TEAM_TOTAL_SPAN_ENV, cgp.RUNG_ROWS_ENV, cgp.SLATE_SEED_ENV, cgp.MARGIN_SCALE_ENV):
        monkeypatch.delenv(key, raising=False)


def test_absent_adds_nothing():
    grid = _grid()
    coverage = cgp.attach_college_game_projections(grid, _index(), now=NOW)
    assert len(grid) == 4 and coverage["team_total_rows"] == "off"


def test_on_adds_a_ladder_per_club_around_the_split_main_lines(monkeypatch):
    monkeypatch.setenv(cgp.TEAM_TOTAL_ROWS_ENV, "on")
    monkeypatch.setenv(cgp.TEAM_TOTAL_SPAN_ENV, "30")
    grid = _grid()
    coverage = cgp.attach_college_game_projections(grid, _index(), now=NOW)
    tt = [r for r in grid if r.get("market") == "team_totals"]
    by_team = {t: sorted(r["line"] for r in tt if r["team"] == t) for t in (HOME, AWAY)}
    # Main lines: total 145.5, spread 10.5 (the 9-book row) -> home 78.0, away 67.5; sd 5; P(over) kept in [0.02, 0.98].
    assert by_team[HOME][0] == 68.5 and by_team[HOME][-1] == 87.5
    assert by_team[AWAY][0] == 57.5 and by_team[AWAY][-1] == 77.5
    assert coverage["team_total_games"] == 1 and coverage["team_total_rows_added"] == len(tt)
    row = next(r for r in tt if r["team"] == HOME and r["line"] == 78.5)
    p = row["projection"]
    assert p["team_mean"] == 78.0 and p["team_sd"] == 5.0
    assert p["model_prob_over"] == pytest.approx(0.4602, abs=1e-4)   # 1 - Phi(0.1)
    assert p["edge_vs_market_pct"] is None and p["edge_unavailable_reason"] == cgp.TEAM_TOTAL_EDGE_REASON
    assert row["segment"] == "full" and row["sides"] == ["over", "under"] and row["best"] == {"over": {}, "under": {}}
    assert row["books_quoting"] == 0 and row["event_id"] == "ev1" and row["synthetic"] == cgp.TEAM_TOTAL_SOURCE
    assert all(0.02 <= r["projection"]["model_prob_over"] <= 0.98 for r in tt)


def test_started_or_unmatched_games_get_none(monkeypatch):
    monkeypatch.setenv(cgp.TEAM_TOTAL_ROWS_ENV, "on")
    grid = _grid()
    after = datetime(2026, 11, 4, 1, 0, tzinfo=timezone.utc)
    coverage = cgp.attach_college_game_projections(grid, _index(), now=after)
    assert len(grid) == 4 and coverage["team_total_skipped"] == {"started": 1}
    grid = _grid()
    coverage = cgp.attach_college_game_projections(grid, cgp.CollegeGameProjectionIndex(league="ncaab"), now=NOW)
    assert len(grid) == 4 and coverage["team_total_skipped"] == {"no_sim_spread": 1}


def test_seeded_games_get_team_totals_too(monkeypatch):
    monkeypatch.setenv(cgp.TEAM_TOTAL_ROWS_ENV, "on")
    monkeypatch.setenv(cgp.SLATE_SEED_ENV, "on")
    index = _index()
    index.entries[0].start_time_utc = "2026-11-04T00:00:00Z"
    grid: list = []
    coverage = cgp.attach_college_game_projections(grid, index, now=NOW)
    tt = [r for r in grid if r.get("market") == "team_totals"]
    assert coverage["team_total_games"] == 1 and tt and all(r["event_id"] == "espn:1" for r in tt)


def test_default_span_keeps_six_points_either_side(monkeypatch):
    monkeypatch.setenv(cgp.TEAM_TOTAL_ROWS_ENV, "on")
    grid = _grid()
    cgp.attach_college_game_projections(grid, _index(), now=NOW)
    home = sorted(r["line"] for r in grid if r.get("market") == "team_totals" and r["team"] == HOME)
    away = sorted(r["line"] for r in grid if r.get("market") == "team_totals" and r["team"] == AWAY)
    assert home == [x + 0.5 for x in range(72, 84)]   # mean 78: 72.5..83.5
    assert away[0] == 61.5 and away[-1] == 73.5      # mean 67.5: 61.5..73.5


@pytest.mark.parametrize("raw, want", [(None, 6.0), ("", 6.0), ("1", 1.0), ("30", 30.0), ("0", 6.0), ("31", 6.0), ("x", 6.0)])
def test_span_reads_only_a_sane_value(monkeypatch, raw, want):
    if raw is not None:
        monkeypatch.setenv(cgp.TEAM_TOTAL_SPAN_ENV, raw)
    assert cgp.team_total_span() == want
