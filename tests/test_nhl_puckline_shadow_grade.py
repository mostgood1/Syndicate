"""nhl_puckline_shadow_grade: the pricer's own bar, the side, the unit and the grade (no network)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import nhl_puckline_shadow_grade as sg  # noqa: E402
from syndicate.features.shared.live_gameline_join import PRICEABLE_SIGMA, prob_std_err  # noqa: E402


def _row(**kw):
    base = {"market": "spreads", "segment": "full", "game_state": "live", "date": "2026-12-01", "event_id": "e1",
            "home_team": "Boston Bruins", "away_team": "Toronto Maple Leafs", "line": -1.5, "display_prob": 0.80,
            "market_fair_prob_over": 0.60, "sims_run": 200, "quote_age_seconds": 10.0,
            "recorded_at": "2026-12-02T01:00:00+00:00", "state_period": 2}
    base.update(kw)
    return base


class _Finals:
    def __init__(self, scores):
        self.scores = scores

    def score(self, bet):
        pair = self.scores.get(bet["event_id"])
        return (pair, None) if pair else (None, "game_not_found")


def test_bar_is_the_pricers_two_sigma():
    se = prob_std_err(0.62, 200)
    just_under = 0.62 - (PRICEABLE_SIGMA * se) + 0.001
    bet, why = sg.shadow_bet(_row(display_prob=0.62, market_fair_prob_over=just_under), max_quote_age=120, floor_pp=0.0)
    assert bet is None and why == "under_bar"
    bet, why = sg.shadow_bet(_row(display_prob=0.62, market_fair_prob_over=just_under - 0.01), max_quote_age=120, floor_pp=0.0)
    assert bet is not None and bet["side"] == "home"


def test_side_and_probabilities_flip_for_away():
    bet, _ = sg.shadow_bet(_row(display_prob=0.30, market_fair_prob_over=0.55), max_quote_age=120, floor_pp=0.0)
    assert bet["side"] == "away"
    assert abs(bet["p_model_side"] - 0.70) < 1e-9 and abs(bet["p_fair_side"] - 0.45) < 1e-9


def test_refusals_name_the_reason():
    assert sg.shadow_bet(_row(market="h2h"), max_quote_age=120)[1] == "not_a_full_game_puck_line"
    assert sg.shadow_bet(_row(game_state="pre"), max_quote_age=120)[1] == "not_live"
    assert sg.shadow_bet(_row(display_prob=None), max_quote_age=120)[1] == "no_display_prob"
    assert sg.shadow_bet(_row(market_fair_prob_over=None), max_quote_age=120)[1] == "no_market_fair"
    assert sg.shadow_bet(_row(quote_age_seconds=500), max_quote_age=120)[1] == "quote_older_than_max"


def test_first_sighting_per_game_line_side():
    rows = [_row(recorded_at="t1"), _row(recorded_at="t2", display_prob=0.85), _row(line=1.5, recorded_at="t3")]
    bets = sg.first_bets(rows, max_quote_age=120, quote_after_state=False)
    assert [(b["line"], b["recorded_at"]) for b in bets] == [(-1.5, "t1"), (1.5, "t3")]


def test_grade_uses_home_cover_threshold():
    # ledger frame: home covers when home - away > line. line -1.5: a 3-2 home win covers; line 1.5 does too.
    rows = [_row(event_id="a", line=-1.5), _row(event_id="b", line=1.5, display_prob=0.9, market_fair_prob_over=0.7),
            _row(event_id="c", line=-1.5)]
    refusals = {}
    bets = sg.first_bets(rows, max_quote_age=120, quote_after_state=False)
    graded = sg.grade(bets, _Finals({"a": (3.0, 2.0), "b": (1.0, 4.0)}), refusals)
    hits = {g["event_id"]: g["hit"] for g in graded}
    assert hits == {"a": True, "b": False}
    assert refusals == {"ungraded:game_not_found": 1}


def test_summary_counts_and_ci_shape():
    graded = [{"date": "d", "event_id": str(i), "hit": i % 2 == 0, "p_fair_side": 0.5, "p_model_side": 0.6,
               "recorded_at": str(i), "line": -1.5, "side": "home", "state_period": 1} for i in range(40)]
    s = sg.summarise(graded, boot=200)
    assert s["bets"] == 40 and s["games"] == 40
    assert s["hit"] == 0.5 and s["hit_minus_fair_pp"] == 0.0
    lo, hi = s["hit_minus_fair_ci_pp"]
    assert lo <= 0.0 <= hi
    assert sg.summarise([]) == {"bets": 0, "games": 0}


def test_quote_predating_the_state_is_refused():
    goal = _row(recorded_at="2026-12-02T01:00:00+00:00", quote_updated_at="2026-12-02T00:59:30Z", state_home_score=1)
    later = _row(recorded_at="2026-12-02T01:02:00+00:00", quote_updated_at="2026-12-02T01:01:00Z", state_home_score=1)
    refusals = {}
    bets = sg.first_bets([goal, later], max_quote_age=120, refusals=refusals)
    assert [b["recorded_at"] for b in bets] == ["2026-12-02T01:02:00+00:00"]
    assert refusals == {"quote_predates_state": 1}
    assert len(sg.first_bets([goal], max_quote_age=120, quote_after_state=False)) == 1
