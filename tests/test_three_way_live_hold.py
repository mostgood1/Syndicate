"""Soccer h2h must not re-price the pregame vector after the live-edge policy cleared the edge."""
import pytest

from syndicate.features.shared import layer2_board as L

ENV = "SYNDICATE_THREE_WAY_LIVE_EDGE_HOLD"
LIVE = "game is live: a pregame projection cannot be priced against a live market"


def _row(live_aware=False, reason=LIVE):
    return {"sport": "soccer", "game": {"state": "live"}, "projection": {
        "edge_vs_market_pct": None, "edge_unavailable_reason": reason, "model_prob_over": 0.4525,
        "draw_probability": 0.27, "away_probability": 0.2775, "sims_run": 400, "live_aware": live_aware}}


def test_off_is_unchanged(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    assert L._model_edge_for(_row(), "home", 0.376, {}) == pytest.approx(7.697)


def test_on_refuses_in_play_pregame_vector(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    for side in ("home", "draw", "away"):
        ref = {}
        assert L._model_edge_for(_row(), side, 0.376, ref) is None
        assert ref


def test_on_leaves_live_aware_pregame_and_other_reasons(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    assert L._model_edge_for(_row(live_aware=True), "home", 0.376, {}) == pytest.approx(7.697)
    assert L._model_edge_for(_row(reason=""), "home", 0.376, {}) == pytest.approx(7.697)
