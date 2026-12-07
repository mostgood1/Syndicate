"""Model-only college rung rows (lane college-rung-rows): absent = off; on adds spreads_alt / totals_alt full-game
rows at every half-point line within the span of the main line, priced by the anchored sim, edge withheld."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from syndicate.features.shared import college_game_projections as cgp
from syndicate.features.shared.team_aliases import chip_join_key

HOME, AWAY = "Tennessee Volunteers", "Wofford Terriers"
NOW = datetime(2026, 11, 3, 18, 0, tzinfo=timezone.utc)
MARGIN = {"0": 1, "10": 2, "20": 1}  # mean 10
TOTAL = {"130": 1, "140": 2, "150": 1}  # mean 140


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
    return [_row("spreads", 4.5, 9, ("home", "away")), _row("spreads", 5.5, 2, ("home", "away")),
            _row("totals", 145.5, 9, ("over", "under")), _row("h2h", None, 9, ("home", "away"))]


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    for key in (cgp.RUNG_ROWS_ENV, cgp.RUNG_SPAN_ENV, cgp.RUNG_DOG_SPAN_ENV, cgp.MARGIN_SCALE_ENV):
        monkeypatch.delenv(key, raising=False)


def test_absent_adds_nothing():
    grid = _grid()
    coverage = cgp.attach_college_game_projections(grid, _index(), now=NOW)
    assert len(grid) == 4 and coverage["rung_rows"] == "off"


def test_on_adds_a_half_point_ladder_around_the_main_line(monkeypatch):
    monkeypatch.setenv(cgp.RUNG_ROWS_ENV, "on")
    monkeypatch.setenv(cgp.RUNG_SPAN_ENV, "3")
    monkeypatch.setenv(cgp.RUNG_DOG_SPAN_ENV, "0")
    grid = _grid()
    coverage = cgp.attach_college_game_projections(grid, _index(), now=NOW)
    rungs = [r for r in grid if r.get("synthetic") == cgp.RUNG_SOURCE]
    spread_lines = sorted(r["line"] for r in rungs if r["market"] == "spreads_alt")
    total_lines = sorted(r["line"] for r in rungs if r["market"] == "totals_alt")
    # Main spread = the 9-book row at 4.5 (not the 2-book 5.5); 5.5 already exists, so it is skipped.
    assert spread_lines == [1.5, 2.5, 3.5, 6.5, 7.5]
    assert total_lines == [142.5, 143.5, 144.5, 146.5, 147.5, 148.5]
    assert coverage["rung_rows_added"] == {"spreads_alt": 5, "totals_alt": 6}
    for r in rungs:
        assert r["event_id"] == "ev1" and r["segment"] == "full_game" and r["books_quoting"] == 0 and r["consensus"] == {}
        p = r["projection"]
        assert p["edge_vs_market_pct"] is None and p["edge_unavailable_reason"] == cgp.RUNG_EDGE_REASON
        assert p["basis"].endswith("/anchored_to_main_line")


def test_rung_prices_come_from_the_sim_centred_on_the_main_line(monkeypatch):
    monkeypatch.setenv(cgp.RUNG_ROWS_ENV, "on")
    monkeypatch.setenv(cgp.RUNG_SPAN_ENV, "6")
    grid = _grid()
    cgp.attach_college_game_projections(grid, _index(), now=NOW)
    by = {(r["market"], r["line"]): r["projection"] for r in grid if r.get("synthetic")}
    # Margin centred on 4.5: values -5.5, 4.5 (x2), 14.5. P(home margin > 1.5) = 3/4; P(> 7.5) = 1/4.
    assert by[("spreads_alt", 1.5)]["model_prob_over"] == pytest.approx(0.75)
    assert by[("spreads_alt", 7.5)]["model_prob_over"] == pytest.approx(0.25)
    # Total centred on 145.5: values 135.5, 145.5 (x2), 155.5. P(total > 142.5) = 3/4.
    assert by[("totals_alt", 142.5)]["model_prob_over"] == pytest.approx(0.75)
    # The margin scale applies to the ladder: 0.5 -> values -0.5, 4.5 (x2), 9.5. P(> 1.5) = 3/4, P(> 7.5) = 1/4 still,
    # but P(> 9.5 - ) shrinks: compare a rung beyond the compressed tail.
    monkeypatch.setenv(cgp.MARGIN_SCALE_ENV, "0.5")
    grid2 = _grid()
    cgp.attach_college_game_projections(grid2, _index(), now=NOW)
    by2 = {(r["market"], r["line"]): r["projection"] for r in grid2 if r.get("synthetic")}
    assert by[("spreads_alt", 10.5)]["model_prob_over"] == pytest.approx(0.25)
    assert by2[("spreads_alt", 10.5)].get("model_prob_over") is None  # every draw below: no certainty published


def test_started_games_get_no_ladder(monkeypatch):
    monkeypatch.setenv(cgp.RUNG_ROWS_ENV, "on")
    grid = _grid()
    after = datetime(2026, 11, 4, 1, 0, tzinfo=timezone.utc)
    coverage = cgp.attach_college_game_projections(grid, _index(), now=after)
    assert len(grid) == 4 and coverage["rung_markets_skipped_started"] == 2


def test_spread_ladder_reaches_the_underdogs_rungs_and_the_tails(monkeypatch):
    # Lane college-rung-ladder-width: Kalshi lists both clubs' "wins by over N" and tails ~25 past the main line.
    monkeypatch.setenv(cgp.RUNG_ROWS_ENV, "on")
    grid = _grid()
    cgp.attach_college_game_projections(grid, _index(), now=NOW)
    spreads = sorted(r["line"] for r in grid if r.get("synthetic") and r["market"] == "spreads_alt")
    totals = sorted(r["line"] for r in grid if r.get("synthetic") and r["market"] == "totals_alt")
    assert spreads[0] == -21.5 and spreads[-1] == 30.5      # main 4.5: 4.5 - 26 and 4.5 + 26 (default span 26)
    assert totals[0] == 119.5 and totals[-1] == 171.5       # main 145.5 +- 26
    monkeypatch.setenv(cgp.RUNG_SPAN_ENV, "3")
    grid = _grid()
    cgp.attach_college_game_projections(grid, _index(), now=NOW)
    spreads = sorted(r["line"] for r in grid if r.get("synthetic") and r["market"] == "spreads_alt")
    assert spreads[0] == -11.5 and spreads[-1] == 11.5      # the dog span (12) reaches past a narrow ladder both ways
    assert 5.5 not in spreads                               # a line the board already carries is never duplicated


@pytest.mark.parametrize("raw, want", [(None, 12.0), ("", 12.0), ("0", 0.0), ("30", 30.0), ("31", 12.0), ("x", 12.0)])
def test_dog_span_reads_only_a_sane_value(monkeypatch, raw, want):
    if raw is not None:
        monkeypatch.setenv(cgp.RUNG_DOG_SPAN_ENV, raw)
    assert cgp.rung_dog_span() == want
