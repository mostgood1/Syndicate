"""Unproven-rule hold: SYNDICATE_RAIL_UNPROVEN_RULES, default off (live-rail owner, 2026-12-24). off != on."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from syndicate.blueprints import rail_watch as rw
from syndicate.features.shared import bet_slip

TEMPLATE = Path(__file__).resolve().parents[1] / "syndicate" / "templates" / "intelligence.html"


def test_off_by_default():
    assert bet_slip.held_rule_ids({}) == ()
    assert {r.id for r in bet_slip.active_rules({})} == {r.id for r in bet_slip.RULES if r.switch is None}


def test_named_rule_leaves_the_slip_under_either_spelling():
    env = {bet_slip.UNPROVEN_RULES_ENV: " L_ncaaf_totals , G5_ncaaf_totals_any,Y_nhl_h2h "}
    assert bet_slip.held_rule_ids(env) == ("L_ncaaf_totals", "G5_ncaaf_totals_any", "Y_nhl_h2h")
    assert "L_ncaaf_totals" not in {r.id for r in bet_slip.active_rules(env)}
    assert "L_ncaab_totals_first" in {r.id for r in bet_slip.active_rules(env)}  # unnamed rules untouched


def test_college_football_owners_switch_names_the_two_g5_ids():
    env = {bet_slip.NCAAF_TOTALS_GREEN_HOLD_ENV: "on"}
    assert set(bet_slip.held_rule_ids(env)) == {"L_ncaaf_totals", "G5_ncaaf_totals_any"}


def test_route_serves_held_rules(monkeypatch):
    from flask import Flask

    app = Flask(__name__)
    app.register_blueprint(rw.rail_watch_bp)
    monkeypatch.delenv(bet_slip.UNPROVEN_RULES_ENV, raising=False)
    assert app.test_client().get("/api/rail-watch/sim-rules").get_json()["held_rules"] == []
    monkeypatch.setenv(bet_slip.UNPROVEN_RULES_ENV, "L_ncaaf_totals,G5_ncaaf_totals_any")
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
