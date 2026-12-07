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
