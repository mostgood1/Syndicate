"""NHL model-only rungs (`nhl/model_rungs.py`): default off, anchored to the main line, edge withheld, home frame."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from syndicate.features.nhl import model_rungs as R
from syndicate.features.nhl.game_projections import NhlGameProjectionEntry, NhlGameProjectionIndex, _norm_team

NOW = datetime(2026, 12, 6, 18, 0, tzinfo=timezone.utc)
START = "2026-12-07T00:00:00Z"
TOTAL = {4: 0.15, 5: 0.2, 6: 0.25, 7: 0.2, 8: 0.12, 9: 0.08}
# Home-positive margin, no zero (overtime decides).
MARGIN = {-3: 0.08, -2: 0.12, -1: 0.2, 1: 0.25, 2: 0.18, 3: 0.12, 4: 0.05}


def _index(home="Pittsburgh Penguins", away="San Jose Sharks", anchored=True):
    idx = NhlGameProjectionIndex(date="2026-12-06")
    idx.by_pair[(_norm_team(home), _norm_team(away))] = NhlGameProjectionEntry(
        home=home, away=away, p_home_ml=0.57, model_total=6.4, model_spread=0.4, p_home_pl_minus_1_5=0.35,
        p_over=0.5, totals_line_used=6.5, anchor_state="anchored" if anchored else "no_market",
        total_pmf=dict(TOTAL), margin_pmf=dict(MARGIN))
    return idx


def _main(market, line, over_price=-110, under_price=-110, home="Pittsburgh Penguins", away="San Jose Sharks"):
    # The fleet grid's shape (12-06): sides `over`/`under` or `away`/`home`, consensus = one American price per side.
    over, under = ("over", "under") if market == "totals" else ("home", "away")
    return {"sport": "nhl", "kind": "game", "event_id": "e1", "market": market, "segment": "full", "line": line,
            "home_team": home, "away_team": away, "commence_time": START, "books_quoting": 5,
            "sides": [over, under] if market == "totals" else [under, over],
            "consensus": {over: over_price, under: under_price}}


def test_switch_absent_is_off(monkeypatch):
    monkeypatch.delenv(R.RUNG_ROWS_ENV, raising=False)
    assert R.enabled() is False
    monkeypatch.setenv(R.RUNG_ROWS_ENV, "on")
    assert R.enabled() is True


def test_rows_are_anchored_to_the_main_line_and_withhold_edge():
    grid = [_main("totals", 6.5)]
    out = R.add_nhl_rung_rows(grid, _index(), now=NOW)
    rungs = [r for r in grid if r.get("synthetic") == R.BOARD_SOURCE]
    assert out["rows_added"]["totals_alt"] == len(rungs) > 0
    assert 6.5 not in {r["line"] for r in rungs}  # the main line is the book's row, never duplicated
    by_line = {r["line"]: r["projection"]["model_prob_over"] for r in rungs}
    assert by_line[5.5] > by_line[7.5]  # monotone
    for r in rungs:
        assert r["market"] == "totals_alt"
        assert r["projection"]["edge_vs_market_pct"] is None
        assert r["projection"]["edge_unavailable_reason"] == R.RUNG_EDGE_REASON
        assert r["books_quoting"] == 0
    anchor = rungs[0]["rung_anchor"]
    assert anchor["main_line"] == 6.5 and anchor["main_fair"] == pytest.approx(0.5)


def test_spread_rows_price_the_home_margin_in_the_board_frame():
    grid = [_main("spreads", 1.5, over_price=204, under_price=-276)]
    R.add_nhl_rung_rows(grid, _index(), now=NOW)
    anchor = next(r for r in grid if r.get("synthetic"))["rung_anchor"]
    assert anchor["main_fair"] == pytest.approx((100 / 304) / (100 / 304 + 276 / 376), abs=1e-4)
    p = {r["line"]: r["projection"]["model_prob_over"] for r in grid if r.get("synthetic")}
    # P(home margin > L) falls as L rises.
    assert p[-0.5] > p[0.5] > p[2.5] > p[3.5]
    # Board home is hockeysim's AWAY: the margin is restated, so the same line prices the other tail.
    flipped = [_main("spreads", 1.5, over_price=204, under_price=-276, home="San Jose Sharks",
                     away="Pittsburgh Penguins")]
    R.add_nhl_rung_rows(flipped, _index(), now=NOW)
    q = {r["line"]: r["projection"]["model_prob_over"] for r in flipped if r.get("synthetic")}
    assert q[-0.5] < p[-0.5]


def test_refusals():
    grid = [{**_main("totals", 6.5), "commence_time": "2026-12-06T17:00:00Z"}]
    assert R.add_nhl_rung_rows(grid, _index(), now=NOW)["refused"] == {"started": 1}
    grid = [_main("totals", 6.5)]
    assert R.add_nhl_rung_rows(grid, _index(anchored=False), now=NOW)["refused"] == {"sim_not_anchored": 1}
    grid = [_main("totals", 6.5, home="Boston Bruins", away="Carolina Hurricanes")]
    assert R.add_nhl_rung_rows(grid, _index(), now=NOW)["refused"] == {"no_sim_game": 1}
    assert len(grid) == 1


def test_polymarket_admits_nhl_alt_rows_only_by_name(monkeypatch):
    from syndicate.features.shared import polymarket_board_join as j

    monkeypatch.delenv(j.ALT_LINE_LEAGUES_ENV, raising=False)
    assert j._alt_game_line_base("totals_alt", "nhl") is None
    monkeypatch.setenv(j.ALT_LINE_LEAGUES_ENV, "nhl")
    assert j._alt_game_line_base("totals_alt", "nhl") == "totals"
    assert j._alt_game_line_base("spreads_alt", "nhl") == "spreads"


# --- team totals + regulation three-way (`add_nhl_team_rows`, SYNDICATE_NHL_TEAM_ROWS) -------------------------------
HOME_G = {0: 0.06, 1: 0.17, 2: 0.25, 3: 0.24, 4: 0.16, 5: 0.08, 6: 0.04}
AWAY_G = {0: 0.1, 1: 0.24, 2: 0.28, 3: 0.2, 4: 0.12, 5: 0.06}
REG = {"home": 0.45, "tie": 0.22, "away": 0.33}


def _team_index(home="Pittsburgh Penguins", away="San Jose Sharks"):
    idx = _index(home, away)
    entry = next(iter(idx.by_pair.values()))
    entry.team_goal_pmfs = {"home": dict(HOME_G), "away": dict(AWAY_G), "reg": dict(REG)}
    return idx


def test_team_rows_switch_absent_is_off(monkeypatch):
    monkeypatch.delenv(R.TEAM_ROWS_ENV, raising=False)
    assert R.team_rows_enabled() is False
    monkeypatch.setenv(R.TEAM_ROWS_ENV, "1")
    assert R.team_rows_enabled() is True


def test_team_rows_need_the_team_goal_pmf_column():
    grid = [_main("totals", 6.5)]
    out = R.add_nhl_team_rows(grid, _index(), now=NOW)
    assert len(grid) == 1 and out["refused"] == {"no_team_goal_pmfs": 1}


def test_team_totals_and_regulation_rows_price_each_club():
    grid = [_main("totals", 6.5)]
    out = R.add_nhl_team_rows(grid, _team_index(), now=NOW)
    tt = {(r["team"], r["line"]): r for r in grid if r.get("market") == "team_totals"}
    p = tt[("Pittsburgh Penguins", 2.5)]["projection"]
    assert p["model_prob_over"] == pytest.approx(0.24 + 0.16 + 0.08 + 0.04)
    assert p["edge_vs_market_pct"] is None and p["edge_unavailable_reason"] == R.TEAM_EDGE_REASON
    assert tt[("San Jose Sharks", 2.5)]["projection"]["model_prob_over"] == pytest.approx(0.2 + 0.12 + 0.06)
    three = [r for r in grid if r.get("market") == "h2h_3_way"]
    assert len(three) == 1 and three[0]["projection"]["model_prob"] == {"home": 0.45, "draw": 0.22, "away": 0.33}
    assert out["rows_added"]["h2h_3_way"] == 1 and out["rows_added"]["team_totals"] == len(tt)


def test_team_rows_follow_the_board_frame_when_hockeysim_is_flipped():
    # hockeysim's home is the board's away: the board's home club must get hockeysim's AWAY pmf.
    grid = [_main("totals", 6.5)]
    R.add_nhl_team_rows(grid, _team_index(home="San Jose Sharks", away="Pittsburgh Penguins"), now=NOW)
    tt = {(r["team"], r["line"]): r["projection"]["model_prob_over"] for r in grid if r.get("market") == "team_totals"}
    assert tt[("Pittsburgh Penguins", 2.5)] == pytest.approx(0.2 + 0.12 + 0.06)
    reg = next(r for r in grid if r.get("market") == "h2h_3_way")["projection"]["model_prob"]
    assert reg == {"home": 0.33, "draw": 0.22, "away": 0.45}


def test_team_rows_leave_book_lines_alone_and_skip_started_games():
    book = {**_main("totals", 6.5), "market": "team_totals", "team": "Pittsburgh Penguins", "line": 2.5}
    grid = [_main("totals", 6.5), book]
    R.add_nhl_team_rows(grid, _team_index(), now=NOW)
    assert [r for r in grid if r.get("market") == "team_totals" and r["line"] == 2.5
            and r["team"] == "Pittsburgh Penguins"] == [book]
    late = [{**_main("totals", 6.5), "commence_time": "2026-12-06T17:00:00Z"}]
    assert R.add_nhl_team_rows(late, _team_index(), now=NOW)["refused"] == {"started": 1} and len(late) == 1


def test_period_three_way_rows_from_period_pmfs_and_book_rows_win():
    idx = _team_index()
    entry = next(iter(idx.by_pair.values()))
    entry.period_pmfs = {seg: {"total": {0: 0.3, 1: 0.4, 2: 0.3}, "margin": {-1: 0.3, 0: 0.4, 1: 0.3}}
                         for seg in ("p1", "p2", "p3")}
    entry.period_pmfs["p2"]["margin"] = {-1: 0.25, 0: 0.35, 1: 0.3, 2: 0.1}
    book = {**_main("totals", 6.5), "market": "h2h_3_way", "segment": "p3", "line": None}
    grid = [_main("totals", 6.5), book]
    out = R.add_nhl_team_rows(grid, idx, now=NOW)
    per = {r["segment"]: r for r in grid if r.get("market") == "h2h_3_way" and r.get("synthetic")}
    assert set(per) == {"p1", "p2", "full"}  # p3 has a book row
    assert per["p2"]["projection"]["model_prob"] == {"home": 0.4, "draw": 0.35, "away": 0.25}
    assert per["p1"]["projection"]["edge_vs_market_pct"] is None
    assert out["rows_added"]["h2h_3_way_period"] == 2 and out["refused"]["three_way_on_grid"] == 1


def test_period_three_way_needs_no_team_goal_pmfs():
    idx = _index()
    entry = next(iter(idx.by_pair.values()))
    entry.period_pmfs = {"p1": {"total": {0: 1.0}, "margin": {0: 0.5, 1: 0.25, -1: 0.25}}}
    grid = [_main("totals", 6.5)]
    out = R.add_nhl_team_rows(grid, idx, now=NOW)
    assert out["rows_added"] == {"h2h_3_way_period": 1} and out["refused"] == {"no_team_goal_pmfs": 1}


# --- period rungs (SYNDICATE_NHL_PERIOD_RUNG_ROWS, 12-08) -------------------------------------------------------------
P_TOTAL = {0: 0.18, 1: 0.32, 2: 0.27, 3: 0.14, 4: 0.06, 5: 0.03}
P_MARGIN = {-3: 0.03, -2: 0.08, -1: 0.2, 0: 0.34, 1: 0.22, 2: 0.09, 3: 0.04}


def _period_index():
    idx = _index()
    entry = next(iter(idx.by_pair.values()))
    entry.period_pmfs = {seg: {"total": dict(P_TOTAL), "margin": dict(P_MARGIN)} for seg in ("p1", "p2", "p3")}
    return idx


def _pmain(market, line, seg="p1", **kw):
    return {**_main(market, line, **kw), "segment": seg, "books_quoting": 4}


def test_period_rung_switch_absent_is_off(monkeypatch):
    monkeypatch.delenv(R.PERIOD_RUNG_ROWS_ENV, raising=False)
    monkeypatch.delenv(R.RUNG_ROWS_ENV, raising=False)
    assert R._rung_segments() == set()
    monkeypatch.setenv(R.RUNG_ROWS_ENV, "on")
    assert R._rung_segments() == {"full"}  # the full-game switch alone never adds a period rung
    monkeypatch.setenv(R.PERIOD_RUNG_ROWS_ENV, "on")
    assert R._rung_segments() == {"full", "p1", "p2", "p3"}


def test_default_segments_skip_period_mains():
    grid = [_main("totals", 6.5), _pmain("totals", 1.5)]
    R.add_nhl_rung_rows(grid, _period_index(), now=NOW)
    assert {r["segment"] for r in grid if r.get("synthetic")} == {"full"}  # off == the pre-12-08 behaviour


def test_period_totals_rungs_from_the_period_pmf():
    grid = [_pmain("totals", 1.5)]
    out = R.add_nhl_rung_rows(grid, _period_index(), now=NOW, segments={"p1"})
    rungs = {r["line"]: r for r in grid if r.get("synthetic")}
    assert out["rows_added"] == {"totals_alt_p1": len(rungs)}
    assert {0.5, 2.5, 3.5} <= set(rungs) and 1.5 not in rungs
    assert all(r["segment"] == "p1" and r["market"] == "totals_alt" for r in rungs.values())
    assert rungs[0.5]["projection"]["model_prob_over"] > rungs[2.5]["projection"]["model_prob_over"]
    assert all(r["projection"]["edge_vs_market_pct"] is None for r in rungs.values())


def test_period_spread_rungs_follow_the_board_frame():
    grid = [_pmain("spreads", 0.5, seg="p2", over_price=150, under_price=-180)]
    R.add_nhl_rung_rows(grid, _period_index(), now=NOW, segments={"p2"})
    p = {r["line"]: r["projection"]["model_prob_over"] for r in grid if r.get("synthetic")}
    assert {-1.5, 1.5} <= set(p) and p[-1.5] > p[1.5]
    assert all(abs(line - 0.5) <= R.PERIOD_SPAN for line in p)


def test_period_rungs_refuse_without_period_pmfs():
    grid = [_pmain("totals", 1.5)]
    out = R.add_nhl_rung_rows(grid, _index(), now=NOW, segments={"p1"})
    assert out["refused"] == {"no_sim_distribution": 1} and len(grid) == 1
