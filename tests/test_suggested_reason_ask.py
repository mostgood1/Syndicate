"""Ask and Top plays use the one meaning of "Suggested" (signal_rules.suggested_label); display only, default OFF."""
from __future__ import annotations

import pytest

from syndicate.blueprints import ask_the_syndicate_adapter as ad

WITH_REASON = {"sport": "nba", "suggested": True, "model_edge_pct": 3.0, "ev_pct": 2.0}
PRICE_ONLY = {"sport": "nba", "suggested": True, "model_edge_pct": -1.0, "ev_pct": 2.0}
NOT_FLAGGED = {"sport": "nba", "suggested": False}
SENTENCE_ITEMS = [WITH_REASON, PRICE_ONLY]


def _sentence(rows):
    return ad._board_summary_sentence(rows, ad._BoardExclusion())


def test_the_new_wording_is_the_default_and_off_is_the_way_back(monkeypatch, tmp_path):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_SUGGESTED_REASON_ONLY", raising=False)
    assert ad._suggested_reason_rule_on() is True
    monkeypatch.setenv("SYNDICATE_SUGGESTED_REASON_ONLY", "off")
    assert ad._suggested_reason_rule_on() is False


def test_a_data_file_turns_it_off_without_a_restart(monkeypatch, tmp_path):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_SUGGESTED_REASON_ONLY", raising=False)
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "suggested_reason_only.json").write_text('{"on": false}')
    assert ad._suggested_reason_rule_on() is False


def test_top_plays_stage_turns_on_from_a_data_file(monkeypatch, tmp_path):
    from syndicate.features.shared import top_plays_stage

    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_TOP_PLAYS_STAGE", raising=False)
    assert top_plays_stage.enabled() is False
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "top_plays_stage.json").write_text('{"on": true}')
    assert top_plays_stage.enabled() is True
    monkeypatch.setenv("SYNDICATE_TOP_PLAYS_STAGE", "off")
    assert top_plays_stage.enabled() is False


def test_switch_off_means_the_old_word_for_every_flagged_row(monkeypatch):
    monkeypatch.setenv("SYNDICATE_SUGGESTED_REASON_ONLY", "off")
    assert ad._suggested_word(WITH_REASON) == "Suggested"
    assert ad._suggested_word(PRICE_ONLY) == "Suggested"
    assert ad._suggested_word(NOT_FLAGGED) is None


def test_switch_on_a_price_only_play_is_better_price_not_suggested(monkeypatch):
    monkeypatch.setenv("SYNDICATE_SUGGESTED_REASON_ONLY", "on")
    assert ad._suggested_word(WITH_REASON) == "Suggested"
    assert ad._suggested_word(PRICE_ONLY) == "Better price"
    assert ad._suggested_word(NOT_FLAGGED) is None


def test_the_word_is_the_registry_rule_not_a_copy(monkeypatch):
    from syndicate.features.shared import signal_rules as sr

    monkeypatch.setenv("SYNDICATE_SUGGESTED_REASON_ONLY", "on")
    for row in (WITH_REASON, PRICE_ONLY, NOT_FLAGGED):
        assert ad._suggested_word(row) == sr.suggested_label(row)


def test_top_plays_config_carries_the_registry_word(monkeypatch):
    from syndicate.features.shared import signal_rules as sr, top_plays_stage

    monkeypatch.setenv("SYNDICATE_TOP_PLAYS_STAGE", "on")
    assert top_plays_stage.config()["words"]["better_price"] == sr.BETTER_PRICE


def test_the_sentence_counts_only_reasoned_plays_as_suggested(monkeypatch):
    monkeypatch.setenv("SYNDICATE_SUGGESTED_REASON_ONLY", "off")
    assert _sentence(SENTENCE_ITEMS).startswith("Showing the board's top 2 suggested bets in NBA")
    monkeypatch.setenv("SYNDICATE_SUGGESTED_REASON_ONLY", "on")
    on = _sentence(SENTENCE_ITEMS)
    assert on.startswith("Showing the board's top 1 suggested bet (a reason of ours and a price), plus 1 better-price play"), on
    only_price = _sentence([PRICE_ONLY])
    assert only_price.startswith("Showing 1 better-price play") and "none is a suggested bet" in only_price, only_price
