"""Model-only football rungs (lane football-model-rungs): signs, sides, complements, band."""
from __future__ import annotations

import pytest

from syndicate.features.shared import football_model_rungs as M

# Home wins by 3 in 60%, loses by 7 in 40%: margin {3: 60, -7: 40}; total {44: 50, 51: 50}.
BLOCK = {"sims": 100, "segments": {"full": {"margin_dist": {"3": 60, "-7": 40}, "total_points_dist": {"44": 50, "51": 50}},
                                   "q1": {"margin_dist": {"0": 100}, "total_points_dist": {"7": 100}}}}
EVENT = {"event_id": "e1", "home_team": "Detroit Lions", "away_team": "New England Patriots",
         "commence_time": "2026-12-06T18:00:00Z"}


def _rows(**kw):
    return M.rung_rows("nfl", BLOCK, EVENT, game_id="g", **kw)


def test_home_spread_sign_and_probability():
    rows = {(r["segment"], r["market"], r["side"], r["line"]): r["model_prob"] for r in _rows(band=(0.0, 1.0))}
    # Home -2.5 covers when margin > 2.5: only the +3 outcome.
    assert rows[("full", "spreads_alt", "home", -2.5)] == pytest.approx(0.6)
    # Home +6.5 covers when margin > -6.5: also only +3.
    assert rows[("full", "spreads_alt", "home", 6.5)] == pytest.approx(0.6)
    # Home +7.5 covers always.
    assert rows[("full", "spreads_alt", "home", 7.5)] == pytest.approx(1.0)
    # The away row is the same bet's other side at the opposite signed line.
    assert rows[("full", "spreads_alt", "away", 2.5)] == pytest.approx(0.4)


def test_sides_are_complements_and_named():
    rows = _rows(band=(0.0, 1.0))
    by = {}
    for r in rows:
        by.setdefault((r["segment"], r["market"], abs(r["line"]) if r["market"] == "spreads_alt" else r["line"]), []).append(r)
    for key, pair in by.items():
        if key[1] == "totals_alt":
            assert sum(r["model_prob"] for r in pair) == pytest.approx(1.0)
    home = next(r for r in rows if r["side"] == "home")
    assert home["selection"] == "Detroit Lions" and home["event_id"] == "e1" and home["price"] is None
    assert home["source"] == "model_rung" and home["kind"] == "game"


def test_totals():
    rows = {(r["segment"], r["side"], r["line"]): r["model_prob"] for r in _rows(band=(0.0, 1.0)) if r["market"] == "totals_alt"}
    assert rows[("full", "over", 44.5)] == pytest.approx(0.5)
    assert rows[("full", "under", 44.5)] == pytest.approx(0.5)
    assert rows[("full", "over", 43.5)] == pytest.approx(1.0)


def test_band_drops_certain_lines_and_segments_are_kept():
    rows = _rows()
    assert all(M.P_BAND[0] <= r["model_prob"] <= M.P_BAND[1] for r in rows)
    assert {r["segment"] for r in rows} == {"full"}  # q1 is a point mass: every line is certain, so none survive
    assert {r["segment"] for r in _rows(band=(0.0, 1.0))} == {"full", "q1"}


def test_no_segments_no_rows():
    assert M.rung_rows("nfl", {}, EVENT) == []


def _prop_events():
    return {frozenset({"detroit lions", "new england patriots"}): EVENT}


def test_prop_ladder_reproduces_the_artifact_and_prices_every_rung():
    from syndicate.features.nfl.props import _nfl_prop_model_probability as f
    p = f(stat="receiving_yards", mean=60.0, stdev=25.0, n=10, line=54.5)
    art = [{"game_id": "New England Patriots|Detroit Lions", "market": "receiving_yards::amon-ra st. brown::54.5",
            "entity": "Amon-Ra St. Brown", "projected_value": 60.0, "projected_sd": 25.0, "sample_games": 10,
            "sim_projection": p, "player_team": "DET"}]
    rows, tally = M.prop_rung_rows(art, _prop_events())
    assert tally["checked"] == 1 and "check_mismatch" not in tally
    lines = sorted({r["line"] for r in rows})
    assert 54.5 in lines and all(round((x + 0.5) % 5, 6) == 0 for x in lines)
    over = {r["line"]: r["model_prob"] for r in rows if r["side"] == "over"}
    assert over[54.5] == pytest.approx(p, abs=1e-6)
    assert all(a >= b for a, b in zip([over[x] for x in lines], [over[x] for x in lines][1:]))  # monotone ladder
    r = rows[0]
    assert r["market"] == "player_reception_yds" and r["event_id"] == "e1" and r["kind"] == "prop"


def test_prop_check_catches_a_mean_this_pricer_cannot_see():
    art = [{"game_id": "New England Patriots|Detroit Lions", "market": "receptions::x::4.5", "entity": "X",
            "projected_value": 5.0, "projected_sd": 2.0, "sample_games": 10, "sim_projection": 0.99}]
    _rows, tally = M.prop_rung_rows(art, _prop_events())
    assert tally["check_mismatch"] == 1


def test_prop_unknown_game_is_counted_not_guessed():
    art = [{"game_id": "A|B", "market": "receptions::x::4.5", "entity": "X", "projected_value": 5.0,
            "projected_sd": 2.0, "sample_games": 10}]
    rows, tally = M.prop_rung_rows(art, _prop_events())
    assert rows == [] and tally["no_odds_event"] == 1
