"""NBA live spreads/totals priced from one projected margin/total per game (lane nba-live-projection, 2026-12-04).

Pins: the switch is OFF unless exactly `on` and off leaves the join byte-identical; on changes the number (off != on);
the projection is the market mean plus w x the sim's disagreement; every alt rung comes from ONE distribution, so a
longshot alt is not pulled toward 50% the way the #780 k does; w = 0 cells are withheld by name; a refusal the engine
made stands."""

from __future__ import annotations

import copy
import json
from statistics import NormalDist

import pytest

from syndicate.features.nba import live_projection as lp
from syndicate.features.shared import live_gameline_join as lgj

AWAY, HOME = "Denver Nuggets", "Philadelphia 76ers"


@pytest.fixture(autouse=True)
def _gates_off(monkeypatch):
    """Lane age and quote order judge fixed fixture times against the wall clock; this file pins the projection."""
    monkeypatch.setenv("SYNDICATE_LIVE_GAMELINE_LANE_AGE_GATE", "off")
    monkeypatch.delenv(lp.ENV, raising=False)


def _hist(center, spread, n=400):
    out = {}
    for i in range(n):
        v = center + (i % (2 * spread + 1)) - spread
        out[str(float(v))] = out.get(str(float(v)), 0) + 1
    return out


def _hit(*, period=3, clock=360.0, total_mean=232.0, home_margin=4.0):
    return {"sport": "nba", "game_pk": None, "sims_run": 400, "home_win_prob": 0.6,
            "total_mean": total_mean, "home_margin": home_margin,
            "total_runs_dist": _hist(int(total_mean), 20), "margin_dist": _hist(int(home_margin), 15),
            "state_period": period, "state_clock_seconds": clock, "state_home_score": 90, "state_away_score": 86,
            "as_of": None, "carried_forward": False}


def _row(market, line, fair):
    return {"kind": "game", "market": market, "segment": "full", "line": line, "sport": "nba",
            "away_team": AWAY, "home_team": HOME, "age_seconds": 20.0, "game": {"state": "live"},
            "projection": {"market_fair_prob_over": fair, "edge_vs_market_pct": None,
                           "edge_unavailable_reason": "game is live"}}


def _grid():
    return [_row("spreads", 2.5, 0.52), _row("totals", 228.5, 0.50),
            _row("spreads_alt", 12.5, 0.12), _row("totals_alt", 245.5, 0.10), _row("totals_alt", 212.5, 0.90)]


def _index(**kw):
    return {(lgj._norm_team(AWAY), lgj._norm_team(HOME)): _hit(**kw)}


def _run(grid, **kw):
    return lgj.attach_live_gamelines(grid, _index(**kw), sport="nba")


def test_switch_is_off_unless_exactly_on():
    assert lp.enabled({}) is False
    assert lp.enabled({lp.ENV: "1"}) is False
    assert lp.enabled({lp.ENV: "shadow"}) is False
    assert lp.enabled({lp.ENV: " ON "}) is True


def test_reason_name_matches_the_join():
    assert lp.REASON_NOT_PRICEABLE == lgj.REASON_NOT_PRICEABLE


def test_off_is_byte_identical_and_on_changes_the_number(monkeypatch):
    base = _grid()
    cov_off = _run(base)
    assert "nba_projection" not in cov_off
    assert not any("nba_projection" in (r.get("live_gameline") or {}) for r in base)
    again = _grid()
    _run(again)
    assert json.dumps(again, sort_keys=True, default=str) == json.dumps(base, sort_keys=True, default=str)

    monkeypatch.setenv(lp.ENV, "on")
    on = _grid()
    cov_on = _run(on)
    assert cov_on["nba_projection"]["main_lines"] == 2
    assert cov_on["nba_projection"]["applied"] == 5
    off_probs = [r["live_gameline"]["model_prob"] for r in base]
    on_probs = [r["live_gameline"]["model_prob"] for r in on]
    assert off_probs != on_probs, "reachability: the switch must change the served number"


def test_projection_is_market_mean_plus_weighted_sim_gap():
    t = lp.progress(3, 360.0)          # 2.5 of 4 quarters elapsed
    assert t == pytest.approx(0.625)
    proj = lp.project("margin", main_line=2.5, main_fair=0.5, sim_mean=6.5, prog=t)
    assert proj["market_mean"] == pytest.approx(2.5)
    assert proj["w"] == 0.25 and proj["sd"] == lp.SD_TABLE["margin"][7]
    assert proj["mu"] == pytest.approx(2.5 + 0.25 * 4.0)
    assert lp.project("total", main_line=228.5, main_fair=None, sim_mean=230, prog=t) is None
    assert lp.progress(5, 100.0) is None, "overtime has no regulation progress"


def test_alt_longshot_is_not_pulled_toward_fifty(monkeypatch):
    """The #780 k tempers each rung toward 50%; the projection prices the rung from the main line's distribution."""
    off = _grid()
    _run(off, period=4, clock=60.0, total_mean=228.5)
    monkeypatch.setenv(lp.ENV, "on")
    on = _grid()
    _run(on, period=4, clock=60.0, total_mean=228.5)
    rung_off = off[3]["live_gameline"]["model_prob"]
    rung_on = on[3]["live_gameline"]["model_prob"]
    proj = lp.project("total", main_line=228.5, main_fair=0.5, sim_mean=228.5, prog=lp.progress(4, 60.0))
    assert rung_on == pytest.approx(1 - NormalDist().cdf((245.5 - proj["mu"]) / proj["sd"]))
    assert rung_on < 0.01 < rung_off


def test_zero_weight_cells_are_withheld_by_name(monkeypatch):
    monkeypatch.setenv(lp.ENV, "on")
    grid = _grid()
    _run(grid, period=1, clock=600.0)  # early: totals w = 0
    totals = [r for r in grid if r["market"].startswith("totals")]
    assert all(r["live_gameline"]["withheld_reason"] == lp.REASON_MARKET_ONLY for r in totals)
    assert all(r["live_gameline"]["priceable"] is False for r in totals)


def test_engine_refusals_stand():
    v = {"model_prob": None, "market_prob": None, "withheld_reason": "no_two_sided_market_price"}
    assert lp.apply(v, market="spreads", line=2.5, hit=_hit(), main=(2.5, 0.5), sigma=2.0) == v
    v2 = {"model_prob": 0.6, "market_prob": 0.5, "withheld_reason": "quote_stale"}
    assert lp.apply(v2, market="spreads", line=2.5, hit=_hit(), main=(2.5, 0.5), sigma=2.0) == v2


def test_no_main_line_keeps_the_engine_number(monkeypatch):
    monkeypatch.setenv(lp.ENV, "on")
    grid = [_row("spreads_alt", 12.5, 0.12)]
    engine = copy.deepcopy(grid)
    monkeypatch.delenv(lp.ENV)
    _run(engine)
    monkeypatch.setenv(lp.ENV, "on")
    cov = _run(grid)
    assert cov["nba_projection"]["not_applied"] == {"no_main_line": 1}
    assert grid[0]["live_gameline"]["model_prob"] == engine[0]["live_gameline"]["model_prob"]


def test_other_sports_never_touched(monkeypatch):
    monkeypatch.setenv(lp.ENV, "on")
    grid = _grid()
    cov = lgj.attach_live_gamelines(grid, _index(), sport="ncaab")
    assert "nba_projection" not in cov
