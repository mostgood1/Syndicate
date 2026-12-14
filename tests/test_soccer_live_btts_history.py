"""The live BTTS arm of the soccer projection history (record only, switch absent = off)."""

from __future__ import annotations

from syndicate.features.soccer.features import live_projection_history as lph

GAME = {"score_home": 1, "score_away": 0, "half": 2,
        "projection": {"both_teams_scored_probability": 0.41, "simulations": 400, "projected_total_corners": 9.5}}


def test_off_rows_are_unchanged(monkeypatch):
    monkeypatch.delenv(lph.LIVE_BTTS_HISTORY_ENV, raising=False)
    row = lph.history_row(GAME, "2026-12-08T20:00:00Z")
    assert "both_teams_scored_probability" not in row and "simulations" not in row
    assert row["projected_total_corners"] == 9.5


def test_on_records_the_live_btts_number(monkeypatch):
    monkeypatch.setenv(lph.LIVE_BTTS_HISTORY_ENV, "on")
    row = lph.history_row(GAME, "2026-12-08T20:00:00Z")
    assert row["both_teams_scored_probability"] == 0.41
    assert row["simulations"] == 400
    # Reachable through the merge the poller calls.
    merged = lph.merge_history(None, {"m1": GAME}, "2026-12-08T20:00:00Z")
    assert merged["m1"][-1]["both_teams_scored_probability"] == 0.41


def test_malformed_switch_is_off():
    assert lph.live_btts_history_on({lph.LIVE_BTTS_HISTORY_ENV: "maybe"}) is False
    assert lph.live_btts_history_on({}) is False
