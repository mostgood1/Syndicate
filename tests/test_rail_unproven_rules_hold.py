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


def test_named_rule_leaves_the_slip_under_either_spelling():
    env = {bet_slip.UNPROVEN_RULES_ENV: " L_ncaaf_totals , G5_ncaaf_totals_any,Y_nhl_h2h "}
    assert bet_slip.held_rule_ids(env) == ("L_ncaaf_totals", "G5_ncaaf_totals_any", "Y_nhl_h2h")
    # the worker still runs (logs, grades) a held rule: only what is SHOWN changes
    assert {r.id for r in bet_slip.active_rules(env)} == {r.id for r in bet_slip.active_rules({})}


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


def test_slip_panel_hides_held_picks_and_counts_them(tmp_path, monkeypatch):
    from datetime import datetime, timezone

    monkeypatch.setattr(bet_slip, "slip_dir", lambda: tmp_path)
    monkeypatch.setattr(bet_slip, "bet_slip_enabled", lambda env=None: True)
    now = datetime(2026, 12, 24, 20, 0, tzinfo=timezone.utc)
    doc = {"sport": "ncaaf", "generated_at": now.isoformat(), "rows_checked": 3, "picks": [
        {"pick_id": "a", "rule_id": "L_ncaaf_totals", "expires_at": "2026-12-25T00:00:00+00:00"},
        {"pick_id": "b", "rule_id": "L_ncaab_totals_first", "expires_at": "2026-12-25T00:00:00+00:00"}]}
    (tmp_path / "slip_ncaaf_2026-12-24.json").write_text(json.dumps(doc), encoding="utf-8")
    off = bet_slip.read_slip(["2026-12-24"], now=now, env={})
    assert {p["pick_id"] for p in off["picks"]} == {"a", "b"}
    on = bet_slip.read_slip(["2026-12-24"], now=now, env={bet_slip.UNPROVEN_RULES_ENV: "L_ncaaf_totals"})
    assert {p["pick_id"] for p in on["picks"]} == {"b"}
    assert on["not_a_pick"]["unproven_under_current_pricing"] == 1
