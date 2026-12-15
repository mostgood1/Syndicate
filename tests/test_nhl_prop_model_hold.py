"""NHL sibling of the NFL prop model hold (lane board-memory-owner, 2026-12-11)."""

from __future__ import annotations

from syndicate.features.shared import board_enrichment as be

ENV = be.NHL_PROP_MODEL_HOLD_ENV


def _row(market, *, sport="nhl", state=None):
    return {"sport": sport, "market": market, "game": {"state": state} if state else None,
            "projection": {"projected": 2.6, "model_prob_over": 0.57, "edge_vs_market_pct": 4.0}}


def test_off_by_default(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    assert be._nhl_prop_model_hold_markets() == frozenset()


def test_graded_holds_sog_and_assists_only(monkeypatch):
    monkeypatch.setenv(ENV, "graded")
    # Grid rows carry codes; Polymarket rows carry OddsAPI keys. POINTS stays live until its 12-31 grade.
    grid = [_row(m) for m in ("SOG", "ASSISTS", "player_assists", "POINTS", "player_points", "GOALS", "SAVES")]
    out = be._hold_nhl_prop_model_cells(grid)
    assert out["nhl_prop_model_hold_rows"] == 3
    assert [r["projection"]["model_prob_over"] for r in grid] == [None, None, None, 0.57, 0.57, 0.57, 0.57]
    assert grid[0]["projection"]["sim_model_prob_over"] == 0.57


def test_nfl_key_does_not_touch_nhl_and_vice_versa(monkeypatch):
    monkeypatch.setenv(be.NFL_PROP_MODEL_HOLD_ENV, "graded")
    monkeypatch.delenv(ENV, raising=False)
    monkeypatch.setattr(be, "_attach_projections_by_sport", lambda grid, **kw: {})
    nhl = [_row("SOG")]
    be.attach_projections(nhl, sport="nhl", selected_date="2026-12-11")
    assert nhl[0]["projection"]["model_prob_over"] == 0.57
    monkeypatch.setenv(ENV, "graded")
    nhl = [_row("SOG"), _row("ASSISTS", state="live")]
    cov = be.attach_projections(nhl, sport="nhl", selected_date="2026-12-11")
    assert nhl[0]["projection"]["model_prob_over"] is None
    assert nhl[1]["projection"]["model_prob_over"] == 0.57 or nhl[1]["projection"].get("sim_model_prob_over") == 0.57
    assert cov["nhl_prop_model_hold_rows"] == 1


def test_explicit_list_accepts_codes_or_keys(monkeypatch):
    monkeypatch.setenv(ENV, "player_goals,POINTS")
    assert be._nhl_prop_model_hold_markets() == frozenset({"GOALS", "POINTS"})


def test_recorder_keeps_writing_mp_on_held_sog_and_assists(monkeypatch):
    from syndicate.features.shared import opportunity_population_ledger as ledger

    monkeypatch.setenv(ENV, "graded")
    grid = [dict(_row("SOG"), side="over"), dict(_row("player_assists"), side="over")]
    be._hold_nhl_prop_model_cells(grid)
    assert [r["projection"]["model_prob_over"] for r in grid] == [None, None]
    assert [ledger._raw_model_probability(r) for r in grid] == [0.57, 0.57]
