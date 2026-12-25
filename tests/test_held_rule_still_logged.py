"""A rule held by SYNDICATE_RAIL_UNPROVEN_RULES (PR 404) is hidden from the web panel only: the worker still records,
logs and counts its picks in the rule's own record, so its forward record keeps growing (that record is what can clear it).
Reachability: held != not held on the panel; logged == logged on the worker side."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from syndicate.features.shared import bet_slip as bs
from syndicate.features.shared import rail_held_rules as held

DAY = "2026-12-24"
NOW = datetime(2026, 12, 24, 17, 0, tzinfo=timezone.utc)
ON = {"SYNDICATE_BET_SLIP": "on"}
RULE = "P_ncaaf_ev5_8"


@pytest.fixture(autouse=True)
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_BET_SLIP", raising=False)
    monkeypatch.delenv(held.UNPROVEN_RULES_ENV, raising=False)
    return tmp_path


def _row():
    cell = {"price": -110, "line": 50.5, "seen_age_seconds": 60.0, "stale": False}
    return {"sport": "ncaaf", "kind": "game", "event_id": "f1", "market": "totals", "segment": "full", "line": 50.5,
            "sides": ["over", "under"], "game": {"state": "pregame"}, "commence_time": "2026-12-25T00:00:00Z",
            "projection": {"model_prob_over": 0.555, "market_fair_prob_over": 0.50},
            "cells": {"draftkings": {"over": dict(cell), "under": dict(cell)}}}


def _round_and_panel(monkeypatch, held_ids):
    if held_ids is not None:
        monkeypatch.setenv(held.UNPROVEN_RULES_ENV, held_ids)
    out = bs.record_round([_row()], sport="ncaaf", date_str=DAY, now=NOW, env=ON)
    logged = bs.read_picks("ncaaf", DAY)
    panel = held.hide_held_picks(bs.read_slip([DAY], now=NOW, env=ON))
    return out, logged, panel


def test_held_rule_is_hidden_on_the_panel_but_still_logged_and_graded(monkeypatch):
    out, logged, panel = _round_and_panel(monkeypatch, RULE)
    assert out["picks"] == 1 and out["logged"] == 1  # the worker is untouched by the hold
    assert [p["rule_id"] for p in logged] == [RULE]
    assert panel["picks"] == [] and panel["not_a_pick"].get(held.NOT_A_PICK_KEY) == 1
    rec = bs.summarize(logged, {})["rules"][RULE]  # the rule's own forward record still counts the pick
    assert rec["shown"] == 1 and rec["open"] == 1


def test_not_held_shows_the_same_pick(monkeypatch):
    out, logged, panel = _round_and_panel(monkeypatch, "none")  # held by default now; "none" is the off switch
    assert out["logged"] == 1 and [p["rule_id"] for p in panel["picks"]] == [RULE]  # off != on on the panel
