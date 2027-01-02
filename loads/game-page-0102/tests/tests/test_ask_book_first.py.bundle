"""Ask option A (Amyn, 2026-12-28): NFL player legs are picked on football reasons and the BOOK's chance is the number counted; ours sits beside it."""
from __future__ import annotations

import math

import pytest

from syndicate.features.scenario import live_nfl_talk as L
from syndicate.features.scenario import ticket_talk as T

GAME = {"home": "Detroit Lions", "away": "New York Giants", "home_abbr": "DET", "away_abbr": "NYG", "event_id": "E1"}


def _teams(rank_pass=30, rank_rush=30):
    base = {"off": {"pass_att": 30, "pass_ypa": 7.0, "rush_att": 27, "rush_ypc": 4.2, "pts": 22}, "def_allowed": {"pass_ypa": 7.5, "rush_ypc": 4.3, "pts": 22},
            "rank_def_allowed": {"pass_ypa": rank_pass, "rush_ypc": rank_rush}}
    return {"teams": {"NYG": base, "DET": base}}


def _leg(stat="rec", line=3.5, team="NYG"):
    return {"id": "x", "kind": "player", "player": "A Player", "team": team, "pos": "WR", "stat": stat, "side": "over", "line": line, "plus": math.ceil(line), "price": -110, "book": "draftkings", "source": "ours"}


def _c(pre=4.0, pm=0.52, po=0.40):
    return {"p_ours": po, "p_market": pm, "detail": {"pre": pre, "recent_n": 6, "recent_side_hit": 4}, "strength": "tested"}


def test_switch(monkeypatch):
    monkeypatch.delenv("SYNDICATE_ASK_BOOK_FIRST", raising=False)
    monkeypatch.setattr("syndicate.features.shared.refresh_state_store.data_root", lambda: "/nonexistent")
    assert T.book_first() is True                      # option A is the default once loaded
    monkeypatch.setenv("SYNDICATE_ASK_BOOK_FIRST", "0")
    assert T.book_first() is False


def test_used_p_follows_the_switch(monkeypatch):
    monkeypatch.setenv("SYNDICATE_ASK_BOOK_FIRST", "1")
    assert T.used_p({"p_ours": 0.32, "p_market": 0.63}) == 0.63 and T.used_p({"p_ours": 0.7, "p_market": None}) == 0.7
    monkeypatch.setenv("SYNDICATE_ASK_BOOK_FIRST", "0")
    assert T.used_p({"p_ours": 0.32, "p_market": 0.63}) == 0.32


@pytest.mark.parametrize("rank,pre,ok", [(30, 4.0, True), (12, 4.0, False), (12, 4.2, False), (18, 4.2, True), (18, 3.6, False), (5, 9.0, False), (30, 3.0, False)])
def test_pick_gap_needs_role_and_matchup(monkeypatch, rank, pre, ok):
    monkeypatch.setattr(T, "MATCHUP_MODE", "helps")
    monkeypatch.setattr(T, "team_form", lambda: _teams(rank_pass=rank))
    sc, why, _ = T.pick_gap(_leg(), _c(pre=pre), GAME, {"total": 48.0})
    assert (sc is not None) == ok, why


def test_average_matchup_leads_with_role_and_script_never_support(monkeypatch):
    monkeypatch.setenv("SYNDICATE_ASK_BOOK_FIRST", "1")
    monkeypatch.setattr(T, "team_form", lambda: _teams(rank_pass=15))
    x = {"leg": _leg(), "p_ours": 0.4, "p_market": 0.52, **{"detail": _c()["detail"]}}
    lead = T.lead_of(x, {"total": 48.0}, GAME)
    assert lead.startswith("Support: A Player") and "Game script: the market total is 48" in lead and "matchup is average, so it neither helps nor hurts" in lead
    assert "no help either way" not in lead


def test_pick_gap_script_and_book_chance(monkeypatch):
    monkeypatch.setattr(T, "team_form", lambda: _teams())
    assert T.pick_gap(_leg(), _c(), GAME, {"total": 38.5})[0] is None                       # a low total is against a passing leg
    assert T.pick_gap(_leg(), _c(pm=0.30), GAME, {"total": 48})[0] is None                  # the book itself gives it too little
    rush = _leg(stat="car", line=14.5)
    assert T.pick_gap(rush, _c(pre=18.0), GAME, {"total": 48, "spread": -10})[0] is None    # NYG a 10-point underdog (home DET favored by 10)
    assert T.pick_gap(rush, _c(pre=18.0), GAME, {"total": 48, "spread": -2})[0] is not None


def test_ticket_carries_the_books_number_and_both_are_kept(monkeypatch):
    monkeypatch.setenv("SYNDICATE_ASK_BOOK_FIRST", "1")
    chances = {"a": (0.30, 0.50), "b": (0.40, 0.60)}
    monkeypatch.setattr(T, "leg_chance", lambda leg, offers: {"p_ours": chances[leg["id"]][0], "p_market": chances[leg["id"]][1], "strength": "tested: x", "why": None})
    monkeypatch.setattr(T, "joint", lambda legs, ps, draws=40000: math.prod(ps))
    legs = [dict(_leg(), id="a"), dict(_leg(), id="b", player="B Player")]
    summ = T.ticket_summary({"legs": legs}, [])
    assert summ["main"] == "book" and abs(summ["p_joint"] - 0.30) < 1e-9
    assert abs(summ["p_joint_book"] - 0.30) < 1e-9 and abs(summ["p_joint_ours"] - 0.12) < 1e-9
    row = T.leg_row(summ["lines"][0])
    assert row["p_main"] == 0.50 and row["main"] == "book" and row["p_ours"] == 0.30
    assert "by the book's chances" in T.together_text(summ, 2)
    monkeypatch.setenv("SYNDICATE_ASK_BOOK_FIRST", "0")
    off = T.ticket_summary({"legs": legs}, [])
    assert off["main"] == "ours" and abs(off["p_joint"] - 0.12) < 1e-9 and abs(off["p_joint_book"] - 0.30) < 1e-9


def test_no_edge_sentence_once_per_ticket(monkeypatch):
    monkeypatch.setenv("SYNDICATE_ASK_BOOK_FIRST", "1")
    st = {"legs": [{"id": "a"}, {"id": "b"}]}
    assert "no proven edge" in T.edge_note(st)[0]["text"]
    assert T.edge_note(st) == []
    st["legs"].append({"id": "c"})
    assert T.edge_note(st) != []                          # a different ticket says it again
    monkeypatch.setenv("SYNDICATE_ASK_BOOK_FIRST", "0")
    assert T.edge_note({"legs": [{"id": "z"}]}) == []


def test_near_miss_names_the_failed_reason_and_unders_still_never_open(monkeypatch):
    monkeypatch.setenv("SYNDICATE_ASK_BOOK_FIRST", "1")
    monkeypatch.setattr(T, "team_form", lambda: _teams(rank_pass=3))
    monkeypatch.setattr(T, "leg_chance", lambda leg, offers: _c(pm=0.57, po=0.34))
    monkeypatch.setattr(T, "with_offer", lambda leg, offers, book: leg)
    offers = [{"kind": "player", "player": "A Player", "team": "NYG", "pos": "WR", "stat": "rec", "side": "over", "line": 3.5}]
    rows = T.near_misses(GAME, offers, "draftkings", story={"total": 48})
    assert rows and "matchup is tough" in rows[0]["why"] and rows[0]["p_market"] == 0.57
    assert T.opening_legs(GAME, offers, "draftkings", story={"total": 48}) == []


def test_live_answer_says_what_the_ticket_was_before_kickoff():
    assert L.pre_line({"pre": {"main": "book", "book": 0.12, "ours": 0.08}}) == "Before kickoff the book gave this ticket 12% (ours was 8%, tested no better). The number above is the live read of the game so far."
    assert L.pre_line({"pre": {"main": "ours", "book": 0.12}}) is None and L.pre_line({}) is None


def test_default_matchup_mode_only_blocks_a_tough_defense(monkeypatch):
    assert T.MATCHUP_MODE == "not_tough"
    monkeypatch.setattr(T, "team_form", lambda: _teams(rank_pass=15))
    assert T.pick_gap(_leg(), _c(pre=4.0), GAME, {"total": 48.0})[0] is not None           # an average defense does not block
    monkeypatch.setattr(T, "team_form", lambda: _teams(rank_pass=4))
    assert "matchup is tough" in T.pick_gap(_leg(), _c(pre=4.0), GAME, {"total": 48.0})[1]
