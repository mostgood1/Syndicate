"""NHL model-only prop rungs and club saves (`nhl/prop_rungs.py`): off by default, anchored, edge withheld."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from syndicate.features.nhl import prop_rungs as P
from syndicate.features.nhl.prop_projections import NhlPropProjectionIndex, nb_p_over, poisson_p_over, SAVES_NB_K

NOW = datetime(2026, 12, 6, 18, 0, tzinfo=timezone.utc)
START = "2026-12-07T00:00:00Z"
HOME, AWAY = "Pittsburgh Penguins", "San Jose Sharks"
CTX = {"line_slot": "L1", "proj_toi": "19", "sim_starter": "", "game_type": "regular"}


def _index():
    idx = NhlPropProjectionIndex(date="2026-12-06")
    idx.by_key[("bryan rust", "POINTS")] = ("pittsburgh penguins", "san jose sharks", 0.9)
    idx.context[("bryan rust", "POINTS")] = dict(CTX)
    idx.by_key[("depth guy", "GOALS")] = ("pittsburgh penguins", "san jose sharks", 0.2)
    idx.context[("depth guy", "GOALS")] = {**CTX, "line_slot": ""}  # no line slot -> refused
    idx.by_key[("yaroslav askarov", "SAVES")] = ("san jose sharks", "pittsburgh penguins", 24.0)
    idx.context[("yaroslav askarov", "SAVES")] = {**CTX, "line_slot": "", "sim_starter": "1"}
    idx.by_key[("backup", "SAVES")] = ("san jose sharks", "pittsburgh penguins", 0.0)
    idx.context[("backup", "SAVES")] = {**CTX, "line_slot": "", "sim_starter": "0"}
    return idx


def _game():
    return {"sport": "nhl", "kind": "game", "event_id": "e1", "market": "totals", "line": 6.5, "home_team": HOME,
            "away_team": AWAY, "commence_time": START, "sides": ["over", "under"], "consensus": {}}


def _book_prop(player, market, line, over, under):
    return {"sport": "nhl", "kind": "prop", "event_id": "e1", "market": market, "player_name": player, "line": line,
            "home_team": HOME, "away_team": AWAY, "commence_time": START, "sides": ["over", "under"],
            "books_quoting": 4, "consensus": {"over": over, "under": under}}


def test_switch_absent_is_off(monkeypatch):
    monkeypatch.delenv(P.PROP_RUNG_ROWS_ENV, raising=False)
    assert P.enabled() is False
    monkeypatch.setenv(P.PROP_RUNG_ROWS_ENV, "1")
    assert P.enabled() is True


def test_skater_rungs_fill_unquoted_lines_from_the_sim_mean():
    grid = [_game()]
    out = P.add_nhl_prop_rung_rows(grid, _index(), now=NOW)
    rows = {r["line"]: r for r in grid if r.get("market") == "POINTS"}
    assert set(rows) >= {0.5, 1.5, 2.5}
    assert rows[1.5]["projection"]["model_prob_over"] == pytest.approx(poisson_p_over(1.5, 0.9), abs=1e-4)
    assert rows[1.5]["projection"]["edge_vs_market_pct"] is None
    assert rows[1.5]["synthetic"] == P.BOARD_SOURCE and rows[1.5]["event_id"] == "e1"
    assert out["refused"].get("line_refusal") == 1
    assert not [r for r in grid if r.get("market") == "GOALS"]


def test_book_line_is_kept_and_anchors_the_mean():
    grid = [_game(), _book_prop("Bryan Rust", "POINTS", 0.5, -150, 120)]
    P.add_nhl_prop_rung_rows(grid, _index(), now=NOW)
    rungs = {r["line"]: r for r in grid if r.get("synthetic") and r.get("market") == "POINTS"}
    assert 0.5 not in rungs  # the book's row stays the only 0.5 row
    proj = rungs[1.5]["projection"]
    fair = (150 / 250) / (150 / 250 + 100 / 220)
    assert poisson_p_over(0.5, proj["projected"]) == pytest.approx(fair, abs=1e-3)  # projected is rounded
    assert proj["basis"] == "sim_poisson_family_anchored_to_book_line" and proj["sim_mean"] == 0.9
    assert rungs[1.5]["player_name"] == "Bryan Rust"


def test_club_saves_rows_use_the_one_sim_starter():
    grid = [_game()]
    P.add_nhl_prop_rung_rows(grid, _index(), now=NOW)
    saves = [r for r in grid if r.get("market") == P.CLUB_SAVES_MARKET]
    assert saves and {r["team"] for r in saves} == {AWAY}
    r = next(r for r in saves if r["line"] == 23.5)
    assert r["projection"]["model_prob_over"] == pytest.approx(nb_p_over(23.5, 24.0, SAVES_NB_K), abs=1e-4)
    assert r["projection"]["starter"] == "yaroslav askarov" and r["player_name"] is None


def test_started_game_gets_no_rows():
    grid = [{**_game(), "commence_time": "2026-12-06T17:00:00Z"}]
    P.add_nhl_prop_rung_rows(grid, _index(), now=NOW)
    assert len(grid) == 1


def test_solvers_invert_the_pricers():
    assert poisson_p_over(1.5, P.solve_poisson_mean(1.5, 0.3)) == pytest.approx(0.3, abs=1e-6)
    assert nb_p_over(24.5, P.solve_nb_mean(24.5, 0.55, SAVES_NB_K), SAVES_NB_K) == pytest.approx(0.55, abs=1e-6)


def test_relief_term_is_off_by_default_and_raises_club_saves_when_on(monkeypatch):
    monkeypatch.delenv(P.RELIEF_ENV, raising=False)
    off = [_game()]
    P.add_nhl_prop_rung_rows(off, _index(), now=NOW)
    p_off = next(r for r in off if r.get("market") == P.CLUB_SAVES_MARKET and r["line"] == 23.5)["projection"]
    assert p_off["relief_saves_mean"] is None and p_off["nb_k"] == SAVES_NB_K
    monkeypatch.setenv(P.RELIEF_ENV, "on")
    on = [_game()]
    P.add_nhl_prop_rung_rows(on, _index(), now=NOW)
    p_on = next(r for r in on if r.get("market") == P.CLUB_SAVES_MARKET and r["line"] == 23.5)["projection"]
    assert p_on["model_prob_over"] == pytest.approx(nb_p_over(23.5, 24.0 + P.RELIEF_SAVES_MEAN, P.CLUB_SAVES_NB_K),
                                                    abs=1e-4)
    assert p_on["model_prob_over"] > p_off["model_prob_over"]
    # Skater rows do not move.
    sk = lambda g: sorted((r["line"], r["projection"]["model_prob_over"]) for r in g if r.get("market") == "POINTS")
    assert sk(on) == sk(off)


def test_rung_limit_is_off_by_default_and_keeps_only_first_rung_for_goals_and_points(monkeypatch):
    monkeypatch.delenv(P.RUNG_LIMIT_ENV, raising=False)
    idx = _index()
    idx.by_key[("jack hughes", "ASSISTS")] = ("pittsburgh penguins", "san jose sharks", 0.6)
    idx.context[("jack hughes", "ASSISTS")] = dict(CTX)
    grid = [_game(), _book_prop("Bryan Rust", "POINTS", 0.5, -140, 110), _book_prop("Jack Hughes", "ASSISTS", 0.5, -130, 100)]
    off = [dict(r) for r in grid]
    P.add_nhl_prop_rung_rows(off, idx, now=NOW)
    off_pts = sorted(r["line"] for r in off if r.get("synthetic") == P.BOARD_SOURCE and r["market"] == "POINTS")
    off_ast = [r for r in off if r.get("synthetic") == P.BOARD_SOURCE and r["market"] == "ASSISTS"]
    assert len(off_pts) >= 2 and off_ast  # reachability: the limit-off path emits deep points rungs and assists rungs
    monkeypatch.setenv(P.RUNG_LIMIT_ENV, "on")
    on = [dict(r) for r in grid]
    out = P.add_nhl_prop_rung_rows(on, idx, now=NOW)
    on_pts = sorted(r["line"] for r in on if r.get("synthetic") == P.BOARD_SOURCE and r["market"] == "POINTS")
    assert on_pts == [1.5]
    assert not [r for r in on if r.get("synthetic") == P.BOARD_SOURCE and r["market"] == "ASSISTS"]
    assert out["refused"].get("rung_limit_market") == 1
    # club saves are not affected by the limit
    assert [r for r in on if r.get("market") == P.CLUB_SAVES_MARKET]
