"""NBA prop ladder rungs (lane nba-live-projection, 2026-12-06).

Pins: off unless set; rungs sit on the venue grid; the ladder is anchored so P(over the main line) equals the book's
no-vig fair; quoted lines are never duplicated; the edge is withheld; a started game or an unknown player gets none."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from syndicate.features.shared import football_model_rungs as fmr
from syndicate.features.shared import nba_prop_rung_rows as npr
from syndicate.features.shared.nba_projections import NbaPlayerEntry, NbaPropProjectionIndex
from syndicate.features.shared.prop_projections import _no_vig_over_probability, _norm_name

NOW = datetime(2026, 12, 6, 18, 0, tzinfo=timezone.utc)
TIP = "2026-12-07T00:30:00Z"  # 6:30 PM CST on 12-06


def _ladder(lo, hi):
    # a triangular histogram over lo..hi, as exact ladder rows
    mid = (lo + hi) / 2.0
    return [{"total": t, "exactCount": int(1 + 20 * (1 - abs(t - mid) / (mid - lo + 1)))} for t in range(lo, hi + 1)]


def _index():
    entry = NbaPlayerEntry(slate_date="2026-12-06", home_tri="CLE", away_tri="ORL", side="home",
                           player_name="Donovan Mitchell", player_id="1",
                           ladders={"pts": _ladder(10, 40), "reb": _ladder(0, 10)}, means={"pts": 25.0, "reb": 5.0},
                           sim_draws=500)
    return NbaPropProjectionIndex(by_player={_norm_name(entry.player_name): [entry]})


def _main(market="player_points", line=26.5, over=-140, under=110, player="Donovan Mitchell", start=TIP):
    return {"kind": "prop", "sport": "nba", "event_id": "ev1", "market": market, "segment": "full", "line": line,
            "player_name": player, "home_team": "Cleveland Cavaliers", "away_team": "Orlando Magic",
            "commence_time": start, "sides": ["over", "under"], "books_quoting": 5,
            "consensus": {"over": over, "under": under}}


def test_switch():
    assert npr.enabled({}) is False
    assert npr.enabled({npr.ENV: "off"}) is False
    assert npr.enabled({npr.ENV: "on"}) is True


def test_rungs_on_the_venue_grid_and_anchored():
    main = _main()
    grid = [main]
    cov = npr.add_nba_prop_rung_rows(grid, _index(), now=NOW)
    rungs = [r for r in grid if r.get("synthetic")]
    assert cov["rows_total"] == len(rungs) > 3
    lines = sorted(r["line"] for r in rungs)
    assert all((x - 4.5) % 5 == 0 for x in lines), lines
    assert 26.5 not in lines
    # anchored: the shifted ladder reproduces the main fair at the main line
    hist = npr.ladder_hist(_index().by_player["donovan mitchell"][0].ladders["pts"])
    fair = _no_vig_over_probability(main)
    shift, p_above = fmr.anchored_game_ladder(hist, 26.5, fair)
    assert fair is not None and fair > 0.55
    expected_fair = fair
    assert p_above(26.5) == pytest.approx(expected_fair, abs=1e-6)
    by_line = {r["line"]: r["projection"]["model_prob_over"] for r in rungs}
    assert by_line[24.5] > expected_fair > by_line[29.5]
    probs = [by_line[x] for x in lines]
    assert probs == sorted(probs, reverse=True), "over probability falls as the rung rises"
    for r in rungs:
        assert r["projection"]["edge_vs_market_pct"] is None
        assert r["projection"]["edge_unavailable_reason"] == fmr.RUNG_EDGE_REASON
        assert r["player_name"] == "Donovan Mitchell" and r["market"] == "player_points"


def test_quoted_rung_is_not_duplicated():
    grid = [_main(), dict(_main(line=19.5), books_quoting=1)]
    npr.add_nba_prop_rung_rows(grid, _index(), now=NOW)
    assert sum(1 for r in grid if r["line"] == 19.5) == 1


def test_rebounds_step_two():
    grid = [_main(market="player_rebounds", line=5.5)]
    npr.add_nba_prop_rung_rows(grid, _index(), now=NOW)
    lines = sorted(r["line"] for r in grid if r.get("synthetic"))
    assert lines and all((x - 1.5) % 2 == 0 for x in lines)


def test_started_or_unknown_gets_nothing():
    grid = [_main(start="2026-12-06T17:00:00Z")]
    cov = npr.add_nba_prop_rung_rows(grid, _index(), now=NOW)
    assert cov["rows_total"] == 0 and cov["refused"] == {"started": 1}
    grid = [_main(player="Nobody Atall")]
    cov = npr.add_nba_prop_rung_rows(grid, _index(), now=NOW)
    assert cov["rows_total"] == 0 and cov["refused"] == {"no_sim_player": 1}
    grid = [_main(market="player_assists", line=4.5)]
    cov = npr.add_nba_prop_rung_rows(grid, _index(), now=NOW)
    assert cov["refused"] == {"no_sim_ladder:ast": 1}


# ---------------------------------------------------------------------------- extension (2026-12-08), each switch absent = off

OFF = {}
EXT = {npr.EXTEND_ENV: "on"}


def _index2():
    star = NbaPlayerEntry(slate_date="2026-12-06", home_tri="CLE", away_tri="ORL", side="home",
                          player_name="Donovan Mitchell", player_id="1",
                          ladders={"pts": _ladder(10, 40), "reb": _ladder(0, 10), "blk": _ladder(0, 3)},
                          means={"pts": 25.0, "reb": 5.0, "blk": 1.0}, sim_draws=500)
    bench = NbaPlayerEntry(slate_date="2026-12-06", home_tri="CLE", away_tri="ORL", side="home",
                           player_name="Bench Guy", player_id="2", ladders={"reb": _ladder(0, 8), "ast": _ladder(0, 4)},
                           means={"reb": 4.0, "ast": 1.5}, sim_draws=500)
    other = NbaPlayerEntry(slate_date="2026-12-06", home_tri="BOS", away_tri="ATL", side="home",
                           player_name="Other Game", player_id="3", ladders={"reb": _ladder(0, 8)}, means={}, sim_draws=500)
    by = {}
    for e in (star, bench, other):
        by.setdefault(_norm_name(e.player_name), []).append(e)
    return NbaPropProjectionIndex(by_player=by)


def _syn(grid):
    return [r for r in grid if r.get("synthetic")]


def test_both_switches_off_is_unchanged():
    a, b = [_main()], [_main()]
    npr.add_nba_prop_rung_rows(a, _index(), now=NOW, env=OFF)
    npr.add_nba_prop_rung_rows(b, _index2(), now=NOW, env=OFF)
    assert [(r["player_name"], r["market"], r["line"]) for r in _syn(a)] == \
        [(r["player_name"], r["market"], r["line"]) for r in _syn(b)]
    assert {r["player_name"] for r in _syn(b)} == {"Donovan Mitchell"}


def test_extend_prices_sim_players_with_no_book_row():
    grid = [_main()]
    cov = npr.add_nba_prop_rung_rows(grid, _index2(), now=NOW, env=EXT)
    un = [r for r in _syn(grid) if r["projection"]["basis"] == npr.UNANCHORED_BASIS]
    keys = {(r["player_name"], r["market"]) for r in un}
    # the bench player's two stats and the star's rebounds (no book row); not the star's points (anchored), not the
    # other game's player, not blocks (own switch)
    assert keys == {("Bench Guy", "player_rebounds"), ("Bench Guy", "player_assists"), ("Donovan Mitchell", "player_rebounds")}
    assert cov["unanchored"]["games"] == 1 and cov["rows_total"] == len(_syn(grid))
    for r in un:
        assert r["projection"]["edge_vs_market_pct"] is None
        assert r["projection"]["edge_unavailable_reason"] == npr.UNANCHORED_EDGE_REASON
        assert r["event_id"] == "ev1" and r["kind"] == "prop" and r["home_team"] == "Cleveland Cavaliers"
    reb = sorted((r["line"], r["projection"]["model_prob_over"]) for r in un if r["player_name"] == "Bench Guy"
                 and r["market"] == "player_rebounds")
    assert [x for x, _ in reb] == sorted(x for x, _ in reb) and all((x - 1.5) % 2 == 0 for x, _ in reb)
    assert [p for _, p in reb] == sorted((p for _, p in reb), reverse=True)


def test_extend_skips_a_started_game():
    grid = [_main(start="2026-12-06T17:00:00Z")]
    cov = npr.add_nba_prop_rung_rows(grid, _index2(), now=NOW, env=EXT)
    assert _syn(grid) == [] and cov["unanchored"]["games"] == 0


def test_extend_widens_the_band():
    narrow, wide = [_main()], [_main()]
    npr.add_nba_prop_rung_rows(narrow, _index(), now=NOW, env=OFF)
    npr.add_nba_prop_rung_rows(wide, _index(), now=NOW, env=EXT)
    pn = [r["projection"]["model_prob_over"] for r in _syn(narrow)]
    pw = [r["projection"]["model_prob_over"] for r in _syn(wide) if r["projection"]["basis"] != npr.UNANCHORED_BASIS]
    assert all(0.02 <= p <= 0.98 for p in pn)
    assert len(pw) >= len(pn) and all(0.005 <= p <= 0.995 for p in pw)


def test_blocks_only_with_their_own_switch():
    grid = [_main(market="player_blocks", line=1.5)]
    cov = npr.add_nba_prop_rung_rows(grid, _index2(), now=NOW, env=OFF)
    assert _syn(grid) == [] and cov["rows_total"] == 0
    grid = [_main(market="player_blocks", line=1.5, over=110, under=-140)]
    npr.add_nba_prop_rung_rows(grid, _index2(), now=NOW, env={npr.BLOCKS_ENV: "on"})
    lines = sorted(r["line"] for r in _syn(grid))
    assert lines and 1.5 not in lines and all((x - 0.5) % 1 == 0 for x in lines)
    assert npr.grid_for({}) == npr.RUNG_GRID and "player_blocks" in npr.grid_for({npr.BLOCKS_ENV: "1"})


def test_level_shift_borrows_the_players_own_anchored_level():
    lev = {npr.EXTEND_ENV: "on", npr.LEVEL_ENV: "on"}
    # the books put the star's points ABOVE the sim's (fair 0.80 at 26.5 vs a sim centred at 25): ratio > 1
    base, shifted = [_main(over=-400, under=300)], [_main(over=-400, under=300)]
    npr.add_nba_prop_rung_rows(base, _index2(), now=NOW, env=EXT)
    cov = npr.add_nba_prop_rung_rows(shifted, _index2(), now=NOW, env=lev)
    def reb(grid):
        return {r["line"]: r for r in _syn(grid) if r["player_name"] == "Donovan Mitchell" and r["market"] == "player_rebounds"}
    b, s = reb(base), reb(shifted)
    common = sorted(set(b) & set(s))
    assert common and all(s[x]["projection"]["model_prob_over"] > b[x]["projection"]["model_prob_over"] for x in common)
    assert all(r["projection"]["basis"] == npr.LEVEL_SHIFTED_BASIS for r in s.values())
    assert all(r["rung_anchor"]["level_source"] == "player" and r["rung_anchor"]["level_ratio"] > 1 for r in s.values())
    # the bench player has no anchored stat: he takes the game's median ratio
    bench = [r for r in _syn(shifted) if r["player_name"] == "Bench Guy"]
    assert bench and all(r["rung_anchor"]["level_source"] == "game" for r in bench)
    assert cov["unanchored"]["level_source"]["player"] >= 1 and cov["unanchored"]["level_source"]["game"] >= 1


def test_level_shift_needs_extend_and_is_off_by_default():
    grid = [_main()]
    npr.add_nba_prop_rung_rows(grid, _index2(), now=NOW, env={npr.LEVEL_ENV: "on"})
    assert {r["player_name"] for r in _syn(grid)} == {"Donovan Mitchell"}
    grid = [_main()]
    cov = npr.add_nba_prop_rung_rows(grid, _index2(), now=NOW, env=EXT)
    assert "level_source" not in cov["unanchored"]
    assert all(r["projection"]["basis"] != npr.LEVEL_SHIFTED_BASIS for r in _syn(grid))
