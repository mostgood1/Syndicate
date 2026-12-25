"""Unproven-rule hold: SYNDICATE_RAIL_UNPROVEN_RULES, default off (live-rail owner, 2026-12-24). off != on."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from syndicate.blueprints import rail_watch as rw
from syndicate.features.shared import bet_slip, rail_held_rules

TEMPLATE = Path(__file__).resolve().parents[1] / "syndicate" / "templates" / "intelligence.html"


def test_default_holds_g5_both_names_and_the_ncaaf_lean_and_none_turns_it_off():
    assert rail_held_rules.held_rule_ids({}) == ("L_ncaaf_totals", "G5_ncaaf_totals_any", "P_ncaaf_ev5_8")
    assert rail_held_rules.held_rule_ids({rail_held_rules.UNPROVEN_RULES_ENV: "none"}) == ()


def test_named_rule_leaves_the_slip_under_either_spelling():
    env = {rail_held_rules.UNPROVEN_RULES_ENV: " L_ncaaf_totals , G5_ncaaf_totals_any,Y_nhl_h2h "}
    assert rail_held_rules.held_rule_ids(env) == ("L_ncaaf_totals", "G5_ncaaf_totals_any", "Y_nhl_h2h")
    # the worker still runs (logs, grades) a held rule: bet_slip.py is not touched at all
    assert not hasattr(bet_slip, "held_rule_ids")


def test_college_football_owners_switch_names_the_two_g5_ids():
    env = {rail_held_rules.NCAAF_TOTALS_GREEN_HOLD_ENV: "on", rail_held_rules.UNPROVEN_RULES_ENV: "none"}
    assert set(rail_held_rules.held_rule_ids(env)) == {"L_ncaaf_totals", "G5_ncaaf_totals_any"}


def test_route_serves_held_rules(monkeypatch):
    from flask import Flask

    app = Flask(__name__)
    app.register_blueprint(rw.rail_watch_bp)
    monkeypatch.setenv(rail_held_rules.UNPROVEN_RULES_ENV, "none")
    assert app.test_client().get("/api/rail-watch/sim-rules").get_json()["held_rules"] == []
    monkeypatch.setenv(rail_held_rules.UNPROVEN_RULES_ENV, "L_ncaaf_totals,G5_ncaaf_totals_any")
    assert app.test_client().get("/api/rail-watch/sim-rules").get_json()["held_rules"] == ["L_ncaaf_totals", "G5_ncaaf_totals_any"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not on PATH")
def test_page_helpers_in_node():
    html = TEMPLATE.read_text(encoding="utf-8")
    start = html.index("const LIVE_RAIL_HELD_RULES = new Set(")
    end = html.index("const LIVE_RAIL_HELD_TEXT")
    block = html[start:end]
    script = block + """
    const out = {};
    out.offHeld = liveRailRuleHeld({ id: "G5_ncaaf_totals_any" });
    setLiveRailHeldRules(["G5_ncaaf_totals_any", "Y_nhl_h2h"]);
    out.onHeld = liveRailRuleHeld({ id: "G5_ncaaf_totals_any" });
    out.marketSuffix = liveRailRuleHeld({ id: "Y_nhl_h2h:h2h" });
    out.other = liveRailRuleHeld({ id: "G1_ncaab_totals_first" });
    setLiveRailHeldRules([]);
    out.cleared = liveRailRuleHeld({ id: "G5_ncaaf_totals_any" });
    console.log(JSON.stringify(out));
    """
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout.strip().splitlines()[-1]) == {
        "offHeld": False, "onHeld": True, "marketSuffix": True, "other": False, "cleared": False}


def test_template_wires_the_hold_into_the_rule_lookup():
    html = TEMPLATE.read_text(encoding="utf-8")
    assert "function liveRailSimRuleUnheld(" in html and "liveRailRuleHeld(hit.rule)" in html
    assert "setLiveRailHeldRules(body.held_rules)" in html
    assert "Unproven under current pricing" in html


def test_slip_payload_hides_held_picks_and_counts_them():
    payload = {"enabled": True, "picks": [{"pick_id": "a", "rule_id": "L_ncaaf_totals"}, {"pick_id": "b", "rule_id": "L_ncaab_totals_first"}],
               "not_a_pick": {"x": 1}}
    assert rail_held_rules.hide_held_picks(payload, {rail_held_rules.UNPROVEN_RULES_ENV: "none"}) is payload  # off: the same object
    out = rail_held_rules.hide_held_picks(payload, {rail_held_rules.UNPROVEN_RULES_ENV: "L_ncaaf_totals"})
    assert [p["pick_id"] for p in out["picks"]] == ["b"] and out["not_a_pick"] == {"x": 1, "unproven_under_current_pricing": 1}
    assert len(payload["picks"]) == 2  # the input is not mutated


def test_api_route_hides_held_picks(monkeypatch):
    from flask import Flask

    from syndicate.blueprints import bet_slip as bp
    from syndicate.features.shared import bet_slip as shared

    doc = {"enabled": True, "picks": [{"pick_id": "a", "rule_id": "P_ncaaf_ev5_8"}, {"pick_id": "b", "rule_id": "L_ncaab_totals_first"}]}
    monkeypatch.setattr(shared, "read_slip", lambda dates, **kw: dict(doc))
    app = Flask(__name__)
    app.register_blueprint(bp.bet_slip_bp)
    monkeypatch.setenv(rail_held_rules.UNPROVEN_RULES_ENV, "none")
    assert len(app.test_client().get("/api/bet-slip").get_json()["picks"]) == 2
    monkeypatch.setenv(rail_held_rules.UNPROVEN_RULES_ENV, "P_ncaaf_ev5_8")
    assert [p["pick_id"] for p in app.test_client().get("/api/bet-slip").get_json()["picks"]] == ["b"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not on PATH")
def test_page_helpers_in_node():
    html = TEMPLATE.read_text(encoding="utf-8")
    start = html.index("const LIVE_RAIL_HELD_RULES = new Set(")
    end = html.index("const LIVE_RAIL_HELD_TEXT")
    block = html[start:end]
    script = block + """
    const out = {};
    out.offHeld = liveRailRuleHeld({ id: "G5_ncaaf_totals_any" });
    setLiveRailHeldRules(["G5_ncaaf_totals_any", "Y_nhl_h2h"]);
    out.onHeld = liveRailRuleHeld({ id: "G5_ncaaf_totals_any" });
    out.marketSuffix = liveRailRuleHeld({ id: "Y_nhl_h2h:h2h" });
    out.other = liveRailRuleHeld({ id: "G1_ncaab_totals_first" });
    setLiveRailHeldRules([]);
    out.cleared = liveRailRuleHeld({ id: "G5_ncaaf_totals_any" });
    console.log(JSON.stringify(out));
    """
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout.strip().splitlines()[-1]) == {
        "offHeld": False, "onHeld": True, "marketSuffix": True, "other": False, "cleared": False}


def test_template_wires_the_hold_into_the_rule_lookup():
    html = TEMPLATE.read_text(encoding="utf-8")
    assert "function liveRailSimRuleUnheld(" in html and "liveRailRuleHeld(hit.rule)" in html
    assert "setLiveRailHeldRules(body.held_rules)" in html
    assert "Unproven under current pricing" in html


def _cell(price, line):
    return {"price": price, "line": line, "seen_age_seconds": 10.0, "stale": False}


def _live_total_row():
    return {
        "sport": "ncaab", "kind": "game", "event_id": "e1", "market": "totals", "segment": "full", "line": 148.5,
        "home_team": "UNC", "away_team": "Duke", "commence_time": "2026-12-08T00:00:00Z", "sides": ["over", "under"],
        "game": {"state": "live", "home_score": 70, "away_score": 74},
        "live_gameline": {"model_home_win_prob": 0.62, "market_fair_prob": 0.50, "priceable": True,
                          "quote_age_seconds": 20.0, "state_period": 1, "model_total_mean": 152.8,
                          "state_home_score": 40, "state_away_score": 38},
        "cells": {"draftkings": {"over": _cell(-110, 148.5), "under": _cell(-110, 148.5)},
                  "fanatics": {"over": _cell(-115, 148.5), "under": _cell(-105, 148.5)}},
    }


def test_held_rule_is_still_evaluated_logged_and_graded_but_never_shown(tmp_path, monkeypatch):
    """The hold is DISPLAY ONLY: a held rule's picks still land in the day's logged picks file (so its forward record keeps
    growing and the 01-05 / 01-20 reads are not starved), and the slip panel never shows them."""
    from datetime import datetime, timezone

    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    now = datetime(2026, 12, 8, 2, 0, tzinfo=timezone.utc)
    env = {"SYNDICATE_BET_SLIP": "on", rail_held_rules.UNPROVEN_RULES_ENV: "L_ncaab_totals_first"}
    out = bet_slip.record_round([_live_total_row()], sport="ncaab", date_str="2026-12-07", now=now, env=env)
    assert out["picks"] == 1 and out["logged"] == 1
    logged = json.loads(bet_slip.slip_path("ncaab", "2026-12-07").read_text())["picks"]
    assert [p["rule_id"] for p in logged] == ["L_ncaab_totals_first"]
    assert [p["rule_id"] for p in bet_slip.read_picks("ncaab", "2026-12-07")] == ["L_ncaab_totals_first"]  # graded from here
    shown = rail_held_rules.hide_held_picks(bet_slip.read_slip(["2026-12-07"], now=now, env=env), env)
    assert shown["picks"] == [] and shown["not_a_pick"]["unproven_under_current_pricing"] == 1
    # and the same round with nothing held shows it
    free = {"SYNDICATE_BET_SLIP": "on", rail_held_rules.UNPROVEN_RULES_ENV: "none"}
    assert [p["rule_id"] for p in rail_held_rules.hide_held_picks(bet_slip.read_slip(["2026-12-07"], now=now, env=free), free)["picks"]] == [
        "L_ncaab_totals_first"]
