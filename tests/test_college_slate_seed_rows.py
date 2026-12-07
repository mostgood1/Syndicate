"""Model-only slate seed rows (lane college-rung-ladder-width, 2026-12-07): absent = off; on adds a full-game h2h, spreads
and totals row for every pregame-simmed game no book quotes and that has not started, priced as rungs (edge withheld)."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from syndicate.features.shared import college_game_projections as cgp
from syndicate.features.shared.team_aliases import chip_join_key

NOW = datetime(2026, 12, 7, 18, 0, tzinfo=timezone.utc)
MARGIN = {"0": 1, "10": 2, "20": 1}  # mean 10 -> seed line 10.5
TOTAL = {"130": 1, "141": 2, "150": 1}  # mean 140.5 -> seed line 140.5


def _entry(eid, home, away, start="2026-12-08T00:00:00Z", dist=True):
    d = {"segments": {"full": {"margin": MARGIN, "total": TOTAL}}} if dist else None
    return cgp.CollegeGameEntry(league="wncaab", slate_date="2026-12-07", event_id=eid,
                                home_key=chip_join_key("wncaab", home), away_key=chip_join_key("wncaab", away),
                                home_name=home, away_name=away, dist=d, sims=4, start_time_utc=start)


def _index(*entries):
    return cgp.CollegeGameProjectionIndex(league="wncaab", entries=list(entries))


def _book_row(home, away):
    return {"kind": "game", "sport": "wncaab", "league": "wncaab", "event_id": "ev1", "market": "h2h",
            "segment": "full_game", "line": None, "home_team": home, "away_team": away,
            "commence_time": "2026-12-08 00:00:00+00:00", "sides": ["home", "away"],
            "consensus": {"home": -150, "away": 130}, "books": ["b"] * 5, "books_quoting": 5}


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    for key in (cgp.SLATE_SEED_ENV, cgp.RUNG_ROWS_ENV, cgp.RUNG_SPAN_ENV, cgp.RUNG_DOG_SPAN_ENV, cgp.MARGIN_SCALE_ENV):
        monkeypatch.delenv(key, raising=False)


def test_absent_adds_nothing():
    grid: list = []
    coverage = cgp.attach_college_game_projections(grid, _index(_entry("1", "Houston Cougars", "Memphis Tigers")), now=NOW)
    assert grid == [] and coverage["slate_seed_rows"] == "off"


def test_on_seeds_an_unquoted_unstarted_game_with_edge_withheld(monkeypatch):
    monkeypatch.setenv(cgp.SLATE_SEED_ENV, "on")
    grid: list = []
    coverage = cgp.attach_college_game_projections(grid, _index(_entry("401", "Houston Cougars", "Memphis Tigers")), now=NOW)
    assert coverage["slate_seed_games"] == 1
    by = {r["market"]: r for r in grid}
    assert set(by) == {"h2h", "spreads", "totals"}
    assert by["spreads"]["line"] == 10.5 and by["totals"]["line"] == 140.5 and by["h2h"]["line"] is None
    for r in grid:
        assert r["event_id"] == "espn:401" and r["synthetic"] == cgp.SLATE_SEED_SOURCE and r["segment"] == "full"  # the venue joins accept "full" only
        assert r["books_quoting"] == 0 and r["consensus"] == {} and r["commence_time"] == "2026-12-08 00:00:00+00:00"
        p = r.get("projection")
        assert p is not None, r["market"]
        assert p.get("edge_vs_market_pct") is None
    for m in ("spreads", "totals"):
        assert by[m]["projection"]["edge_unavailable_reason"] == cgp.RUNG_EDGE_REASON
    assert by["h2h"]["projection"]["basis"].startswith("sim_margin_dist/full")  # priced by the sim, no book


def test_skips_on_board_started_and_refused_games(monkeypatch):
    monkeypatch.setenv(cgp.SLATE_SEED_ENV, "on")
    grid = [_book_row("Houston Cougars", "Memphis Tigers")]
    index = _index(_entry("1", "Houston Cougars", "Memphis Tigers"),
                   _entry("2", "Navy Midshipmen", "George Mason Patriots", start="2026-12-07T17:00:00Z"),
                   _entry("3", "UMBC Retrievers", "Coppin State Eagles", dist=False),
                   _entry("4", "UMass Minutewomen", "Holy Cross Crusaders", start=""))
    coverage = cgp.attach_college_game_projections(grid, index, now=NOW)
    assert coverage["slate_seed_games"] == 0 and len(grid) == 1
    assert coverage["slate_seed_skipped"] == {"on_board": 1, "started": 1, "sim_refused": 1, "no_start_time": 1}


def test_the_rung_ladder_builds_around_a_seed(monkeypatch):
    monkeypatch.setenv(cgp.SLATE_SEED_ENV, "on")
    monkeypatch.setenv(cgp.RUNG_ROWS_ENV, "on")
    monkeypatch.setenv(cgp.RUNG_SPAN_ENV, "3")
    monkeypatch.setenv(cgp.RUNG_DOG_SPAN_ENV, "0")
    grid: list = []
    cgp.attach_college_game_projections(grid, _index(_entry("401", "Houston Cougars", "Memphis Tigers")), now=NOW)
    rungs = sorted(r["line"] for r in grid if r.get("synthetic") == cgp.RUNG_SOURCE and r["market"] == "spreads_alt")
    assert rungs == [7.5, 8.5, 9.5, 11.5, 12.5, 13.5]
    assert all(r["event_id"] == "espn:401" for r in grid)
