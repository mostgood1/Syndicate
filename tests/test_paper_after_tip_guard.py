"""Paper NBA/WNBA player-prop entries written after tip-off on a PREGAME sim_view (default-off guard, 2026-12-23).

Measured on the fleet ledger since 10-20: 9,139 of 51,830 paper prop orders were written after tip-off; 8,608 carry a live
sim_view (the in-play lens) and are left alone, 531 carry a pregame view and are the false edges this guard refuses.
"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from pipeline import execute_portfolio as ep

TIP = "2026-12-22T00:10:00Z"
AFTER = datetime(2026, 12, 22, 1, 0, tzinfo=timezone.utc)
BEFORE = datetime(2026, 12, 21, 23, 0, tzinfo=timezone.utc)


def _req(**kw):
    base = {"sport": "nba", "market": "player_points", "commence_time": TIP}
    base.update(kw)
    return SimpleNamespace(**base)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("SYNDICATE_PAPER_AFTER_TIP_GUARD", raising=False)


def test_off_by_default_nothing_is_refused():
    assert ep.paper_after_tip_refusal(_req(), {"sim_view": "neutral"}, now=AFTER) is None


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("SYNDICATE_PAPER_AFTER_TIP_GUARD", "on")


@pytest.mark.parametrize("view", ["neutral", "agrees", "disagrees", "none", "unpriced", None])
def test_on_a_pregame_view_after_tip_is_refused(on, view):
    assert ep.paper_after_tip_refusal(_req(), {"sim_view": view}, now=AFTER) == "paper_after_tip_pregame_view"


@pytest.mark.parametrize("view", ["live_agrees", "live_disagrees"])
def test_on_the_in_play_lens_passes(on, view):
    assert ep.paper_after_tip_refusal(_req(), {"sim_view": view}, now=AFTER) is None


def test_on_an_in_game_fair_passes(on):
    assert ep.paper_after_tip_refusal(_req(), {"sim_view": "neutral", "fair_source": ep.IN_GAME_FAIR_SOURCE}, now=AFTER) is None


def test_on_before_tip_passes(on):
    assert ep.paper_after_tip_refusal(_req(), {"sim_view": "neutral"}, now=BEFORE) is None


@pytest.mark.parametrize("kw", [{"sport": "nhl"}, {"market": "totals"}, {"commence_time": ""}, {"commence_time": "nonsense"}])
def test_on_only_nba_wnba_player_props_with_a_readable_tip_are_in_scope(on, kw):
    assert ep.paper_after_tip_refusal(_req(**kw), {"sim_view": "neutral"}, now=AFTER) is None


def test_on_wnba_is_in_scope(on):
    assert ep.paper_after_tip_refusal(_req(sport="wnba"), {"sim_view": "agrees"}, now=AFTER) == "paper_after_tip_pregame_view"


# --- reachability through the execution loop: the same paper row is WRITTEN off and REFUSED on -----------------
def _paper_run(monkeypatch, tmp_path, view):
    from pipeline import portfolio_commit as commit
    from syndicate.features.shared import execution_ledger as L
    from syndicate.features.shared.portfolio_settings import PortfolioSettings
    from tests.test_venue_contract_dedupe import _row

    date = "2026-12-22"
    monkeypatch.setenv("SYNDICATE_REPORTS_ROOT", str(tmp_path))
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_COMMIT_ENABLED", "1")
    row = _row("player_points", player_name="A Player", line=20.5, side="over", sim_view=view,
               commence_time="2026-12-22T00:10:00Z", venue_ticker=None)
    monkeypatch.setattr("pipeline.intelligence_state.read_layer2_shortlist", lambda d: {"rows": [{**row, "suggested": True}]})
    monkeypatch.setattr("syndicate.features.shared.portfolio_commit.resolve_settings", lambda: PortfolioSettings(
        bankroll_units=1000.0, max_slate_exposure_fraction=1.0, min_ev_pct=-100.0, max_positions=50, min_stake_units=0.0))
    plan = commit.run_portfolio_commit(date)["plan"]
    assert len(plan["positions"]) == 1
    monkeypatch.setattr("pipeline.portfolio_commit.read_portfolio_plan_for_venue", lambda d, s: plan)
    monkeypatch.setenv("SYNDICATE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("SYNDICATE_EXECUTION_MODE", "paper")
    result = ep.run_execution(date, venue_scope="kalshi")
    return result, [o for o in L._load().get("orders") or [] if o.get("mode") == "paper"]


def test_reachability_off_writes_the_late_pregame_row_and_on_refuses_it(monkeypatch, tmp_path):
    res_off, rows_off = _paper_run(monkeypatch, tmp_path / "a", "neutral")
    monkeypatch.setenv("SYNDICATE_PAPER_AFTER_TIP_GUARD", "on")
    res_on, rows_on = _paper_run(monkeypatch, tmp_path / "b", "neutral")
    assert "paper_after_tip_pregame_view" not in (res_off.get("refused") or {})
    assert res_on["refused"].get("paper_after_tip_pregame_view") == 1
    assert len(rows_off) == 1 and not rows_on
