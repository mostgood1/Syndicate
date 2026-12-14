"""scripts/live_edge_accuracy.py: flag rule, side orientation, dedup, settlement, prereg blindness, CIs."""
from __future__ import annotations

import random

import pytest

from scripts import live_edge_accuracy as lea


def _row(**kw):
    base = {
        "v": 7, "sport": "nba", "date": "2026-11-30", "event_id": "e1", "home_team": "Home", "away_team": "Away",
        "market": "totals", "segment": "full", "line": 220.5, "model_home_win_prob": 0.60, "market_fair_prob": 0.50,
        "edge_pp": 10.0, "quote_age_seconds": 30.0, "recorded_at": "2026-12-01T01:00:00+00:00",
        "state_period": 3, "state_clock_seconds": 360.0, "state_home_score": 80, "state_away_score": 75,
    }
    base.update(kw)
    return base


def _flag(**kw):
    flag, why = lea.flag_from_row(_row(**kw), min_edge_pp=3.0, max_quote_age=120.0)
    assert why is None, why
    return flag


def test_flag_rule_matches_the_rail():
    rule = dict(min_edge_pp=3.0, max_quote_age=120.0)
    assert lea.flag_from_row(_row(edge_pp=2.9), **rule) == (None, lea.R_UNDER_MIN)
    assert lea.flag_from_row(_row(quote_age_seconds=121.0), **rule) == (None, lea.R_OLD_QUOTE)
    assert lea.flag_from_row(_row(quote_age_seconds=None), **rule) == (None, lea.R_NO_QUOTE_AGE)
    assert lea.flag_from_row(_row(v=6), **rule) == (None, lea.R_OLD_VERSION)
    assert lea.flag_from_row(_row(market="player_points"), **rule) == (None, lea.R_MARKET)
    assert lea.flag_from_row(_row(edge_pp=3.0), **rule)[0] is not None


def test_negative_edge_flags_the_other_side_with_complemented_probs():
    f = _flag(model_home_win_prob=0.38, market_fair_prob=0.444, edge_pp=-6.4)
    assert f["side"] == "under"
    assert f["p_model_side"] == pytest.approx(0.62)
    assert f["p_fair_side"] == pytest.approx(0.556)
    assert f["edge_pp"] == pytest.approx(6.4)
    g = _flag(market="spreads", line=-4.5, edge_pp=-5.0, model_home_win_prob=0.45, market_fair_prob=0.50)
    assert g["side"] == "away" and g["family"] == "spread"
    assert _flag(market="totals_alt")["family"] == "total_alt"


def test_outcome_uses_the_ledger_frames():
    over = _flag()  # over 220.5
    assert lea.outcome(over, 111, 110) is True
    assert lea.outcome(over, 110, 110) is False
    under = _flag(edge_pp=-5.0, model_home_win_prob=0.45)
    assert lea.outcome(under, 100, 100) is True
    assert lea.outcome(_flag(line=200.0), 100, 100) is None  # push
    # spreads: home covers when home - away > line
    home_cov = _flag(market="spreads", line=-4.5)
    assert lea.outcome(home_cov, 100, 96) is True   # margin 4 > -4.5
    assert lea.outcome(home_cov, 90, 96) is False   # margin -6 < -4.5
    away = _flag(market="spreads", line=-4.5, edge_pp=-5.0, model_home_win_prob=0.45)
    assert lea.outcome(away, 90, 96) is True
    ml_home = _flag(market="h2h", line=None)
    assert lea.outcome(ml_home, 100, 99) is True and lea.outcome(ml_home, 99, 100) is False
    assert lea.outcome(ml_home, 100, 100) is None


def test_phase_from_period_and_clock():
    assert lea.progress_and_phase("nba", {"state_period": 1, "state_clock_seconds": 720})[1] == "early"
    assert lea.progress_and_phase("nba", {"state_period": 3, "state_clock_seconds": 360})[1] == "mid"
    p, ph = lea.progress_and_phase("nba", {"state_period": 4, "state_clock_seconds": 60})
    assert ph == "closing" and p == pytest.approx(1 - 60 / 2880)
    assert lea.progress_and_phase("nba", {"state_period": 5, "state_clock_seconds": 100})[1] == "ot"
    # NCAAB plays halves: period 2 with 10:00 left is 75% elapsed
    assert lea.progress_and_phase("ncaab", {"state_period": 2, "state_clock_seconds": 600})[0] == pytest.approx(0.75)
    assert lea.progress_and_phase("soccer", {})[1] == "unknown"
    assert lea.progress_and_phase("soccer", {"progress_fraction": 0.5})[1] == "mid"


def test_first_sighting_dedup_keeps_the_earliest():
    rows = [
        _row(recorded_at="2026-12-01T01:05:00+00:00", edge_pp=12.0),
        _row(recorded_at="2026-12-01T01:00:00+00:00", edge_pp=4.0),
        _row(recorded_at="2026-12-01T01:02:00+00:00", line=221.5),
        _row(recorded_at="2026-12-01T01:03:00+00:00", edge_pp=1.0),
    ]
    refusals: dict[str, int] = {}
    flags = lea.first_sightings(rows, min_edge_pp=3.0, max_quote_age=120.0, refusals=refusals)
    assert len(flags) == 2
    by_line = {f["line"]: f for f in flags}
    assert by_line[220.5]["edge_pp"] == 4.0
    assert refusals == {lea.R_UNDER_MIN: 1}


class _Finals:
    def __init__(self, pair):
        self.pair = pair
        self.asked = []

    def score(self, flag):
        self.asked.append(flag)
        return self.pair, None if self.pair else "game_not_final"


def test_prereg_780_cell_is_never_graded():
    blind = _flag(sport="ncaab", edge_pp=20.0, model_home_win_prob=0.70)
    open_ = _flag(sport="ncaab", edge_pp=19.9, model_home_win_prob=0.70)
    other = _flag(sport="ncaab", market="spreads", edge_pp=25.0, model_home_win_prob=0.75)
    finals = _Finals((80.0, 70.0))
    refusals: dict[str, int] = {}
    graded = lea.grade_flags([blind, open_, other], finals, refusals)
    assert len(graded) == 2
    assert blind not in finals.asked
    assert refusals[lea.R_PREREG_BLIND] == 1
    assert len(lea.grade_flags([blind], _Finals((80.0, 70.0)), {}, respect_prereg=False)) == 1


def test_ungraded_reasons_are_counted():
    refusals: dict[str, int] = {}
    assert lea.grade_flags([_flag()], _Finals(None), refusals) == []
    assert refusals == {"ungraded:game_not_final": 1}


def test_summarise_thin_cell_is_unmeasured_and_ci_brackets_point():
    rng = random.Random(1)
    flags = [dict(_flag(event_id=f"g{i % 5}"), hit=bool(i % 2)) for i in range(10)]
    thin = lea.summarise(flags, min_games=20, boot=200, rng=rng)
    assert thin["status"] == "UNMEASURED" and "hit_minus_fair_pp_ci" not in thin
    flags = [dict(_flag(event_id=f"g{i}"), hit=(i % 4 != 0)) for i in range(60)]
    s = lea.summarise(flags, min_games=20, boot=500, rng=random.Random(2))
    assert s["games"] == 60 and s["status"] == "MEASURED"
    lo, hi = s["hit_minus_fair_pp_ci"]
    assert lo <= s["hit_minus_fair_pp"] <= hi
    # hit 0.75 vs fair 0.50 over 60 games: clearly beats the line
    assert s["verdict"] == "MODEL BEATS LINE"


def test_espn_finals_refuses_uncovered_sport():
    finals = lea.EspnFinals(fetch_json=lambda url: None)
    assert finals.score(_flag(sport="soccer")) == (None, lea.R_NO_FINALS_SOURCE)


def test_espn_finals_reads_a_completed_scoreboard():
    payload = {"events": [{
        "id": "401", "date": "2026-12-01T01:00Z",
        "status": {"period": 4, "type": {"state": "post", "completed": True, "name": "STATUS_FINAL"}},
        "competitions": [{"neutralSite": False, "competitors": [
            {"homeAway": "home", "score": "112", "team": {"displayName": "Sacramento Kings", "abbreviation": "SAC"},
             "linescores": [{"value": 30}, {"value": 28}, {"value": 27}, {"value": 27}]},
            {"homeAway": "away", "score": "108", "team": {"displayName": "New Orleans Pelicans", "abbreviation": "NO"},
             "linescores": [{"value": 25}, {"value": 30}, {"value": 26}, {"value": 27}]},
        ]}],
    }]}
    finals = lea.EspnFinals(fetch_json=lambda url: payload if "scoreboard" in url else None)
    flag = _flag(home_team="Sacramento Kings", away_team="New Orleans Pelicans")
    assert finals.score(flag) == ((112.0, 108.0), None)
    h1 = finals.score(dict(flag, segment="h1"))
    assert h1 == ((58.0, 55.0), None)


def test_level_final_in_a_draw_sport_is_not_a_home_win():
    home = _flag(sport="soccer", market="h2h", line=None)
    away = _flag(sport="soccer", market="h2h", line=None, edge_pp=-5.0, model_home_win_prob=0.45)
    assert lea.outcome(home, 1, 1) is False and lea.outcome(away, 1, 1) is True
    assert lea.outcome(_flag(market="h2h", line=None), 100, 100) is None  # nba: a push


def test_soccer_routes_to_the_soccer_owners_finals():
    class _Soccer:
        def score(self, flag):
            return ((2, 1), None) if flag["segment"] == "full" else (None, "no_h1")

    finals = lea.EspnFinals(fetch_json=lambda url: None, soccer_finals=_Soccer())
    assert finals.score(_flag(sport="soccer")) == ((2.0, 1.0), None)
    assert finals.score(_flag(sport="soccer", segment="h1")) == (None, "no_h1")
    assert lea.EspnFinals(fetch_json=lambda url: None).score(_flag(sport="soccer")) == (None, lea.R_NO_FINALS_SOURCE)


def test_soccer_phase_comes_from_the_soccer_finals_clock():
    class _Soccer:
        def score(self, flag):
            return (2, 1), None

        def progress(self, flag):
            return 0.92, 2, 83.0

    finals = lea.EspnFinals(fetch_json=lambda url: None, soccer_finals=_Soccer())
    flag = _flag(sport="soccer", state_period=None, state_clock_seconds=None)
    assert flag["phase"] == "unknown"
    graded = lea.grade_flags([flag], finals, {})
    assert graded[0]["phase"] == "closing" and graded[0]["progress"] == 0.92
    assert graded[0]["progress_source"] == "soccer_finals_key_events"
    nba = lea.grade_flags([_flag()], finals, {})  # nba: untouched (its finals path is ESPN; stubbed out here)
    assert nba == [] or nba[0]["phase"] == "mid"


def test_two_sided_lines_are_counted_and_first_per_line_keeps_one_side():
    over = dict(_flag(event_id="g1", edge_pp=10.0, recorded_at="2026-12-01T01:00:00+00:00"), hit=True)
    under = dict(_flag(event_id="g1", edge_pp=-10.0, model_home_win_prob=0.40,
                       recorded_at="2026-12-01T01:05:00+00:00"), hit=False)
    lone = dict(_flag(event_id="g2", line=210.5), hit=True)
    assert over["side"] != under["side"]
    assert lea.line_key(over) == lea.line_key(under) != lea.line_key(lone)
    s = lea.summarise([over, under, lone], min_games=20, boot=50, rng=random.Random(3))
    assert s["two_sided_share"] == 0.5
    kept = lea.first_flag_per_line([under, over, lone])
    assert len(kept) == 2 and over in kept and under not in kept
    report = lea.build_report([over, under, lone], min_games=20, boot=50, seed=1)
    assert sum(c["n"] for c in report["sport_market_first_per_line"].values()) == 2
    assert sum(c["n"] for c in report["sport_market"].values()) == 3
