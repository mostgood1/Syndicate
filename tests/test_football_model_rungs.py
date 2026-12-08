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


# ---------------------------------------------------------------- anchored board rungs

from datetime import datetime, timezone  # noqa: E402

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
WIDE = {"sims": 1000, "segments": {"full": {
    "margin_dist": {str(m): 10 for m in range(-20, 31)},       # sim thinks home by ~5
    "total_points_dist": {str(t): 10 for t in range(50, 81)},   # sim total ~65, far above market
}}}


def _game_row(market, line, *, books=5, sides=None, consensus=None):
    sides = sides or (["home", "away"] if market == "spreads" else ["over", "under"])
    return {"sport": "nfl", "kind": "game", "event_id": "e1", "segment": "full", "market": market, "line": line,
            "home_team": "Detroit Lions", "away_team": "New England Patriots", "commence_time": "2026-12-06T18:00:00Z",
            "sides": sides, "books_quoting": books,
            "consensus": consensus or {sides[0]: -110, sides[1]: -110}}


def test_off_by_default_and_on_values():
    assert M.board_rungs_enabled({}) is False
    assert M.board_rungs_enabled({M.RUNG_ROWS_ENV: "garbage"}) is False
    assert M.board_rungs_enabled({M.RUNG_ROWS_ENV: "on"}) is True


def test_game_rungs_are_anchored_to_the_main_line_fair_not_the_raw_sim():
    grid = [_game_row("totals", 44.5), _game_row("totals", 45.5, books=2)]
    cov = M.add_game_rung_rows(grid, lambda row: WIDE, now=NOW)
    rungs = {r["line"]: r for r in grid if r.get("synthetic") == M.BOARD_SOURCE}
    assert 44.5 not in rungs and 45.5 not in rungs  # lines the books quote stay theirs
    # Raw sim: P(over 44.5) ~ 1.0. Anchored: the main line's fair (0.5) is reproduced at 44.5, so neighbours sit near it.
    assert 0.40 < rungs[43.5]["projection"]["model_prob_over"] < 0.6
    assert rungs[43.5]["projection"]["model_prob_over"] > rungs[46.5]["projection"]["model_prob_over"]
    r = rungs[40.5]
    assert r["market"] == "totals_alt" and r["books_quoting"] == 0 and r["consensus"] == {} and r["best"] == {}
    assert r["projection"]["edge_vs_market_pct"] is None
    assert r["projection"]["edge_unavailable_reason"] == M.RUNG_EDGE_REASON
    assert r["rung_anchor"]["main_line"] == 44.5 and r["rung_anchor"]["main_fair"] == pytest.approx(0.5)
    assert cov["rows_added"]["totals_alt:full"] == len(rungs)


def test_spread_rungs_use_the_away_line_convention_and_follow_a_favourite_fair():
    # Main row: line 3.5 (home covers when margin > 3.5) priced home -200 / away +170 -> fair home ~0.65.
    grid = [_game_row("spreads", 3.5, consensus={"home": -200, "away": 170})]
    M.add_game_rung_rows(grid, lambda row: WIDE, now=NOW)
    rungs = {r["line"]: r["projection"]["model_prob_over"] for r in grid if r.get("synthetic")}
    assert rungs[2.5] > rungs[4.5]            # easier for home to clear a smaller margin
    assert 0.6 < rungs[2.5] < 0.75 and 0.55 < rungs[4.5] < 0.66


def test_started_games_and_missing_histograms_add_nothing():
    grid = [_game_row("totals", 44.5)]
    late = datetime(2026, 12, 6, 19, 0, tzinfo=timezone.utc)
    assert M.add_game_rung_rows(grid, lambda row: WIDE, now=late)["refused"] == {"started": 1}
    assert M.add_game_rung_rows(grid, lambda row: None, now=NOW)["refused"] == {"no_sim_histogram": 1}
    assert len(grid) == 1


def test_prop_rungs_anchor_the_mean_to_the_main_line_fair():
    from syndicate.features.nfl.props import _nfl_prop_model_probability as f
    main = {"sport": "nfl", "kind": "prop", "event_id": "e1", "segment": "full", "market": "Receiving Yards",
            "player_name": "Amon-Ra St. Brown", "line": 74.5, "home_team": "Detroit Lions",
            "away_team": "New England Patriots", "commence_time": "2026-12-06T18:00:00Z", "sides": ["over", "under"],
            "books_quoting": 6, "consensus": {"over": -110, "under": -110}}
    base = {"projected_value": 40.0, "projected_sd": 25.0, "sample_games": 12}   # raw model far below the market
    grid = [main]
    cov = M.add_nfl_prop_rung_rows(grid, lambda stat, player: base if stat == "receiving_yards" else None, now=NOW)
    rungs = {r["line"]: r for r in grid if r.get("synthetic")}
    mean = rungs[69.5]["rung_anchor"]["anchored_mean"]
    assert f(stat="receiving_yards", mean=mean, stdev=25.0, n=12, line=74.5) == pytest.approx(0.5, abs=1e-3)
    assert 0.5 < rungs[69.5]["projection"]["model_prob_over"] < 0.65   # raw model would say ~0.1
    assert all(round((x + 0.5) % 5, 6) == 0 for x in rungs) and 74.5 not in rungs
    assert rungs[69.5]["market"] == "Receiving Yards" and rungs[69.5]["player_name"] == "Amon-Ra St. Brown"
    assert rungs[69.5]["projection"]["edge_vs_market_pct"] is None
    assert cov["rows_added"]["receiving_yards"] == len(rungs)


# ---------------------------------------------------------------- reachability through the board path

@pytest.mark.parametrize("sport", ["nfl", "ncaaf"])
def test_REACHABILITY_board_enrichment_adds_rungs_only_when_on(sport, monkeypatch):
    from syndicate.features.shared import board_enrichment as BE
    from syndicate.features.shared import nfl_segment_projections as NSP
    from syndicate.features.ncaaf import segment_projections as NCSP

    monkeypatch.setattr(NSP, "load_nfl_segment_blocks", lambda *a, **k: {"any": WIDE})
    monkeypatch.setattr(NSP, "_season_for", lambda ct: 2026)
    monkeypatch.setattr(NCSP, "load_ncaaf_segment_inputs", lambda d: ({"g": WIDE}, {}))
    monkeypatch.setattr(M, "_started", lambda row, now: False)

    def grid():
        row = _game_row("totals", 44.5)
        row["sport"] = sport
        return [row]

    monkeypatch.delenv(M.RUNG_ROWS_ENV, raising=False)
    off = grid()
    BE._attach_projections_by_sport(off, sport=sport, selected_date="2026-12-06")
    assert not any(r.get("synthetic") == M.BOARD_SOURCE for r in off)

    monkeypatch.setenv(M.RUNG_ROWS_ENV, "on")
    monkeypatch.setattr(NSP, "_team_key", lambda v: "any")
    monkeypatch.setattr(NSP, "load_nfl_segment_blocks", lambda *a, **k: {(2026, "any", "any"): WIDE})
    if sport == "ncaaf":
        from syndicate.features.ncaaf import game_projections as NGP
        monkeypatch.setattr(NCSP, "load_ncaaf_segment_inputs", lambda d: ({"g": WIDE}, {("h", "a"): "g"}))
        from syndicate.features.ncaaf import oddsapi_lines as NOL
        monkeypatch.setattr(NOL, "resolve_team", lambda v: v)
        monkeypatch.setattr(NGP, "_norm", lambda v: "h" if "Lions" in str(v) else "a")
    on = grid()
    cov = BE._attach_projections_by_sport(on, sport=sport, selected_date="2026-12-06")
    rungs = [r for r in on if r.get("synthetic") == M.BOARD_SOURCE]
    assert rungs, cov
    assert all(r["projection"]["edge_vs_market_pct"] is None for r in rungs)


# ---------------------------------------------------------------- multi-TD rungs (2+ / 3+ TDs)

def _td_row(consensus=None, *, books=6, line=None, player="Jaxon Smith-Njigba"):
    return {"sport": "nfl", "kind": "prop", "event_id": "e1", "segment": "full", "market": "Anytime TD",
            "player_name": player, "line": line, "home_team": "Seattle Seahawks", "away_team": "Atlanta Falcons",
            "commence_time": "2026-12-06T18:00:00Z", "sides": ["no", "yes"], "books_quoting": books,
            "consensus": consensus or {"no": 146, "yes": -175}}


def test_multi_td_off_by_default():
    assert M.multi_td_rungs_enabled({}) is False
    assert M.multi_td_rungs_enabled({M.MULTI_TD_ENV: "on"}) is True


def test_poisson_at_least():
    import math
    assert M.poisson_at_least(1.0, 1) == pytest.approx(1 - math.exp(-1))
    assert M.poisson_at_least(1.0, 2) == pytest.approx(1 - 2 * math.exp(-1))
    assert M.poisson_at_least(0.0, 2) == 0.0


def test_multi_td_rows_anchor_on_the_anytime_fair_and_read_as_gte_lines():
    import math
    from syndicate.features.shared.polymarket_board_join import prop_row_line, prop_side_outcome
    from syndicate.features.shared.prop_projections import _no_vig_over_probability

    main = _td_row()
    grid = [main, _td_row({"no": 120, "yes": -150}, books=2)]
    cov = M.add_nfl_multi_td_rung_rows(grid, now=NOW)
    rungs = {r["line"]: r for r in grid if r.get("synthetic") == M.BOARD_SOURCE}
    assert set(rungs) == {1.5, 2.5} and cov["rows_added"] == {"multi_td": 2}
    fair = _no_vig_over_probability(main)                 # the busiest row is the anchor
    lam = -math.log(1 - fair)
    assert rungs[1.5]["projection"]["model_prob_over"] == pytest.approx(M.poisson_at_least(lam, 2), abs=1e-4)
    assert rungs[2.5]["projection"]["model_prob_over"] < rungs[1.5]["projection"]["model_prob_over"] < fair
    r = rungs[1.5]
    assert r["market"] == "Anytime TD" and r["player_name"] == "Jaxon Smith-Njigba"
    assert r["projection"]["edge_vs_market_pct"] is None and r["books_quoting"] == 0
    assert r["rung_anchor"]["basis"] == "nfl_td_poisson"
    # The Polymarket join reads it as `gte2`, YES side.
    assert prop_row_line(r["market"], r["line"]) == 1.5 and prop_side_outcome("yes") == "yes"


def test_multi_td_refusals():
    late = datetime(2026, 12, 6, 19, 0, tzinfo=timezone.utc)
    assert M.add_nfl_multi_td_rung_rows([_td_row()], now=late)["refused"] == {"started": 1}
    unpriced = _td_row()
    unpriced["consensus"] = {}
    assert M.add_nfl_multi_td_rung_rows([unpriced], now=NOW)["refused"] == {"no_fair": 1}
    # A long shot's 3+ falls under the band floor.
    cov = M.add_nfl_multi_td_rung_rows([_td_row({"no": -350, "yes": 250})], now=NOW)
    assert cov["rows_added"] == {"multi_td": 1} and cov["refused"] == {"out_of_band": 1}
    # A book-quoted line is never shadowed.
    grid = [_td_row(), _td_row(line=1.5, books=3)]
    M.add_nfl_multi_td_rung_rows(grid, now=NOW)
    assert [r["line"] for r in grid if r.get("synthetic")] == [2.5]


def test_REACHABILITY_multi_td_needs_both_switches(monkeypatch):
    from syndicate.features.shared import board_enrichment as BE
    from syndicate.features.shared import nfl_segment_projections as NSP

    monkeypatch.setattr(NSP, "load_nfl_segment_blocks", lambda *a, **k: {})
    monkeypatch.setattr(M, "_started", lambda row, now: False)

    def run(env):
        for key in (M.RUNG_ROWS_ENV, M.MULTI_TD_ENV):
            monkeypatch.delenv(key, raising=False)
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        grid = [_td_row()]
        BE._attach_projections_by_sport(grid, sport="nfl", selected_date="2026-12-06")
        return sorted(r["line"] for r in grid if r.get("synthetic") == M.BOARD_SOURCE)

    assert run({}) == []
    assert run({M.RUNG_ROWS_ENV: "on"}) == []
    assert run({M.MULTI_TD_ENV: "on"}) == []
    assert run({M.RUNG_ROWS_ENV: "on", M.MULTI_TD_ENV: "on"}) == [1.5, 2.5]


def test_multi_td_one_sided_yes_row_is_devigged_by_the_margin():
    import math
    row = _td_row({"yes": -175})
    row["sides"] = ["yes"]
    grid = [row]
    M.add_nfl_multi_td_rung_rows(grid, now=NOW)
    rungs = {r["line"]: r for r in grid if r.get("synthetic")}
    fair = (175 / 275) / M.ONE_SIDED_TD_MARGIN
    assert rungs[1.5]["rung_anchor"]["basis"] == "nfl_td_poisson_one_sided"
    assert rungs[1.5]["rung_anchor"]["main_fair"] == pytest.approx(fair, abs=1e-4)
    assert rungs[1.5]["projection"]["model_prob_over"] == pytest.approx(
        M.poisson_at_least(-math.log(1 - fair), 2), abs=1e-4)
