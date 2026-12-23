"""Ask headline honesty: two default-off switches (lane intelligence-owner, 2026-12-22).

SYNDICATE_ASK_GRADED_HEADLINE  leads only with a PROVEN_BEATS cell on a fresh price (betting change).
SYNDICATE_ASK_HONEST_NO_MATCH  honest "no match" note plus declines for parlay / stake / accuracy questions.
Absent = off = the answer the endpoint gave before, byte for byte (tested, not asserted).
"""
from __future__ import annotations

import json

import pytest

from syndicate.blueprints import ask_the_syndicate_adapter as adapter

GRADED = "SYNDICATE_ASK_GRADED_HEADLINE"
HONEST = "SYNDICATE_ASK_HONEST_NO_MATCH"


def _row(**over):
    row = {
        "sport": "nba", "market": "spreads", "side": "away", "line": 4.5, "player_name": None,
        "home_team": "Golden State Warriors", "away_team": "Dallas Mavericks",
        "matchup": "Dallas Mavericks @ Golden State Warriors",
        "model_edge_pct": 2.0, "ev_pct": 3.0, "score": {"score": 2.0}, "suggested": True,
        "projection": {"side": "away", "model_prob_over": 0.55, "market_fair_prob_over": 0.53},
    }
    row.update(over)
    return row


def _setup(monkeypatch, rows, grade_status):
    import pipeline.intelligence_state as state
    from syndicate.features.shared import cell_grades

    monkeypatch.setattr(state, "read_layer2_shortlist",
                        lambda _d: {"rows": rows, "written_at": "2026-12-22T22:00:00+00:00"}, raising=False)
    doc = {"generated_at": "2026-12-22T21:00:00Z", "rows": [
        {"cell_key": "nba|spreads|full|pregame", "rule": "scorecard", "status": grade_status, "status_basis": "x"}]}
    monkeypatch.setattr(cell_grades, "load_latest", lambda *a, **k: doc)
    monkeypatch.setattr(adapter, "_bet_facts", lambda row, artifact_as_of=None: {
        "quote_age_seconds": row.get("_age", 60.0), "price": -110, "bookmaker": "betmgm"})


def _top(monkeypatch, rows):
    top, excl = adapter._board_top_opportunities({}, None, routed_sport="nba")
    return top, excl


def test_off_adds_nothing(monkeypatch):
    for k in (GRADED, HONEST):
        monkeypatch.delenv(k, raising=False)
    _setup(monkeypatch, [_row()], "PROVEN_BEATS")
    top, excl = adapter._board_top_opportunities({}, None, routed_sport="nba")
    assert top and "headline_tier" not in top[0] and not excl.graded_headline and excl.matchups == ()


def test_on_differs_from_off(monkeypatch):
    """Reachability: the switch must change something."""
    _setup(monkeypatch, [_row()], "PARITY")
    monkeypatch.delenv(GRADED, raising=False)
    off, _ = adapter._board_top_opportunities({}, None, routed_sport="nba")
    monkeypatch.setenv(GRADED, "on")
    on, _ = adapter._board_top_opportunities({}, None, routed_sport="nba")
    assert json.dumps(off, sort_keys=True, default=str) != json.dumps(on, sort_keys=True, default=str)


def test_proven_fresh_pick_leads_and_ungraded_goes_below(monkeypatch):
    monkeypatch.setenv(GRADED, "on")
    rows = [_row(ev_pct=5.0, score={"score": 9.0}, market="totals"), _row()]  # totals has no grade
    _setup(monkeypatch, rows, "PROVEN_BEATS")
    top, excl = adapter._board_top_opportunities({}, None, routed_sport="nba")
    assert [t["headline_tier"] for t in top] == ["lead", "below_the_line"]  # board's #1 (ungraded) drops below
    assert excl.graded_leads == 1
    assert "stand out" in adapter._board_summary_sentence(top, excl)


def test_stale_price_is_not_a_lead(monkeypatch):
    monkeypatch.setenv(GRADED, "on")
    _setup(monkeypatch, [_row(_age=11000.0)], "PROVEN_BEATS")
    top, excl = adapter._board_top_opportunities({}, None, routed_sport="nba")
    assert top[0]["headline_tier"] == "below_the_line" and "minutes ago" in top[0]["headline_note"]


def test_nothing_qualifies_says_no_bet_stands_out(monkeypatch):
    monkeypatch.setenv(GRADED, "on")
    _setup(monkeypatch, [_row()], "PARITY")
    top, excl = adapter._board_top_opportunities({}, None, routed_sport="nba")
    sentence = adapter._board_summary_sentence(top, excl)
    assert sentence.startswith("No bet stands out right now") and top[0]["headline_tier"] == "below_the_line"


def test_no_grade_document_fails_closed(monkeypatch):
    monkeypatch.setenv(GRADED, "on")
    _setup(monkeypatch, [_row()], "PROVEN_BEATS")
    from syndicate.features.shared import cell_grades
    monkeypatch.setattr(cell_grades, "load_latest", lambda *a, **k: None)
    top, _ = adapter._board_top_opportunities({}, None, routed_sport="nba")
    assert top[0]["headline_tier"] == "below_the_line"


@pytest.mark.parametrize("q,frag", [
    ("What is the safest parlay tonight?", "parlays"),
    ("How much should I stake on a 10 percent edge?", "size bets"),
    ("Which sport is the model most accurate in?", "accuracy"),
])
def test_declines(monkeypatch, q, frag):
    assert adapter._decline_text(q) and frag in adapter._decline_text(q)
    monkeypatch.setenv(HONEST, "on")
    _setup(monkeypatch, [_row()], "PARITY")
    out = adapter._market_summary_schema(None, question=q, relevance_matched=False, routed_sport=None)
    assert out["top_opportunities"] == [] and frag in out["rationale_summary"]["summary"]


def test_decline_off_keeps_old_answer(monkeypatch):
    monkeypatch.delenv(HONEST, raising=False)
    _setup(monkeypatch, [_row()], "PARITY")
    out = adapter._market_summary_schema(None, question="safest parlay?", relevance_matched=False)
    assert "parlays" not in (out["rationale_summary"]["summary"] or "")


def test_team_with_no_game_lists_tonights_games(monkeypatch):
    monkeypatch.setenv(HONEST, "on")
    monkeypatch.setattr(adapter, "_is_general_board_question", lambda q: False)
    _setup(monkeypatch, [_row()], "PARITY")
    out = adapter._market_summary_schema({"recommendations": [{"selection": "x", "ev_pct": 1.0}]}, question="Should I bet the Lakers tonight?", relevance_matched=False)
    text = out["rationale_summary"]["summary"]
    assert "Nothing on tonight's board matches" in text and "Dallas Mavericks @ Golden State Warriors" in text


def _doc(rows):
    return {"generated_at": "2026-12-22T21:00:00Z", "rows": rows}


def test_quiet_alternatives_lists_only_proven_rules_and_sections():
    doc = _doc([
        {"cell_key": "ncaab|totals|full|live", "rule": "rail:G1_ncaab_totals_first", "status": "PROVEN_BEATS",
         "metrics": {"brier_skill": {"value": 0.047, "ci95": [0.04, 0.05]}}, "sample": {"games": 532}},
        {"cell_key": "nhl|h2h|full|live", "rule": "rail:Y_nhl_h2h", "status": "PARITY"},
        {"cell_key": "nba|sheet|full|pregame", "rule": "sheet:value@v9", "status": "UNPROVEN"},
    ])
    alt = adapter._quiet_alternatives(doc)
    assert [r["rule"] for r in alt["live_rules"]] == ["G1_ncaab_totals_first"] and alt["sheet_sections"] == []
    sentence = adapter._quiet_alternatives_sentence(alt)
    assert "G1_ncaab_totals_first" in sentence and "Y_nhl_h2h" not in sentence


def test_quiet_alternatives_says_so_when_nothing_is_proven():
    alt = adapter._quiet_alternatives(_doc([]))
    assert "no graded alternative" in adapter._quiet_alternatives_sentence(alt)


def test_quiet_answer_is_in_the_summary_only_when_no_lead(monkeypatch):
    monkeypatch.setenv(GRADED, "on")
    _setup(monkeypatch, [_row()], "PARITY")
    out = adapter._market_summary_schema({"recommendations": [{"selection": "x", "ev_pct": 1.0}]},
                                         question="best bets tonight", relevance_matched=None, routed_sport="nba")
    assert "quiet_alternatives" in out and out["rationale_summary"]["summary"].startswith("No bet stands out")
    _setup(monkeypatch, [_row()], "PROVEN_BEATS")
    out = adapter._market_summary_schema({"recommendations": [{"selection": "x", "ev_pct": 1.0}]},
                                         question="best bets tonight", relevance_matched=None, routed_sport="nba")
    assert "quiet_alternatives" not in out


def test_hold_out_agrees_drops_the_sheets_held_out_totals(monkeypatch):
    rows = [_row(sport="ncaab", market="totals", ev_pct=5.0), _row(sport="ncaab", market="spreads", ev_pct=3.0)]
    _setup(monkeypatch, rows, "PARITY")
    monkeypatch.setenv("SYNDICATE_SHEETS_HOLD_OUT_PREGAME_TOTALS", "ncaab")
    monkeypatch.delenv("SYNDICATE_ASK_HOLD_OUT_AGREES", raising=False)
    off, _ = adapter._board_top_opportunities({}, None, routed_sport="ncaab")
    assert len(off) == 2
    monkeypatch.setenv("SYNDICATE_ASK_HOLD_OUT_AGREES", "on")
    on, excl = adapter._board_top_opportunities({}, None, routed_sport="ncaab")
    assert [t["market_label"] if "market_label" in t else t.get("selection") for t in on] != [] and len(on) == 1
    assert excl.held_out_totals == 1


def test_form_question_is_not_answered_with_top_bets(monkeypatch):
    monkeypatch.setenv(HONEST, "on")
    _setup(monkeypatch, [_row()], "PARITY")
    out = adapter._market_summary_schema({"recommendations": [{"selection": "x", "ev_pct": 1.0}]},
                                         question="How has Shai Gilgeous-Alexander played in his last 10 games?",
                                         relevance_matched=None)
    assert out["top_opportunities"] == [] and "recent form" in out["rationale_summary"]["summary"]
