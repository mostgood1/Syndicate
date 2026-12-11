"""Per-cell hold on the NFL pregame prop model (lane board-memory-owner, 2026-12-11)."""

from __future__ import annotations

from syndicate.features.shared import board_enrichment as be

ENV = be.NFL_PROP_MODEL_HOLD_ENV


def _row(market="Receiving Yards", *, sport="nfl", state=None):
    return {
        "sport": sport,
        "market": market,
        "game": {"state": state} if state else None,
        "projection": {"projected": 54.2, "model_prob_over": 0.58, "edge_vs_market_pct": 6.1},
    }


def test_off_by_default(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    assert be._nfl_prop_model_hold_markets() == frozenset()


def test_graded_holds_the_four_graded_pregame_cells(monkeypatch):
    monkeypatch.setenv(ENV, "graded")
    # The grid's own DISPLAY labels (measured on book_grid_2026-12-13) and OddsAPI keys both match.
    grid = [_row(m) for m in ("Receiving Yards", "Rushing Yards", "Passing Yards", "Receptions",
                              "player_reception_yds", "player_receptions_alternate")]
    out = be._hold_nfl_prop_model_cells(grid)
    assert out["nfl_prop_model_hold_rows"] == 6
    for row in grid:
        p = row["projection"]
        assert p["model_prob_over"] is None and p["edge_vs_market_pct"] is None
        assert p["sim_model_prob_over"] == 0.58 and p["projected"] == 54.2
        assert p["model_cell_held"] is True and "graded below" in p["edge_unavailable_reason"]


def test_other_cells_sports_and_live_rows_untouched(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    grid = [_row("Anytime TD"), _row("Rushing Attempts"), _row("player_rush_attempts"), _row(sport="ncaaf"),
            _row(state="live")]
    out = be._hold_nfl_prop_model_cells(grid)
    assert out["nfl_prop_model_hold_rows"] == 0
    assert all(r["projection"]["model_prob_over"] == 0.58 for r in grid)


def test_explicit_market_list(monkeypatch):
    monkeypatch.setenv(ENV, "player_rush_attempts")
    grid = [_row("Rushing Attempts"), _row("Receiving Yards")]
    be._hold_nfl_prop_model_cells(grid)
    assert grid[0]["projection"]["model_prob_over"] is None
    assert grid[1]["projection"]["model_prob_over"] == 0.58


def test_reachability_through_attach_projections_wrapper(monkeypatch):
    calls = []
    monkeypatch.setattr(be, "_attach_projections_by_sport", lambda grid, **kw: calls.append(1) or {})
    monkeypatch.delenv(ENV, raising=False)
    off = [_row()]
    be.attach_projections(off, sport="nfl", selected_date="2026-12-13")
    monkeypatch.setenv(ENV, "graded")
    on = [_row()]
    cov = be.attach_projections(on, sport="nfl", selected_date="2026-12-13")
    assert off[0]["projection"]["model_prob_over"] == 0.58
    assert on[0]["projection"]["model_prob_over"] is None
    assert cov["nfl_prop_model_hold_rows"] == 1


def test_recorder_keeps_writing_the_model_number_on_held_rows(monkeypatch):
    """The hold is display/stake only: the population recorder's `mp` still reads the model (post-load grades)."""
    from syndicate.features.shared import opportunity_population_ledger as ledger

    monkeypatch.setenv(ENV, "graded")
    grid = [dict(_row(), side="over")]
    be._hold_nfl_prop_model_cells(grid)
    assert grid[0]["projection"]["model_prob_over"] is None
    assert ledger._raw_model_probability(grid[0]) == 0.58
    unheld = dict(_row(), side="over")
    unheld["projection"]["model_prob_over"] = None  # a genuinely missing number stays missing
    assert ledger._raw_model_probability(unheld) is None
