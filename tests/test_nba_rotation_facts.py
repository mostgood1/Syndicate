"""Rotation facts: plain counts from past games, each with its sample size; shown before a prop ticket. Built from the shipped file (scripts/nba_rotation_facts.py made it)."""
import json

import pytest

from syndicate.features.scenario import nba_rotation_facts as RF
from syndicate.features.scenario import live_nba_talk as T
from tests.test_live_nba_talk import EV, say, txt, world

DOC = json.loads(RF.FILE.read_text(encoding="utf-8"))


def test_the_file_carries_sample_sizes_and_the_table_numbers_unchanged():
    p = RF.player("Deni Avdija")
    assert p and p["games"] > 50 and p["team"] and p["avg_min"] > 25
    for key in ("q2", "q4"):
        rate, n, exit_c, ret_c = p[key]
        assert 0 <= rate <= 1 and n >= 0
    ww = p["with_without"]
    assert ww and all(s["n_wo"] >= 5 and s["n_w"] >= 10 and s["name"] for s in ww)


def test_facts_say_minutes_rest_and_with_without_with_counts():
    lines = RF.facts_for("Deni Avdija")
    t = " ".join(lines)
    assert "usually" in t and "minutes (" in t and "games)" in t
    assert "He sits in the" in t and "usually out at about" in t and "n=" in t
    assert "Without " in t and "games):" in t and "with him (" in t


def test_a_rest_pattern_needs_a_real_gap_and_enough_games():
    jj = RF.player("Jalen Johnson")
    assert jj["q4"][2] - jj["q4"][3] < RF.MIN_GAP_S                       # the table's 552 / 546 oddity: the same stoppage, not a rest
    assert "fourth quarter" not in " ".join(RF.facts_for("Jalen Johnson"))


def test_unknown_players_give_nothing_and_names_match_loosely():
    assert RF.facts_for("Nobody Atall") == [] and RF.block_for(["Nobody Atall"]) is None
    assert RF.player("deni  avdija") is RF.player("Deni Avdija")
    assert RF.player("Nickeil Alexander-Walker") is not None


def test_the_block_is_labelled_counts_not_a_forecast_and_limits_players():
    names = [p["name"] for p in list(DOC["players"].values())[:6]]
    b = RF.block_for(names)
    assert b["type"] == "text" and "counts, not a forecast" in b["text"] and "regulation only" in b["text"]
    assert sum(1 for l in b["text"].splitlines() if ": usually" in l) <= 3


def test_a_built_ticket_shows_the_rotation_facts_once():
    w = world()
    st = T.new_state(EV)
    it, b, st, ok = say("I played Brunson 20+, KAT u18.5, Hart 14+ at +300, $50", T.new_state(EV), w)
    text = txt(b)
    assert text.count("Rotation facts") == 1 and "Jalen Brunson: usually" in text
    it2, b2, st2, ok2 = say("status", st, w)
    assert "Rotation facts" not in txt(b2)                                   # not repeated on every follow-up
