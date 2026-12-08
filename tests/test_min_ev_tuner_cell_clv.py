"""The whole-cell CLV rule in min_ev_tuner (lane syndicate-decision-engine, 2026-12-06).

Reachability first: with `SYNDICATE_MIN_EV_TUNER_CELL_CLV` unset (the default) the rule computes
nothing and changes no cut; `shadow` records verdicts and changes no cut; `apply` cuts a `loses`
cell at the ceiling. The same rows and state go through each arm, so off != on is measured.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest

from syndicate.features.shared import min_ev_tuner as T

NOW = datetime(2026, 10, 20, 13, 0, tzinfo=timezone.utc)
CELL = "kalshi|ncaaf|totals|regular"


def _order(i: int, *, clv: float, won: bool = False):
    return {
        "idempotency_key": f"k{i}",
        "event_id": f"e{i}",
        "venue": "paper:kalshi",
        "mode": "paper",
        "sport": "ncaaf",
        "market": "totals",
        "selected_date": "2026-10-10",
        "status": "filled",
        "outcome": "won" if won else "lost",
        "pnl_dollars": 9.0 if won else -10.0,
        "fill_stake_dollars": 10.0,
        "fees_dollars": 0.0,
        # EV spread over 2..9, so the marginal band holds few rows and the band rule stays `hold`:
        # the whole-cell rule is what is being measured.
        "ev_pct": 2.0 + (i % 8),
        "graded_at": f"2026-10-10T23:{i % 60:02d}:00Z",
        "closing_mark": {"clv_pct": clv, "close_book_scope": "same_book"},
    }


def _cell(n: int, clv: float, spread: float = 0.5):
    return [_order(i, clv=clv - (i % 3) * spread, won=(i % 2 == 0)) for i in range(n)]


@pytest.fixture
def env(monkeypatch):
    store: dict = {}
    monkeypatch.setattr(T, "load_state", lambda: dict(store.get("s") or {}))
    monkeypatch.setattr(T, "_save_state", lambda state: store.__setitem__("s", dict(state)))
    monkeypatch.setattr(T, "_LAST_RUN_DATE_IN_PROCESS", {})
    for key in [k for k in os.environ if k.startswith("SYNDICATE_MIN_EV_TUNER")]:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("SYNDICATE_PORTFOLIO_MIN_EV_PCT", raising=False)
    import syndicate.features.shared.portfolio_settings as ps

    monkeypatch.setattr(ps, "_read_stored", lambda: ({}, None))
    return store


def _run(orders):
    return T.run_nightly(orders_loader=lambda: orders, now=NOW, force=True)


def test_absent_or_unknown_mode_is_off(monkeypatch):
    monkeypatch.delenv("SYNDICATE_MIN_EV_TUNER_CELL_CLV", raising=False)
    assert T.cell_clv_mode() == T.MODE_OFF
    monkeypatch.setenv("SYNDICATE_MIN_EV_TUNER_CELL_CLV", "yes")
    assert T.cell_clv_mode() == T.MODE_OFF


def test_off_records_nothing(env):
    state = _run(_cell(60, -2.0))["state"]
    assert "cell_clv" not in state["cells"][CELL]
    assert state["cell_clv_mode"] == "off" and state["cell_clv_verdicts"] == {}


def test_shadow_records_a_losing_verdict_and_changes_no_cut(env, monkeypatch):
    monkeypatch.setenv("SYNDICATE_MIN_EV_TUNER_CELL_CLV", "shadow")
    state = _run(_cell(60, -2.0))["state"]
    verdict = state["cells"][CELL]["cell_clv"]
    assert verdict["verdict"] == T.CELL_CLV_LOSES and verdict["cut_pct"] == 6.0
    assert state["cell_clv_verdicts"] == {"loses": 1}
    row = {"venue": "kalshi", "sport": "ncaaf", "market": "totals"}
    assert T.effective_min_ev_pct(row, base_min_ev_pct=0.0, selected_date="2026-10-10", state=state) == (0.0, "base")


def test_apply_cuts_a_losing_cell_at_the_ceiling_off_does_not(env, monkeypatch):
    monkeypatch.setenv("SYNDICATE_MIN_EV_TUNER_CELL_CLV", "shadow")
    state = _run(_cell(60, -2.0))["state"]
    row = {"venue": "kalshi", "sport": "ncaaf", "market": "totals"}
    monkeypatch.setenv("SYNDICATE_MIN_EV_TUNER_CELL_CLV", "off")
    off = T.effective_min_ev_pct(row, base_min_ev_pct=0.0, selected_date="2026-10-10", state=state)
    monkeypatch.setenv("SYNDICATE_MIN_EV_TUNER_CELL_CLV", "apply")
    on = T.effective_min_ev_pct(row, base_min_ev_pct=0.0, selected_date="2026-10-10", state=state)
    assert off == (0.0, "base") and on == (6.0, "cell_clv")
    # A row in another cell keeps the base.
    other = {"venue": "kalshi", "sport": "ncaaf", "market": "spreads"}
    assert T.effective_min_ev_pct(other, base_min_ev_pct=0.0, selected_date="2026-10-10", state=state)[1] == "base"


def test_beating_and_thin_cells_are_never_cut(env, monkeypatch):
    monkeypatch.setenv("SYNDICATE_MIN_EV_TUNER_CELL_CLV", "apply")
    beats = _run(_cell(60, +2.5))["state"]
    assert beats["cells"][CELL]["cell_clv"]["verdict"] == T.CELL_CLV_BEATS
    thin = _run(_cell(20, -2.0))["state"]
    assert thin["cells"][CELL]["cell_clv"]["verdict"] == T.CELL_CLV_INSUFFICIENT
    row = {"venue": "kalshi", "sport": "ncaaf", "market": "totals"}
    for state in (beats, thin):
        assert T.effective_min_ev_pct(row, base_min_ev_pct=0.0, selected_date="2026-10-10", state=state) == (
            0.0, "base")


def test_noisy_cell_is_unclear_not_cut(env, monkeypatch):
    monkeypatch.setenv("SYNDICATE_MIN_EV_TUNER_CELL_CLV", "shadow")
    orders = [_order(i, clv=(3.0 if i % 2 else -3.2)) for i in range(60)]
    state = _run(orders)["state"]
    assert state["cells"][CELL]["cell_clv"]["verdict"] == T.CELL_CLV_UNCLEAR


def test_commit_reads_state_for_cell_clv_apply_and_refuses_the_row(env, monkeypatch):
    """off != on through the real commit: the same row and state, only the cell-CLV switch differs."""
    from syndicate.features.shared.portfolio_commit import commit_portfolio

    monkeypatch.setenv("SYNDICATE_MIN_EV_TUNER_CELL_CLV", "shadow")
    _run(_cell(60, -2.0))
    row = {
        "sport": "ncaaf", "venue": "kalshi", "event_id": "evt-1", "kind": "game", "market": "totals",
        "segment": "full_game", "home_team": "A", "away_team": "B", "side": "Over", "line": 50.5,
        "quote": {"bookmaker": "DraftKings", "price": -110}, "ev_pct": 4.0, "model_edge_pct": 3.0,
        "score": {"score": 61.25, "price_reliability": 0.9},
    }
    monkeypatch.setenv("SYNDICATE_MIN_EV_TUNER_CELL_CLV", "off")
    off = commit_portfolio([dict(row)], selected_date="2026-10-10")
    monkeypatch.setenv("SYNDICATE_MIN_EV_TUNER_CELL_CLV", "apply")
    on = commit_portfolio([dict(row)], selected_date="2026-10-10")
    assert off["min_ev_cut_sources"] == {"base": 1}
    assert on["min_ev_cut_sources"] == {"cell_clv": 1}
    assert on["refusals"].get("below_min_ev_pct") == 1 and not on["positions"]


def test_nightly_runs_for_cell_clv_when_the_band_tuner_is_off(env, monkeypatch):
    monkeypatch.setenv("SYNDICATE_MIN_EV_TUNER", "off")
    assert _run(_cell(60, -2.0)) == {"ran": False, "reason": "off"}
    monkeypatch.setenv("SYNDICATE_MIN_EV_TUNER_CELL_CLV", "apply")
    out = _run(_cell(60, -2.0))
    assert out["ran"] and out["state"]["cells"][CELL]["cell_clv"]["verdict"] == T.CELL_CLV_LOSES
    # The band tuner's own cut still never applies while its mode is off.
    row = {"venue": "kalshi", "sport": "ncaaf", "market": "totals"}
    assert T.effective_min_ev_pct(row, base_min_ev_pct=0.0, selected_date="2026-10-10",
                                  state=out["state"]) == (6.0, "cell_clv")
